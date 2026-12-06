# BellChain

Entanglement-derived keys, an attention policy that reads the quantum layer, and a
chain that records every decision.

| layer | path | what it does |
|---|---|---|
| simulator | `qcore/` (Rust) | E91/CHSH, depolarising + intercept-resend channels, AR(1) drift, four adversary families, oracle labels |
| policy | `ml/` (PyTorch, CPU) | 13-token transformer over one link plus its neighbours; exported to ONNX |
| service | `node/` (ONNX Runtime) | `POST /decide`, bearer token, rate limit, occlusion attribution |
| chain | `contracts/` (Solidity, Foundry) | node registry, policy floors, per-session ledger with EIP-712 threshold signatures, epoch anchor |
| driver | `orchestrator/` | deploy, register, commit, revoke, anchor |

## Run it

```
anvil --port 8545 --chain-id 31337 &
python bellchain/node/server.py &
python bellchain/orchestrator/demo.py --service --scenario S5   # or S6
python bellchain/orchestrator/p4_chain_test.py                  # contract-only path
```

Each demo replays a held-out episode, commits every decision transition, and closes
an epoch whose root covers those sessions.

## Local settings

Per-machine paths and ports live in `local` at the repo root. It is gitignored on
purpose — keep your anvil port, Foundry path and policy token there, not in code.
`orchestrator/chain.py` reads that file at import, and every value can be
overridden by a real environment variable of the same name.

## Measured

| | |
|---|---|
| policy, held-out seed | macro F1 0.991 (accept .998, harden .985, abort .981, quarantine 1.000) |
| static E91 on the same rows | macro F1 0.344 (zero on harden and quarantine) |
| inference | 0.26 ms ONNX / 0.27 ms in-process, 0.85 ms p50 over HTTP |
| commit gas | 240k per session, 69k revoke, epoch anchor ~150k for a whole epoch |
| contract tests | 20 passing |

## The two demonstrations

**S5, post-selection.** At t=200 the attack starts: S=2.7996, QBER 2.09%, detection
13% against a neighbour baseline near 30%. A per-session Bell test says accept — the
numbers look *better* than normal. The policy quarantines on `skew` (5.61 nats of
evidence), the ledger records it, the epoch closes with worst action 3, the key is
revoked.

**S6, detector blinding.** At t=300: S=2.7872, QBER 1.16%, detection 92.4%. Again a
clean Bell test. The policy quarantines on `pairs`, `det` and `jitter`, which is what
blinding does physically.

Neither attack breaks the inequality. Both are invisible to it. That is the point.