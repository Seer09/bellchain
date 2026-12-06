"""Shared helpers for the EKS lab."""
import json, math, os, random, statistics

ROOT = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(ROOT, "results")
os.makedirs(RESULTS, exist_ok=True)


def pct(xs, q):
    if not xs:
        return float("nan")
    s = sorted(xs)
    i = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
    return s[i]


def summary(xs):
    return {
        "n": len(xs),
        "p50": round(pct(xs, 0.50), 2),
        "p95": round(pct(xs, 0.95), 2),
        "p99": round(pct(xs, 0.99), 2),
        "max": round(max(xs), 2),
        "mean": round(sum(xs) / len(xs), 2),
    }


def save(name, payload):
    path = os.path.join(RESULTS, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print("wrote", path)
    return path


def rng(seed):
    return random.Random(seed)
