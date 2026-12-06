"""Client + latency benchmark for the policy service."""

import http.client
import json
import sys
import time

import urllib.request

URL = "http://127.0.0.1:8089"


_conn = None


def _c():
    global _conn
    if _conn is None:
        _conn = http.client.HTTPConnection("127.0.0.1", 8089, timeout=10)
    return _conn


def decide(tokens, attr=False):
    c = _c()
    c.request("POST", "/decide", body=json.dumps({"tokens": tokens, "attr": attr}),
              headers={"Content-Type": "application/json",
                       "Authorization": "Bearer dev-token"})
    return json.loads(c.getresponse().read())


def health():
    with urllib.request.urlopen(URL + "/health", timeout=5) as r:
        return json.loads(r.read())


def bench(n=300, tokens=None):
    import numpy as np
    rng = np.random.default_rng(0)
    sample = tokens or rng.standard_normal((13, 7)).tolist()
    for _ in range(20):
        decide(sample)
    lat = []
    for _ in range(n):
        t0 = time.perf_counter()
        decide(sample)
        lat.append((time.perf_counter() - t0) * 1000)
    lat.sort()
    return {"n": n, "p50_ms": round(lat[n // 2], 2), "p95_ms": round(lat[int(n * 0.95)], 2),
            "max_ms": round(lat[-1], 2)}


if __name__ == "__main__":
    print(json.dumps({"health": health(), "latency": bench()}, indent=2))