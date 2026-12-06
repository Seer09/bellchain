"""Export the policy to ONNX and prove the exported graph matches PyTorch."""

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

sys.path.insert(0, str(Path(__file__).parent))
import data as D
from model import TransformerPolicy

ROOT = Path(__file__).resolve().parents[1]


def main():
    ck = torch.load(ROOT / "ml" / "policy.pt", weights_only=False)
    net = TransformerPolicy()
    net.load_state_dict(ck["state"])
    net.eval()

    x = torch.randn(1, D.TOKENS, 7)
    t = torch.tensor(D.TYPES)
    torch.onnx.export(net, (x, t), ROOT / "ml" / "policy.onnx",
                      input_names=["tokens", "types"], output_names=["logits"],
                      opset_version=17, dynamo=False)
    from keccak import keccak256
    onnx_path = ROOT / "ml" / "policy.onnx"
    art = keccak256(onnx_path.read_bytes())
    (ROOT / "ml" / "policy_meta.json").write_text(json.dumps({"mu": ck["mu"], "sd": ck["sd"], "tokens": D.TOKENS,
                                                              "keccak": art, "version": "bellchain-attn-v1"}))

    sess = ort.InferenceSession(str(ROOT / "ml" / "policy.onnx"), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(32):
        xb = rng.standard_normal((1, D.TOKENS, 7)).astype(np.float32)
        with torch.no_grad():
            a = net(torch.tensor(xb), t).numpy()
        b = sess.run(None, {"tokens": xb, "types": D.TYPES})[0]
        worst = max(worst, float(np.abs(a - b).max()))

    # latency: torch vs onnxruntime, batch 1, 500 runs each
    def bench(fn, n=500):
        for _ in range(30):
            fn()
        t0 = time.perf_counter()
        for _ in range(n):
            fn()
        return (time.perf_counter() - t0) / n * 1000

    xb = rng.standard_normal((1, D.TOKENS, 7)).astype(np.float32)
    t_ms = bench(lambda: net(torch.tensor(xb), t))
    o_ms = bench(lambda: sess.run(None, {"tokens": xb, "types": D.TYPES}))
    size = (ROOT / "ml" / "policy.onnx").stat().st_size / 1024
    out = {"artifact_keccak": art, "max_abs_diff": round(worst, 7), "torch_ms": round(t_ms, 4), "onnx_ms": round(o_ms, 4),
           "onnx_kb": round(size, 1)}
    print(json.dumps(out, indent=2))
    (ROOT / "ml" / "onnx_report.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()