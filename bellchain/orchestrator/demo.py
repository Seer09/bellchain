"""End-to-end: simulator -> policy -> chain. Replays a held-out S5 episode and
commits each decision transition to the ledger."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "ml"))
import chain as c
import data as D
from model import TransformerPolicy

ROOT = Path(os.environ.get("BELLCHAIN_ROOT", Path(__file__).resolve().parents[1]))
ACTS = ["ACCEPT", "HARDEN", "ABORT_RETRY", "QUARANTINE"]
PK = {
    "gov": "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
    "a": "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
    "b": "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a",
    "c": "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6",
}


def smooth(actions, k, urgent=3):
    """Require k agreeing votes before the state changes, except for quarantine.

    A single quarantine vote escalates immediately: waiting is only acceptable
    for the calm end of the scale, never for a live key. De-escalation always
    needs k agreeing votes.
    """
    out, votes = [], []
    for a in actions:
        votes = (votes + [a])[-k:]
        cur = out[-1] if out else a
        if a == urgent:
            cur = a
        elif len(votes) == k and len(set(votes)) == 1 and votes[-1] != cur:
            cur = votes[-1]
        out.append(cur)
    return out


def vals(r):
    return [r[k] for k in ("sessionId", "linkId", "keyCommitment", "evidenceHash", "attributionHash",
                           "modelVersion", "chshScaled", "qberScaled", "detectionScaled", "action",
                           "pairCount", "observedAt")]


def main():
    c.wait_ready()
    gov = c.address_of(PK["gov"])
    reg = c.deploy("src/NodeRegistry.sol:NodeRegistry", [gov], PK["gov"])
    pol = c.deploy("src/PolicyRegistry.sol:PolicyRegistry", [gov], PK["gov"])
    led = c.deploy("src/SessionLedger.sol:SessionLedger", [reg, pol, "2"], PK["gov"])
    anc = c.deploy("src/EpochAnchor.sol:EpochAnchor", [reg, "2"], PK["gov"])
    for name in "abc":
        c.send(reg, "register(address,bytes32,uint8)", [c.address_of(PK[name]), c.as_bytes32(f"org-{name}"), "1"], PK["gov"])

    model_hash = json.loads((ROOT / "ml" / "policy_meta.json").read_text())["keccak"]
    c.send(pol, "setModel(bytes32,bool)", [model_hash, "true"], PK["gov"])

    scen = sys.argv[sys.argv.index("--scenario") + 1] if "--scenario" in sys.argv else "S5"
    ep = ROOT / "data" / f"demo_{scen}.jsonl"
    subprocess.run([str(ROOT / "qcore" / "target" / "release" / "qcore.exe"), "gen", "--scenario", scen,
                    "--sessions", "400", "--seed", "99", "--out", str(ep)], check=True, capture_output=True)

    use_service = "--service" in sys.argv
    X, y = D.build([ep])
    F0, Y0 = D.load_episode(ep)
    T0, L0, _ = F0.shape
    link = {"S5": 7, "S6": 9}.get(scen, 7)
    sel = [(t - D.W) * L0 + link for t in range(D.W, T0)]
    pred = np.zeros(len(X), np.int64)
    if use_service:
        sys.path.insert(0, str(ROOT / "node"))
        from client import decide
        pred[sel] = [decide(X[i].tolist())["action"] for i in sel]
    else:
        ck = torch.load(ROOT / "ml" / "policy.pt", weights_only=False)
        net = TransformerPolicy()
        net.load_state_dict(ck["state"])
        net.eval()
        mu = np.array(ck["mu"], np.float32)
        sd = np.array(ck["sd"], np.float32)
        with torch.no_grad():
            pred[sel] = net(torch.tensor((X[sel] - mu) / sd), torch.tensor(D.TYPES)).argmax(-1).numpy()

    F, Y = D.load_episode(ep)
    T, L, _ = F.shape
    link = {"S5": 7, "S6": 9}.get(scen, 7)
    rows = []
    for t in range(D.W, T):
        i = (t - D.W) * L + link
        rows.append({"t": t, "S": float(F[t, link, 0]), "qber": float(F[t, link, 1]),
                     "det": float(F[t, link, 2]), "pairs": int(np.expm1(F[t, link, 3])),
                     "action": int(pred[i]), "oracle": int(Y[t, link])})

    raw = [r["action"] for r in rows]
    for r, a in zip(rows, smooth(raw, 3)):
        r["action"] = a

    transitions = [rows[0]]
    for r in rows[1:]:
        if r["action"] != transitions[-1]["action"]:
            transitions.append(r)

    out = {"chain": {"registry": reg, "policy": pol, "ledger": led}, "decisions": []}
    for r in transitions:
        payload = F[r["t"], link].tolist()
        rec = {
            "sessionId": c.keccak(f"demo-{r['t']}-{r['action']}"),
            "linkId": c.keccak("link-7"),
            "keyCommitment": c.keccak("0x" + "aa" * 32 + "bb" * 32),
            "evidenceHash": c.keccak(json.dumps([round(v, 6) for v in payload])),
            "attributionHash": c.keccak(f"attr:t={r['t']}"),
            "modelVersion": model_hash,
            "chshScaled": round(r["S"] * 10000),
            "qberScaled": round(r["qber"] * 10000),
            "detectionScaled": round(r["det"] * 10000),
            "action": r["action"],
            "pairCount": r["pairs"],
            "observedAt": c.block_timestamp(),
        }
        d = c.call(led, c.DIGEST_SIG, [c.tuple_arg(vals(rec))])
        sigs = [c.sign_digest(PK[s], d) for s in ("a", "b")]
        rc = c.send(led, c.COMMIT_SIG, [c.tuple_arg(vals(rec)), "[" + ",".join(sigs) + "]"], PK["a"])
        r["status"] = rc.get("status")
        r["tx"] = rc.get("transactionHash")
        r["session_id"] = rec["sessionId"]
        r["static_verdict"] = "ACCEPT" if (r["S"] > 2.0 and r["qber"] < 0.11) else "ABORT"
        out["decisions"].append(r)

    q = next((r for r in transitions if r["action"] == 3), None)
    if q:
        i = (q["t"] - D.W) * L + link
        if use_service:
            out["attribution"] = decide(X[i].tolist(), attr=True)["top"]
        else:
            x = torch.tensor((X[i:i + 1] - mu) / sd)
            with torch.no_grad():
                base = float(net(x, torch.tensor(D.TYPES))[0, 3])
            drops = []
            for f in range(X.shape[-1]):
                z = x.clone()
                z[0, :, f] = 0.0
                with torch.no_grad():
                    drops.append(base - float(net(z, torch.tensor(D.TYPES))[0, 3]))
            order = np.argsort(drops)[::-1][:3]
            out["attribution"] = [{"feature": D.FEATS[k], "drop": round(float(drops[k]), 3)} for k in order]

        rd = c.call(led, "revokeDigest(bytes32,uint8)(bytes32)", [q["session_id"], "1"])
        sigs = [c.sign_digest(PK[s], rd) for s in ("b", "c")]
        c.send(led, "revokeSession(bytes32,uint8,bytes[])", [q["session_id"], "1", "[" + ",".join(sigs) + "]"], PK["b"])
        out["revoked"] = c.call(led, "revoked(bytes32)(bool)", [q["session_id"]])

    from merkle import merkle_proof, merkle_root
    ids = [r["session_id"] for r in transitions]
    from keccak import keccak256 as k256
    leafs = [k256(f"{r['session_id']}:{r['action']}".encode()) for r in transitions]
    root = merkle_root(leafs)
    eid = c.keccak(f"epoch-{scen}-1")
    cnt, worst, ts = len(ids), max(r["action"] for r in transitions), c.block_timestamp()
    ed = c.call(anc, "digest(bytes32,bytes32,uint32,uint8,uint64)(bytes32)", [eid, root, str(cnt), str(worst), str(ts)])
    esigs = [c.sign_digest(PK[s], ed) for s in ("a", "b")]
    c.send(anc, "closeEpoch(bytes32,bytes32,uint32,uint8,uint64,bytes[])",
           [eid, root, str(cnt), str(worst), str(ts), "[" + ",".join(esigs) + "]"], PK["a"])
    qi = [k for k, r in enumerate(transitions) if r["action"] == 3]
    if qi:
        k = qi[0]
        prf = "[" + ",".join(merkle_proof(leafs, k)) + "]"
        out["proof"] = {"leaf": leafs[k],
                        "ok": c.call(anc, "verifySession(bytes32,bytes32,bytes32[])(bool)", [eid, leafs[k], prf]),
                        "forged": c.call(anc, "verifySession(bytes32,bytes32,bytes32[])(bool)",
                                         [eid, k256(f"{transitions[k]['session_id']}:0".encode()), prf])}

    out["epoch"] = {"id": eid, "root": root, "count": cnt, "worst": worst,
                    "closed": c.call(anc, "closed(bytes32)(bool)", [eid])}

    out["backend"] = "service" if use_service else "torch"
    out["commits"] = len(transitions)
    out["smoothing"] = {"k": 3, "raw_changes": sum(1 for a, b in zip(raw, raw[1:]) if a != b),
                        "smoothed_changes": len(transitions) - 1}
    print(json.dumps(out, indent=2))
    (ROOT / "orchestrator" / f"demo_result_{scen}.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()