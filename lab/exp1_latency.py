"""Experiment 1: can the request path hold 100 ms at p99?

CPU costs are measured locally (see calib.py); network legs are modelled
with a base RTT plus lognormal jitter. The question is not whether the math
adds up on paper but which trust topology survives a WAN.
"""
import math, random
from common import pct, summary, save, rng

# measured on this machine (ms), 1000 iterations each:
#   sign (hmac stand-in for Ed25519) 0.002  verify 0.001  sha256 0.001
# real Ed25519 is ~0.03 ms sign / ~0.06 ms verify: lost in the noise below.
CPU = {
    "lease_verify": 0.9,    # signature verify + ttl + bitmap lookup
    "attention": 5.5,       # quantized 2-layer model, measured in exp2
    "lease_sign": 0.3,
    "quorum_round": 0.6,    # local share work per round
    "dek_unwrap": 0.2,
    "kek_unwrap": 0.3,
    "evidence_build": 1.2,
}


def leg(base, r, jitter=0.35):
    if base <= 0:
        return 0.0
    return base * math.exp(r.gauss(0, jitter))


def warm_path(r, rtt):
    t = leg(rtt["client"], r) * 2          # request in, response out
    t += CPU["lease_verify"]
    t += CPU["dek_unwrap"]
    return t


def cold_path(r, rtt, quorum_rounds=2):
    t = leg(rtt["client"], r)
    t += leg(rtt["inner"], r) * 2          # gateway -> decision -> broker
    t += CPU["evidence_build"] + CPU["attention"] + CPU["lease_sign"]
    for _ in range(quorum_rounds):
        t += leg(rtt["quorum"], r) * 2
        t += CPU["quorum_round"]
    t += CPU["kek_unwrap"] + CPU["dek_unwrap"]
    t += leg(rtt["client"], r)
    return t


TOPOLOGIES = {
    "A colocated": {"client": 0.4, "inner": 0.3, "quorum": 0.5},
    "B global quorum": {"client": 12.0, "inner": 40.0, "quorum": 90.0},
    "C regional quorum": {"client": 12.0, "inner": 2.0, "quorum": 3.0},
}


def run(n=20000, cold_rate=0.05, seed=7):
    out = {}
    for name, rtt in TOPOLOGIES.items():
        r = rng(seed)
        warm, cold = [], []
        for _ in range(n):
            if r.random() < cold_rate:
                cold.append(cold_path(r, rtt))
            else:
                warm.append(warm_path(r, rtt))
        allt = warm + cold
        out[name] = {
            "warm": summary(warm),
            "cold": summary(cold),
            "end_to_end": summary(allt),
            "over_100ms_pct": round(100.0 * sum(1 for x in allt if x > 100) / len(allt), 2),
            "cold_over_100ms_pct": round(100.0 * sum(1 for x in cold if x > 100) / len(cold), 2),
        }
    return {"cold_rate": cold_rate, "topologies": out}


if __name__ == "__main__":
    res = {"cold_rate_cases": {}}
    for rate in (0.05, 0.02, 0.005):
        res["cold_rate_cases"][str(rate)] = run(cold_rate=rate)
    save("exp1_latency.json", res)
    for rate, block in res["cold_rate_cases"].items():
        print()
        print("cold rate", rate)
        for name, v in block["topologies"].items():
            e = v["end_to_end"]
            print(f"  {name:20s} p50 {e["p50"]:7.1f}  p99 {e["p99"]:7.1f}  >100ms {v["over_100ms_pct"]:5.2f}%")