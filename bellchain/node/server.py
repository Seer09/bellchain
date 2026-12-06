"""Node policy service: ONNX Runtime behind a tiny HTTP endpoint."""

import json
import os
import time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[1]
META = json.loads((ROOT / "ml" / "policy_meta.json").read_text())
MU = np.array(META["mu"], np.float32)
SD = np.array(META["sd"], np.float32)
TYPES = np.array([0] + [1] * 8 + [2] * 4, np.int64)
FEATS = ("chsh", "qber", "det", "pairs", "skew", "jitter", "dark")
MODEL_VERSION = META["version"]
MODEL_HASH = META["keccak"]
TOKEN = os.environ.get("POLICY_TOKEN", "dev-token")
RATE = {"t": 0.0, "n": 0}
ARTIFACT = sha256((ROOT / "ml" / "policy.onnx").read_bytes()).hexdigest()

SESSION = ort.InferenceSession(str(ROOT / "ml" / "policy.onnx"), providers=["CPUExecutionProvider"])


def allow():
    now = time.time()
    if now - RATE["t"] >= 1.0:
        RATE["t"], RATE["n"] = now, 0
    RATE["n"] += 1
    return RATE["n"] <= 2000


def infer(x):
    return SESSION.run(None, {"tokens": x, "types": TYPES})[0][0]


def softmax(v):
    e = np.exp(v - v.max())
    return e / e.sum()


def decide(raw, want_attr):
    x = ((np.asarray(raw, np.float32) - MU) / SD)[None]
    if x.shape != (1, 13, 7):
        raise ValueError(f"expected 13x7 tokens, got {x.shape}")
    logits = infer(x)
    out = {"action": int(logits.argmax()), "probs": [round(float(p), 6) for p in softmax(logits)]}
    if want_attr:
        drops = []
        for f in range(7):
            z = x.copy()
            z[0, :, f] = 0.0
            drops.append(float(logits[3] - infer(z)[3]))
        order = np.argsort(drops)[::-1][:3]
        out["top"] = [{"feature": FEATS[i], "drop": round(drops[i], 3)} for i in order]
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True, "model": MODEL_VERSION, "model_hash": MODEL_HASH, "artifact_sha256": ARTIFACT,
                             "provider": SESSION.get_providers()[0]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/decide":
            return self._send(404, {"error": "not found"})
        if self.headers.get("Authorization", "") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "unauthorized"})
        if not allow():
            return self._send(429, {"error": "rate limited"})
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            t0 = time.perf_counter()
            out = decide(body["tokens"], bool(body.get("attr")))
            out["us"] = round((time.perf_counter() - t0) * 1e6, 1)
            self._send(200, out)
        except Exception as e:
            self._send(400, {"error": str(e)[:200]})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", 8089), Handler)
    print(f"policy service on 8089, model {MODEL_VERSION}, artifact {ARTIFACT[:16]}")
    srv.serve_forever()