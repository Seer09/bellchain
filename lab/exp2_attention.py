"""Experiment 2: does the transformer earn its place, and at what latency?

Ground truth is a deny policy built from conjunctions (corner regions), which
a linear model cannot carve and a pairwise-interaction model can. The question
is not whether attention can classify, but whether it can explain.
"""
import json, time
import numpy as np
import torch
import torch.nn as nn
from common import save

torch.manual_seed(11)
np.random.seed(11)

FEATS = ["assurance", "posture", "anomaly", "geo", "quorum", "sensitivity"]
D = len(FEATS)


def deny_policy(x):
    a, p, an, g, q, s = [x[:, i] for i in range(D)]
    d1 = (an > 0.80) & (a < 0.55)
    d2 = (g > 0.85) & (p < 0.30)
    d3 = (q < 0.20) & (s > 0.85)
    d4 = (a * p < 0.03)
    return d1 | d2 | d3 | d4


def make_data(n, seed=0, noise=0.02):
    r = np.random.default_rng(seed)
    x = r.uniform(0, 1, size=(n, D)).astype(np.float32)
    grant = (~deny_policy(x)).astype(np.float32)
    flip = r.random(n) < noise
    grant[flip] = 1 - grant[flip]
    return x, grant


def auc(y, s):
    y = np.asarray(y)
    pos = y.sum()
    neg = len(y) - pos
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s), dtype=float)
    ranks[order] = np.arange(len(s))
    return float((ranks[y == 1].sum() - pos * (pos - 1) / 2) / (pos * neg))


class Enc(nn.Module):
    def __init__(self, d=32, heads=4, layers=2):
        super().__init__()
        self.val = nn.Linear(1, d)
        self.mod = nn.Parameter(torch.randn(D, d) * 0.02)
        self.cls = nn.Parameter(torch.randn(d) * 0.02)
        layer = nn.TransformerEncoderLayer(d, heads, dim_feedforward=64,
                                           dropout=0.0, batch_first=True,
                                           norm_first=True)
        self.enc = nn.TransformerEncoder(layer, layers)
        self.head = nn.Linear(d, 1)

    def forward(self, x):
        b = x.shape[0]
        tok = self.val(x.unsqueeze(-1)) + self.mod.unsqueeze(0)
        cls = self.cls.unsqueeze(0).unsqueeze(0).expand(b, 1, -1)
        h = self.enc(torch.cat([cls, tok], dim=1))
        return self.head(h[:, 0]).squeeze(-1)


def train_transformer(x, y, epochs=90, bs=256):
    m = Enc()
    opt = torch.optim.AdamW(m.parameters(), lr=3e-3, weight_decay=3e-3)
    lossf = nn.BCEWithLogitsLoss()
    X, Y = torch.from_numpy(x), torch.from_numpy(y)
    m.train()
    for _ in range(epochs):
        perm = torch.randperm(len(X))
        for i in range(0, len(X), bs):
            idx = perm[i:i + bs]
            opt.zero_grad()
            loss = lossf(m(X[idx]), Y[idx])
            loss.backward()
            opt.step()
    m.eval()
    return m


def with_interactions(x):
    cols = [x]
    for i in range(D):
        for j in range(i + 1, D):
            cols.append((x[:, i] * x[:, j])[:, None])
    return np.concatenate(cols, axis=1)


def gini(y):
    p = float(y.mean()) if len(y) else 0.0
    return 2 * p * (1 - p)


def build_tree(x, y, depth=0, max_depth=3, min_leaf=80):
    if depth >= max_depth or len(y) < 2 * min_leaf or y.min() == y.max():
        return ("leaf", float(y.mean()))
    best = None
    base = gini(y) * len(y)
    for f in range(x.shape[1]):
        for thr in np.quantile(x[:, f], np.linspace(0.05, 0.95, 19)):
            mask = x[:, f] <= thr
            nl = int(mask.sum())
            if nl < min_leaf or len(y) - nl < min_leaf:
                continue
            g = gini(y[mask]) * nl + gini(y[~mask]) * (len(y) - nl)
            if best is None or g < best[0]:
                best = (g, f, thr)
    if best is None or best[0] > base * 0.999:
        return ("leaf", float(y.mean()))
    _, f, thr = best
    mask = x[:, f] <= thr
    return ("node", f, thr, build_tree(x[mask], y[mask], depth + 1, max_depth, min_leaf),
            build_tree(x[~mask], y[~mask], depth + 1, max_depth, min_leaf))


def tree_predict(node, x):
    out = np.zeros(len(x), dtype=np.float32)
    idx = np.arange(len(x))
    stack = [(node, idx)]
    while stack:
        n, ii = stack.pop()
        if n[0] == "leaf":
            out[ii] = n[1]
        else:
            _, f, thr, lo, hi = n
            m = x[ii, f] <= thr
            stack.append((lo, ii[m]))
            stack.append((hi, ii[~m]))
    return out


def train_logistic(x, y, epochs=400, lr=0.02):
    X, Y = torch.from_numpy(x), torch.from_numpy(y)
    lin = nn.Linear(x.shape[1], 1)
    nn.init.zeros_(lin.weight)
    nn.init.zeros_(lin.bias)
    opt = torch.optim.Adam(lin.parameters(), lr=lr, weight_decay=1e-4)
    lossf = nn.BCEWithLogitsLoss()
    for _ in range(epochs):
        opt.zero_grad()
        lossf(lin(X).squeeze(-1), Y).backward()
        opt.step()
    lin.eval()
    return lin


def main():
    xtr, ytr = make_data(12000, seed=1)
    xte, yte = make_data(3000, seed=2)
    print("grant rate", float(ytr.mean()))

    tf = train_transformer(xtr, ytr)
    with torch.no_grad():
        stf = tf(torch.from_numpy(xte)).numpy()

    lin = train_logistic(xtr, ytr)
    with torch.no_grad():
        slin = lin(torch.from_numpy(xte)).squeeze(-1).numpy()

    xitr, xite = with_interactions(xtr), with_interactions(xte)
    mu, sd = xitr.mean(0), xitr.std(0) + 1e-6
    xitr, xite = (xitr - mu) / sd, (xite - mu) / sd
    lin_i = train_logistic(xitr, ytr)
    with torch.no_grad():
        slin_i = lin_i(torch.from_numpy(xite)).squeeze(-1).numpy()

    tree = build_tree(xtr, ytr, max_depth=3)
    stree = tree_predict(tree, xte)

    # occlusion attribution on 400 held-out requests
    sub = xte[:400]
    with torch.no_grad():
        base = tf(torch.from_numpy(sub)).numpy()
    mean = xtr.mean(0)
    attrs = np.zeros_like(sub)
    for i in range(D):
        xo = sub.copy()
        xo[:, i] = mean[i]
        with torch.no_grad():
            attrs[:, i] = base - tf(torch.from_numpy(xo)).numpy()
    top1 = np.abs(attrs).argmax(axis=1)
    top1_val = np.abs(attrs)[np.arange(len(sub)), top1]
    suff = float((top1_val > 0.2).mean())

    tf.eval()
    one = torch.from_numpy(xte[:1])
    ts = []
    with torch.inference_mode():
        for _ in range(50):
            tf(one)
        for _ in range(200):
            t0 = time.perf_counter()
            tf(one)
            ts.append((time.perf_counter() - t0) * 1000)
    ts.sort()

    out = {
        "grant_rate": round(float(ytr.mean()), 3),
        "auc": {
            "transformer": round(auc(yte, stf), 4),
            "logistic_raw": round(auc(yte, slin), 4),
            "logistic_interactions": round(auc(yte, slin_i), 4),
            "tree_depth3": round(auc(yte, stree), 4),
        },
        "params": {"transformer": int(sum(p.numel() for p in tf.parameters())),
                   "logistic_interactions": int(lin_i.weight.numel())},
        "occlusion": {"sufficiency_top1": round(suff, 3),
                      "mean_top1_delta_logit": round(float(top1_val.mean()), 3)},
        "inference_ms": {"p50": round(ts[100], 3), "p99": round(ts[197], 3)},
    }
    torch.save(tf.state_dict(), "lab/results/policy.pt")
    np.save("lab/results/policy_mean.npy", mean)
    save("exp2_attention.json", out)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()