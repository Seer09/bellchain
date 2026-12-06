"""Build token sequences from qcore rows. Telemetry only: the truth columns
never enter X."""

import json
from pathlib import Path

import numpy as np

FEATS = ("chsh", "qber", "det", "pairs", "skew", "jitter", "dark")
W = 8  # history tokens
NB = 4  # neighbour tokens: same-region mean, global mean, left link, right link
TOKENS = 1 + W + NB
TYPES = np.array([0] + [1] * W + [2] * NB, np.int64)


def load_episode(path):
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    T = max(r["t"] for r in rows) + 1
    L = max(r["link"] for r in rows) + 1
    F = np.zeros((T, L, len(FEATS)), np.float32)
    Y = np.full((T, L), 255, np.uint8)
    for r in rows:
        F[r["t"], r["link"]] = [r[k] for k in FEATS]
        Y[r["t"], r["link"]] = r["oracle"]
    F[..., 3] = np.log1p(F[..., 3])
    return F, Y


def neighbours(F):
    """[T, L, 4, 7]: region mean, global mean, left, right. Topology is known, so
    using it is not leakage."""
    T, L, _ = F.shape
    half = L // 2
    out = np.zeros((T, L, NB, F.shape[2]), np.float32)
    for reg in range(2):
        lo, hi = reg * half, min((reg + 1) * half, L)
        block = F[:, lo:hi, :]
        s = block.sum(axis=1)
        n = max(hi - lo - 1, 1)
        out[:, lo:hi, 0, :] = ((s[:, None, :] - block) / n)
    out[:, :, 1, :] = (F.sum(axis=1)[:, None, :] - F) / max(L - 1, 1)
    out[:, :, 2, :] = F[:, (np.arange(L) - 1) % L, :]
    out[:, :, 3, :] = F[:, (np.arange(L) + 1) % L, :]
    return out


def build(paths):
    xs, ys = [], []
    for p in paths:
        F, Y = load_episode(p)
        T, L, _ = F.shape
        N = neighbours(F)
        n = T - W
        X = np.zeros((n * L, TOKENS, len(FEATS)), np.float32)
        y = np.zeros(n * L, np.int64)
        k = 0
        for t in range(W, T):
            hist = F[t - W:t].transpose(1, 0, 2)          # [L, W, 7]
            for l in range(L):
                X[k, 0] = F[t, l]
                X[k, 1:1 + W] = hist[l]
                X[k, 1 + W:] = N[t, l]
                y[k] = Y[t, l]
                k += 1
        xs.append(X[:k])
        ys.append(y[:k])
    return np.concatenate(xs), np.concatenate(ys)


def cache(root):
    root = Path(root)
    out = {}
    for seed in (1, 2, 3, 4, 5):
        paths = sorted((root / "mix").glob(f"{seed}_S*.jsonl"))
        X, y = build(paths)
        out[seed] = (X, y)
        print(f"seed {seed}: {len(y):,} samples, classes {np.bincount(y, minlength=4).tolist()}")
    np.savez_compressed(root / "mix" / "tokens.npz",
                        **{f"X{s}": out[s][0] for s in out}, **{f"y{s}": out[s][1] for s in out})
    return out


if __name__ == "__main__":
    cache(Path(__file__).resolve().parents[1] / "data")