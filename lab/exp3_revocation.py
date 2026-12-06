"""Experiment 3: what does the 10 s revocation bound actually buy?

A revocation is only as fast as its slowest distribution path. This compares
the ways of getting the news to a verifier under identical traffic, then prices
the availability cost of refusing when the news is stale.
"""
import json
import numpy as np
from common import save

RPS = 300
HOURS = 1.0
CREDS = 30
REVOCATIONS = 10


def stale_windows(t, starts, durs, bound):
    m = np.zeros(len(t), dtype=bool)
    for s, d in zip(starts, durs):
        m |= (t >= s + bound) & (t <= s + d)
    return m


def outage_params(rr, rate=6.0, mean=18.0):
    k = rr.poisson(rate * HOURS)
    return rr.uniform(0, 3600 * HOURS, k), rr.exponential(mean, k)


def simulate(seed=5):
    r = np.random.default_rng(seed)
    n = int(RPS * 3600 * HOURS)
    t = np.sort(r.uniform(0, 3600 * HOURS, n))
    subject = r.integers(0, CREDS, n)

    # enforcement lag in seconds, sampled per revocation
    strategies = {
        "ttl_60s": lambda rr: float(rr.uniform(0, 60)),
        "ttl_600s": lambda rr: float(rr.uniform(0, 600)),
        "epoch_30s": lambda rr: float(rr.uniform(0, 30)),
        "bulletin_10s": lambda rr: float(0.4 + rr.exponential(1.2)),
    }

    out = {}
    for name, sampler in strategies.items():
        rr = np.random.default_rng(seed + 1)
        revoked = rr.choice(CREDS, size=REVOCATIONS, replace=False)
        t_rev = np.sort(rr.uniform(0, 3600 * HOURS - 120, size=REVOCATIONS))
        lags, unauth = [], []
        for c, tr in zip(revoked, t_rev):
            lag = sampler(rr)
            lags.append(lag)
            lo = np.searchsorted(t, tr)
            hi = np.searchsorted(t, tr + lag)
            unauth.append(int((subject[lo:hi] == c).sum()))

        starts, durs = outage_params(rr)
        refused = 0
        if name == "bulletin_10s":
            refused = int(stale_windows(t, starts, durs, 10.0).sum())
        out[name] = {
            "mean_lag_s": round(float(np.mean(lags)), 2),
            "p99_lag_s": round(float(np.percentile(lags, 99)), 2),
            "unauthorized_reads": int(sum(unauth)),
            "unauthorized_pct_of_traffic": round(100.0 * sum(unauth) / n, 4),
            "refused_reads": refused,
            "availability_pct": round(100.0 * (1 - refused / n), 4),
        }

    # same 10 s bound, but three independent mirrors: refuse only if all are stale
    rr = np.random.default_rng(seed + 2)
    revoked = rr.choice(CREDS, size=REVOCATIONS, replace=False)
    t_rev = np.sort(rr.uniform(0, 3600 * HOURS - 120, size=REVOCATIONS))
    lags, unauth = [], []
    for c, tr in zip(revoked, t_rev):
        lag = float(0.4 + rr.exponential(1.2))
        lags.append(lag)
        lo, hi = np.searchsorted(t, tr), np.searchsorted(t, tr + lag)
        unauth.append(int((subject[lo:hi] == c).sum()))
    all_stale = np.ones(len(t), dtype=bool)
    for _ in range(3):
        s, d = outage_params(rr)
        all_stale &= stale_windows(t, s, d, 10.0)
    refused = int(all_stale.sum())
    out["bulletin_10s_mirror3"] = {
        "mean_lag_s": round(float(np.mean(lags)), 2),
        "p99_lag_s": round(float(np.percentile(lags, 99)), 2),
        "unauthorized_reads": int(sum(unauth)),
        "unauthorized_pct_of_traffic": round(100.0 * sum(unauth) / n, 4),
        "refused_reads": refused,
        "availability_pct": round(100.0 * (1 - refused / n), 4),
    }
    return {"rps": RPS, "requests": n, "bound_s": 10.0, "strategies": out}


if __name__ == "__main__":
    res = simulate()
    save("exp3_revocation.json", res)
    print(json.dumps(res["strategies"], indent=2))