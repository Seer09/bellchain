# bellchain/node

Policy service: ONNX Runtime behind HTTP, plus a client with a latency benchmark.

```
python bellchain/node/server.py        # 127.0.0.1:8089
python bellchain/node/client.py        # health + 300-request benchmark
```

`POST /decide` takes `{"tokens": [[7 floats] x 13], "attr": false}` — raw simulator
units, normalised inside the service with the `mu`/`sd` saved at export time. It
returns `{"action": 0..3, "probs": [...], "us": ...}`, and with `"attr": true` a
top-3 occlusion attribution over the seven features.

`GET /health` returns the model version and the SHA-256 of the ONNX artifact. The
on-chain `modelVersion` is the version tag; the artifact hash is what a node should
anchor when it registers itself.

Measured on this machine (CPU): 0.27 ms per inference in-process, 0.85 ms p50 /
0.96 ms p95 end-to-end over keep-alive HTTP. The first naive client opened a new
connection per call and measured 12.8 ms — that was protocol overhead, not the model.