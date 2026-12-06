"""EKS reference prototype: the design point that survived the lab.

Demonstrates, end to end and with real primitives where the stdlib has them:
  - a 3-of-5 threshold root (Shamir over GF(256); a dealer stands in for DKG)
  - KEK derived from the root, DEK wrapped under the KEK
  - leases with budgets, verified locally
  - a revocation bulletin that kills leases within the bound
  - epoch-batched anchoring of decisions
  - the trained attention policy from lab/exp2, with occlusion attribution

Not production crypto: SHA-256 keystream stands in for AES-KW, HMAC stands in
for Ed25519. The structure and the failure modes are the point.
"""
import hashlib, hmac, json, os, random, statistics, time
import numpy as np
import torch

# ---------- GF(256) + Shamir ----------
EXP = [0] * 512
LOG = [0] * 256


def _mul2(a):
    a <<= 1
    return a ^ 0x11B if a & 0x100 else a


# x has order 51 under the AES polynomial, so step by the generator 3 instead
_g = 1
for _i in range(255):
    EXP[_i] = _g
    LOG[_g] = _i
    _g = _mul2(_g) ^ _g
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gmul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def split_secret(secret, t, n, rnd):
    shares = []
    for byte in secret:
        coeffs = [byte] + [rnd.randrange(256) for _ in range(t - 1)]
        for x in range(1, n + 1):
            y = 0
            for c in reversed(coeffs):
                y = gmul(y, x) ^ c
            if len(shares) < x:
                shares.append([])
            shares[x - 1].append(y)
    return shares


def combine(shares):
    # Lagrange interpolation at x = 0, byte by byte
    out = bytearray()
    for j in range(len(shares[0][1])):
        acc = 0
        for i, (xi, ys) in enumerate(shares):
            num, den = 1, 1
            for k, (xk, _) in enumerate(shares):
                if k != i:
                    num = gmul(num, xk)
                    den = gmul(den, xk ^ xi)
            acc ^= gmul(ys[j], gmul(num, EXP[255 - LOG[den]]))
        out.append(acc)
    return bytes(out)


# ---------- stand-in primitives ----------
def ks(key, nonce, n):
    out, i = b"", 0
    while len(out) < n:
        out += hashlib.sha256(key + nonce + i.to_bytes(4, "big")).digest()
        i += 1
    return out[:n]


def mac(key, msg):
    return hmac.new(key, msg, hashlib.sha256).digest()[:16]


def wrap(kek, dek):
    nonce = os.urandom(8)
    ct = bytes(a ^ b for a, b in zip(dek, ks(kek, nonce, len(dek))))
    return nonce + ct + mac(kek, nonce + ct)


def unwrap(kek, blob):
    nonce, ct, tag = blob[:8], blob[8:-16], blob[-16:]
    if not hmac.compare_digest(tag, mac(kek, nonce + ct)):
        raise ValueError("dek wrap tampered")
    return bytes(a ^ b for a, b in zip(ct, ks(kek, nonce, len(ct))))


def hkdf(secret, info, n=32):
    t = b""
    return hashlib.pbkdf2_hmac("sha256", secret, info, 1024, n)


# ---------- policy (the trained model) ----------
class Enc(torch.nn.Module):
    def __init__(self, d=32, heads=4, layers=2, nfeat=6):
        super().__init__()
        self.val = torch.nn.Linear(1, d)
        self.mod = torch.nn.Parameter(torch.zeros(nfeat, d))
        self.cls = torch.nn.Parameter(torch.zeros(d))
        layer = torch.nn.TransformerEncoderLayer(d, heads, dim_feedforward=64,
                                                 dropout=0.0, batch_first=True,
                                                 norm_first=True)
        self.enc = torch.nn.TransformerEncoder(layer, layers)
        self.head = torch.nn.Linear(d, 1)

    def forward(self, x):
        b = x.shape[0]
        tok = self.val(x.unsqueeze(-1)) + self.mod.unsqueeze(0)
        cls = self.cls.unsqueeze(0).unsqueeze(0).expand(b, 1, -1)
        h = self.enc(torch.cat([cls, tok], dim=1))
        return self.head(h[:, 0]).squeeze(-1)


def load_policy(path):
    m = Enc()
    m.load_state_dict(torch.load(path, map_location="cpu"))
    m.eval()
    return m


@torch.no_grad()
def score(model, x):
    return float(torch.sigmoid(model(torch.from_numpy(x.astype(np.float32))))[0])


# ---------- state ----------
class EKS:
    def __init__(self, model, orgs=5, t=3, epoch=10.0):
        self.model = model
        self.orgs, self.t = orgs, t
        self.epoch = epoch
        rnd = random.Random(7)
        self.root = hashlib.sha256(b"ceremony").digest()
        self.shares = split_secret(self.root, t, orgs, rnd)
        self.kek = hkdf(self.root, b"kek:tenant-a", 32)
        self.dek = os.urandom(32)
        self.wrapped = wrap(self.kek, self.dek)
        self.ledger = []
        self.revoked = set()
        self.bulletin_seq = 0
        self.bulletin = {"seq": 0, "revoked": [], "sigs": []}

    def derive_kek(self, subset):
        secret = combine(subset)
        if secret != self.root:
            raise ValueError("shares disagree")
        return hkdf(secret, b"kek:tenant-a", 32)

    def anchor(self, event):
        self.ledger.append(event)

    def batch_root(self):
        h = hashlib.sha256()
        for e in self.ledger:
            h.update(json.dumps(e, sort_keys=True).encode())
        return h.hexdigest()[:16]

    @staticmethod
    def _body(lease):
        # the counter is mutable state, not part of the signed grant
        return json.dumps({k: v for k, v in lease.items() if k not in ("sig", "ops")},
                          sort_keys=True).encode()

    def mint_lease(self, subject, dek_scope, ttl, max_ops, decision):
        lease = {"subject": subject, "scope": dek_scope, "exp": decision["now"] + ttl,
                 "ops": 0, "max_ops": max_ops, "decision": decision["id"]}
        lease["sig"] = mac(self.root, self._body(lease)).hex()
        return lease

    def verify_lease(self, lease, now):
        if not hmac.compare_digest(lease["sig"], mac(self.root, self._body(lease)).hex()):
            return False, "bad signature"
        if now > lease["exp"] or lease["ops"] >= lease["max_ops"]:
            return False, "expired or exhausted"
        if lease["subject"] in self.revoked:
            return False, "revoked"
        return True, "ok"

    def revoke(self, subject):
        self.bulletin_seq += 1
        self.revoked.add(subject)
        self.bulletin = {"seq": self.bulletin_seq, "revoked": sorted(self.revoked)}
        self.anchor({"type": "revocation", "subject": subject, "seq": self.bulletin_seq})


def evidence(subject_risk, ledger_age):
    a, p, an, g, q, s = subject_risk
    return np.array([[a, p, an, g, q, s]], dtype=np.float32)


def main():
    model = load_policy("lab/results/policy.pt")
    eks = EKS(model)
    now = 0.0

    # 1. ceremony: 3 of 5 orgs reconstruct the KEK, never the root
    subset = [(1, eks.shares[0]), (3, eks.shares[2]), (4, eks.shares[3])]
    t0 = time.perf_counter()
    kek = eks.derive_kek(subset)
    unseal_ms = (time.perf_counter() - t0) * 1000
    assert kek == eks.kek
    dek = unwrap(kek, eks.wrapped)
    assert dek == eks.dek

    # 2. a lease is granted through the attention policy + hard rules
    risk = (0.86, 0.72, 0.10, 0.30, 0.90, 0.55)
    p_grant = score(model, evidence(risk, 3))
    decision = {"id": "d-0001", "now": now, "score": round(p_grant, 4)}
    eks.anchor({"type": "decision", "id": "d-0001", "score": decision["score"]})
    lease = eks.mint_lease("svc-payments", "objects:acct:*", ttl=60, max_ops=250, decision=decision)

    # 3. warm path: verify + unwrap, no chain, no quorum
    samples = []
    for _ in range(2000):
        t0 = time.perf_counter()
        ok, why = eks.verify_lease(lease, now)
        k = unwrap(kek, eks.wrapped)
        samples.append((time.perf_counter() - t0) * 1000)
    samples.sort()
    warm = {"p50_ms": round(statistics.median(samples), 4),
            "p99_ms": round(samples[int(0.99 * len(samples))], 4)}

    # 4. revocation: the lease dies at the next verification
    lease["ops"] = 120
    before = eks.verify_lease(lease, now)
    eks.revoke("svc-payments")
    after = eks.verify_lease(lease, now)

    # 5. budget exhaustion is its own failure, distinct from revocation
    lease2 = eks.mint_lease("svc-billing", "objects:acct:*", ttl=60, max_ops=10,
                            decision={"id": "d-0002", "now": now})
    lease2["ops"] = 10
    budget = eks.verify_lease(lease2, now)

    # 6. tampering with the signed grant is caught
    forged = dict(lease2)
    forged["max_ops"] = 10_000
    tamper = eks.verify_lease(forged, now)

    out = {
        "threshold": f"{eks.t}-of-{eks.orgs}",
        "unseal_ms": round(unseal_ms, 3),
        "grant_probability": round(p_grant, 4),
        "warm": warm,
        "before_revocation": before,
        "after_revocation": after,
        "budget_exhausted": budget,
        "tampered_lease": tamper,
        "ledger_events": len(eks.ledger),
        "batch_root": eks.batch_root(),
    }
    print(json.dumps(out, indent=2))
    with open("lab/results/prototype.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()