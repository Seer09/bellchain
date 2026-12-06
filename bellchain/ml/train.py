"""P2: train the policy on simulator telemetry, compare against the baselines,
and report per-class F1 (the kill criterion from the plan lives here)."""

import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

sys.path.insert(0, str(Path(__file__).parent))
import data as D
from model import MLPPolicy, TransformerPolicy

torch.set_num_threads(8)
ROOT = Path(__file__).resolve().parents[1]
EPOCHS = 4
BATCH = 512
SUBSAMPLE = 60_000


def f1_per_class(y, p, k=4):
    out = []
    for c in range(k):
        tp = int(((p == c) & (y == c)).sum())
        fp = int(((p == c) & (y != c)).sum())
        fn = int(((p != c) & (y == c)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        out.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return out


def evaluate(model, X, types, y, raw):
    y = y.numpy() if torch.is_tensor(y) else np.asarray(y)
    if X.dim() == 3:
        types = types[: X.size(1)]
    model.eval()
    preds = []
    with torch.no_grad():
        for i in range(0, len(X), 4096):
            preds.append(model(X[i:i + 4096], types).argmax(-1))
    p = torch.cat(preds).numpy()
    f1 = f1_per_class(y, p)
    false_q = float(((p == 3) & ~np.isin(y, [3])).sum() / max((p == 3).sum(), 1))
    return {"f1": [round(v, 4) for v in f1], "macro": round(float(np.mean(f1)), 4),
            "acc": round(float((p == y).mean()), 4), "false_quarantine": round(false_q, 4), "pred": p}


def train_one(name, model, Xtr, Ttr, ytr, Xva, Tva, yva, mask=None):
    w = torch.tensor([len(ytr) / (4 * np.bincount(ytr, minlength=4))], dtype=torch.float32).sqrt().squeeze()
    lossf = nn.CrossEntropyLoss(weight=w)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=0.01)
    best, best_state = -1, None
    for ep in range(EPOCHS):
        model.train()
        perm = torch.randperm(len(Xtr))
        tot = 0.0
        for i in range(0, len(perm), BATCH):
            idx = perm[i:i + BATCH]
            xb, tb, yb = Xtr[idx], Ttr, ytr[idx]
            if mask is not None:
                xb, tb = xb[:, :mask], Ttr[:mask]
            opt.zero_grad()
            loss = lossf(model(xb, tb), yb)
            loss.backward()
            opt.step()
            tot += loss.item() * len(idx)
        val = evaluate(model, Xva[:, :mask] if mask else Xva, Tva, yva, None)
        print(f"  {name} ep{ep + 1}: loss {tot / len(Xtr):.3f} val-macroF1 {val['macro']:.3f}")
        if val["macro"] > best:
            best = val["macro"]
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return model


def main():
    z = np.load(ROOT / "data" / "mix" / "tokens.npz")
    Xtr = np.concatenate([z[f"X{s}"] for s in (1, 2, 3)])
    ytr = np.concatenate([z[f"y{s}"] for s in (1, 2, 3)])
    Xva, yva = z["X4"], z["y4"]
    Xte, yte = z["X5"], z["y5"]

    rng = np.random.default_rng(0)
    keep = rng.choice(len(Xtr), min(SUBSAMPLE, len(Xtr)), replace=False)
    Xtr, ytr = Xtr[keep], ytr[keep]

    mu = Xtr.reshape(-1, Xtr.shape[-1]).mean(0)
    sd = Xtr.reshape(-1, Xtr.shape[-1]).std(0) + 1e-6
    norm = lambda a: (a - mu) / sd

    Ttr = torch.tensor(D.TYPES)
    Xtr_t = torch.tensor(norm(Xtr))
    ytr_t = torch.tensor(ytr)
    Xva_t, yva_t = torch.tensor(norm(Xva)), torch.tensor(yva)
    Xte_t, yte_t = torch.tensor(norm(Xte)), torch.tensor(yte)

    results = {}

    # rule baseline: static E91 test on the raw observed numbers
    p = np.where((Xte[:, 0, 0] > 2.0) & (Xte[:, 0, 1] < 0.11), 0, 2)
    f1 = f1_per_class(yte, p)
    results["static_e91"] = {"f1": [round(v, 4) for v in f1], "macro": round(float(np.mean(f1)), 4),
                             "acc": round(float((p == yte).mean()), 4)}

    torch.manual_seed(0)
    mlp = MLPPolicy(Xtr.shape[1] * Xtr.shape[2])
    train_one("mlp_flat", mlp, Xtr_t.reshape(len(Xtr_t), -1), Ttr, ytr_t,
              Xva_t.reshape(len(Xva_t), -1), Ttr, yva_t)
    r = evaluate(mlp, Xte_t.reshape(len(Xte_t), -1), Ttr, yte_t, Xte)
    results["mlp_flat"] = r

    torch.manual_seed(0)
    tfl = TransformerPolicy()
    train_one("per_link", tfl, Xtr_t, Ttr, ytr_t, Xva_t, Ttr, yva_t, mask=1 + D.W)
    r = evaluate(tfl, Xte_t[:, : 1 + D.W], Ttr, yte_t, Xte)
    results["per_link_transformer"] = r

    torch.manual_seed(0)
    full = TransformerPolicy()
    train_one("full", full, Xtr_t, Ttr, ytr_t, Xva_t, Ttr, yva_t)
    r = evaluate(full, Xte_t, Ttr, yte_t, Xte)
    results["full_transformer"] = r

    # latency, batch 1
    full.eval()
    one = Xte_t[:1]
    with torch.no_grad():
        for _ in range(20):
            full(one, Ttr)
        t0 = time.perf_counter()
        for _ in range(200):
            full(one, Ttr)
        lat = (time.perf_counter() - t0) / 200 * 1000
    results["latency_ms_batch1"] = round(lat, 3)

    # time to detect on a held-out S5 episode (attack starts at t=200, link 7)
    Xe, ye = D.build([ROOT / "data" / "mix" / "5_S5.jsonl"])
    with torch.no_grad():
        preds = full(torch.tensor(norm(Xe)), Ttr).argmax(-1).numpy()
    L = 12
    W = D.W
    first = None
    for i, pr in enumerate(preds):
        t = W + i // L
        if pr == 3 and (i % L) == 7 and t >= 200:
            first = t - 200
            break
    results["ttd_sessions"] = first

    clean = {k: ({kk: vv for kk, vv in v.items() if kk != "pred"} if isinstance(v, dict) else v)
             for k, v in results.items()}
    (ROOT / "ml" / "results.json").write_text(json.dumps(clean, indent=2))
    print(json.dumps(clean, indent=2))

    torch.save({"state": full.state_dict(), "mu": mu.tolist(), "sd": sd.tolist()}, ROOT / "ml" / "policy.pt")


if __name__ == "__main__":
    main()