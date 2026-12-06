# bellchain/qcore

Rust core for BellChain: E91 simulation, adversary models, oracle labels, dataset export.

```
cargo test --release          # golden physics + determinism + label sanity
cargo run --release -- golden # print the textbook numbers
cargo run --release -- gen --scenario S5 --sessions 3000 --seed 7 --out ../data/S5.jsonl
```

Throughput on this machine: ~400k session rows/s (release, single core).

## What is modelled

- 2-qubit density matrices (4x4 complex), Bell state, CHSH from `Tr(rho A x B)`.
- Channels: isotropic depolarising, measure-and-resend (intercept-resend), amplitude damping.
- Quantum adversary: partial intercept-resend with fraction q.
- Device adversaries: **post-selection** (Eve decides which pairs are detected, so the
  reported Bell test is healthy but every detected bit is known to her) and **blinding**
  (bright pulses force clicks; the readout is Eve's).
- Drift: shared AR(1) + per-region + per-link, so neighbours move together and a local
  anomaly is separable from weather.

## Golden numbers (must match the Python core to 1e-6)

| state | S | QBER |
|---|---|---|
| clean Bell | 2.828427 | 0 |
| full intercept-resend | 1.414214 | 0.25 |
| depolarising p=0.1 | 2.545584 | 0.05 |
| partial IR q=0.3 | 2.404163 | 0.075 |

## Row fields

`chsh`, `qber`, `det`, `pairs`, `skew`, `jitter`, `dark` are what a node can observe.
`chsh_true`, `qber_true`, `attack`, `aq`, `eta`, `compromised`, `oracle`, `skr` are
simulator ground truth and must never reach the model at inference time.

## Oracle (labels)

```
compromised device            -> QUARANTINE
S_true <= 2 or rate <= 0      -> ABORT_RETRY
rate < 0.25                   -> HARDEN
otherwise                     -> ACCEPT
```

`rate = 1 - 2 H2(qber_true)`, a documented surrogate, not a security theorem.

## Measured blind spot (why this project exists)

On S5 and S6, **100%** of attack rows pass the static E91 test (S > 2, QBER < 11%)
while telemetry separates them cleanly:

| scenario | det vs neighbours | skew | jitter |
|---|---|---|---|
| S5 post-selection | 0.50x | 12.1% | ~1.0x |
| S6 blinding | 2.73x | 0.1% | 0.16x |

That gap is the whole research target: no per-session CHSH test can see it.