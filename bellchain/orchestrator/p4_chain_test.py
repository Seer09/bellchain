"""P4: drive the real contract from real simulator rows on a local anvil chain."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import chain as c

PK = {
    "gov": "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
    "a": "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
    "b": "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a",
    "c": "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6",
    "d": "0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a",
    "e": "0x8b3a350cf5c34c9194ca85829a2df0ec3153be0318b5e2d3348e872092edffba",
}
ROOT = Path(r"D:\Projects\library\entanglement-key\bellchain")
MODEL = c.keccak("bellchain-attn-v1")


def rows(name):
    with open(ROOT / "data" / f"{name}.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def record(row, action, key, nonce, tag):
    ts = c.block_timestamp()
    telem = {k: row[k] for k in ("chsh", "qber", "det", "pairs", "skew", "jitter", "dark")}
    return {
        "sessionId": c.keccak(f"{tag}-{ts}"),
        "linkId": c.keccak(f"link-{row['link']}"),
        "keyCommitment": c.keccak("0x" + key + nonce),
        "evidenceHash": c.keccak(json.dumps(telem, sort_keys=True)),
        "attributionHash": c.keccak("attr:det=drop;skew=up"),
        "modelVersion": MODEL,
        "chshScaled": round(row["chsh"] * 10000),
        "qberScaled": round(row["qber"] * 10000),
        "detectionScaled": round(row["det"] * 10000),
        "action": action,
        "pairCount": int(row["pairs"]),
        "observedAt": ts,
    }, telem


def vals(r):
    return [r[k] for k in ("sessionId", "linkId", "keyCommitment", "evidenceHash", "attributionHash",
                           "modelVersion", "chshScaled", "qberScaled", "detectionScaled", "action",
                           "pairCount", "observedAt")]


def commit(ledger, rec, signers):
    d = c.call(ledger, c.DIGEST_SIG, [c.tuple_arg(vals(rec))])
    sigs = [c.sign_digest(PK[s], d) for s in signers]
    t0 = time.perf_counter()
    rc = c.send(ledger, c.COMMIT_SIG, [c.tuple_arg(vals(rec)), "[" + ",".join(sigs) + "]"], PK[signers[0]])
    return rc, (time.perf_counter() - t0) * 1000


def main():
    c.wait_ready()
    out = {}
    gov = c.address_of(PK["gov"])

    reg = c.deploy("src/NodeRegistry.sol:NodeRegistry", [gov], PK["gov"])
    pol = c.deploy("src/PolicyRegistry.sol:PolicyRegistry", [gov], PK["gov"])
    led = c.deploy("src/SessionLedger.sol:SessionLedger", [reg, pol, "2"], PK["gov"])
    out["addresses"] = {"registry": reg, "policy": pol, "ledger": led}

    for name in "abcde":
        c.send(reg, "register(address,bytes32,uint8)", [c.address_of(PK[name]), c.as_bytes32(f"org-{name}"), "1"], PK["gov"])
    c.send(pol, "setModel(bytes32,bool)", [MODEL, "true"], PK["gov"])

    clean = next(r for r in rows("S1") if r["oracle"] == 0)
    attack = next(r for r in rows("S5") if r["attack"] == "postselect")

    key, nonce = "11" * 32, "22" * 32
    accept, telem_a = record(clean, 0, key, nonce, "p4-accept")
    rc, ms = commit(led, accept, ["a", "b"])
    out["accept"] = {"status": rc.get("status"), "ms": round(ms, 1), "chsh": clean["chsh"],
                     "committed": c.call(led, "committed(bytes32)(bool)", [accept["sessionId"]])}

    quar, telem_q = record(attack, 3, "33" * 32, "44" * 32, "p4-quarantine")
    rc, ms = commit(led, quar, ["b", "c"])
    out["quarantine"] = {"status": rc.get("status"), "ms": round(ms, 1), "chsh": attack["chsh"],
                         "qber": attack["qber"], "det": attack["det"],
                         "committed": c.call(led, "committed(bytes32)(bool)", [quar["sessionId"]])}

    bad = dict(accept)
    bad["sessionId"] = c.keccak("p4-below-floor")
    bad["chshScaled"] = 19000
    err = c.send_expect_revert(led, c.COMMIT_SIG, [c.tuple_arg(vals(bad)), "[]"], PK["a"])
    out["below_floor"] = {"reverted": "BellFloor" in err}

    rogue = dict(accept)
    rogue["sessionId"] = c.keccak("p4-rogue-model")
    rogue["modelVersion"] = c.keccak("rogue")
    err = c.send_expect_revert(led, c.COMMIT_SIG, [c.tuple_arg(vals(rogue)), "[]"], PK["a"])
    out["unapproved_model"] = {"reverted": "ModelNotApproved" in err}

    rd = c.call(led, "revokeDigest(bytes32,uint8)(bytes32)", [quar["sessionId"], "1"])
    sigs = [c.sign_digest(PK[s], rd) for s in ("d", "e")]
    rc = c.send(led, "revokeSession(bytes32,uint8,bytes[])", [quar["sessionId"], "1", "[" + ",".join(sigs) + "]"], PK["d"])
    out["revoke"] = {"status": rc.get("status"),
                     "revoked": c.call(led, "revoked(bytes32)(bool)", [quar["sessionId"]])}

    c.send(led, "openCommitment(bytes32,bytes32,bytes32)", ["0x" + quar["sessionId"][2:], "0x" + "33" * 32, "0x" + "44" * 32], PK["a"])
    out["open_after_revoke"] = "ok"

    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()