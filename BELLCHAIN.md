# BellChain — build plan

v1.0 · toolchain verified on this machine · supersedes the earlier sketch

## 0. What BellChain is

A testbed with five pieces:

- `qcore` — Rust library + CLI: E91 density-matrix simulation, channel and adversary models, CHSH/QBER, dataset export.
- `node` — Rust daemon: runs sessions, calls the ONNX policy, signs, submits to chain, watches the revocation bulletin.
- `contracts` — Solidity: node registry, session ledger with a physics floor, revocation, policy registry.
- `ml` — Python: dataset build, training, calibration, baselines, ONNX export.
- `experiments` — Python: scenario matrix, metrics, figures.

One sentence of guarantee: **no key is used unless a decision says so, and no decision outlives the physics it was made on.**

Not in scope: real QKD hardware, production key custody, anonymity, or a token.

## 1. Environment (verified, not assumed)

| item | state | location |
|---|---|---|
| Rust / cargo | 1.93.1, `x86_64-pc-windows-msvc`; a hello-world links | `%USERPROFILE%\.cargo` |
| MSVC | `vcvars64.bat` present, `cl` reachable through it | `D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat` |
| Foundry | 1.10.1 (forge, anvil), solc 0.8.24 downloaded and a contract compiled | `D:\tools\foundry` (on user PATH) |
| Python | 3.14.3, torch 2.15.0+cpu, numpy, scipy, onnx, onnxruntime | `C:\Python314` |
| Node | 24.13.0, npm 11.6.2 | — |
| GPU | GTX 1650, 4 GB, CUDA 13 toolkit; torch is CPU-only | — |
| Disk | D: 231 GB free | — |

Decisions taken from this:

1. **Rust only**, no C++. `alloy` (EVM), `ort` (ONNX), `ndarray`/`num-complex` (density matrices) all live there; one toolchain beats two.
2. **Train on CPU.** The model is ≤600k parameters; the GTX 1650 is weaker than the CPU for this size and `torch 2.10.0+cu128` for cp314 would cost 2.5 GB and add driver risk. The 3 GB VRAM number becomes a *deployment* constraint to demonstrate, not a training need. If we ever scale, the wheel exists (`torch 2.10.0+cu128`, win_amd64, cp314).
3. **Contracts on D:** already done; `forge` and `anvil` resolve on PATH in new shells.
4. Every build script starts with `vcvars64.bat` when it touches native code; `forge install` needs the git that is already on PATH.

## 2. The claims under test

### 2.1 The claim we are dropping

"Attention beats a static E91 threshold at catching intercept-resend." Our own physics core says no: at 30% intercept-resend, S = 2.404 and QBER = 7.5% — a static test accepts it, and **it is correct to**, because S > 2 is a security certificate, not a detection rule. That key is short, not broken. Beating the threshold there measures nothing.

### 2.2 The two claims that survive

- **H1 (utility).** Under benign, non-stationary drift, a cross-link adaptive policy preserves more secret-key rate than a fixed threshold at the same accepted-Eve rate. Metric: SKR retained, false-quarantine rate.
- **H2 (security).** Cross-link attention detects **device-assumption attacks** — detector blinding, efficiency mismatch, basis-dependent timing, attacks concentrated in the estimation window — that no per-session CHSH test can see. Metric: detection at matched false-quarantine, time-to-detect in sessions.

Both are falsifiable by two baselines: a per-link model given aggregated neighbour summaries, and a rules test on the auxiliary channels (count rate, timing, basis skew). If either matches the full model, the attention is decoration.

### 2.3 Labels: imitate an oracle, not "Eve present"

Eve present is the wrong label — partial interception is a rate tax, not a break. The label is the action a policy with access to the **true** channel state would take:

```
if device is compromised (blinding, efficiency attack):  QUARANTINE
elif S <= 2 or rate(QBER) <= 0:                          ABORT_RETRY
elif rate(QBER) < r_min or S < 2.4:                      HARDEN
else:                                                    ACCEPT
```

This is a policy, not a theorem, and it is documented as such. Its value is that it creates a consistent target and an upper bound: a model that matches the oracle from telemetry alone has recovered the security-relevant state; one that beats it is exploiting simulator artefacts.

**Design requirement that follows:** every attack we claim to detect must leave a signature in the observable telemetry (count-rate asymmetry, timing jitter, basis-dependent detection). If it does not, the experiment measures the simulator's leak, not physics. Each attack model gets an explicit `observable_signature` test before it enters the dataset.

## 3. Architecture

```
  Alice ──┐                        ┌── Bob
          ├── qcore: E91 session ──┤        telemetry (S, QBER, rates, timing)
  Carol ──┘        │               └── Dave            │
                   │                                  ▼
                   │                         node: ONNX policy (4 actions + attribution)
                   │                                  │
                   │            ┌─────────────────────┴──────────────────┐
                   │            ▼                                        ▼
                   │    bulletin mirrors (off-chain, ≤10 s)     SessionLedger (on-chain, async)
                   │            │                                        │
                   └────────────┴──────────────► key usable / revoked ◄───┘
```

The chain is the durable record, not the delivery path. A node may use a key optimistically; if the commit later reverts or the session is revoked, the cascade fires within one bulletin bound. This is the same bounded-optimism split as the EKS plan, and it is what keeps decision latency off the block time.

## 4. Data contracts

### 4.1 On-chain record

```solidity
struct SessionRecord {
    bytes32 sessionId;        // keccak256(linkId, epoch, nonce)
    bytes32 linkId;           // keccak256(nodeA, nodeB, path)
    bytes32 keyCommitment;    // keccak256(key, nonce); opening deferred until retirement
    bytes32 evidenceHash;     // hash of the telemetry vector the model saw
    bytes32 attributionHash;  // hash of top-k attribution claims
    bytes32 modelVersion;
    // scalars are ordered for storage packing: all five share one slot (19 bytes)
    uint16  chshScaled;       // S * 1e4
    uint16  qberScaled;       // QBER * 1e4
    uint16  detectionScaled;  // detection rate * 1e4
    uint8   action;           // 0 ACCEPT, 1 HARDEN, 2 ABORT_RETRY, 3 QUARANTINE
    uint32  pairCount;
    uint64  observedAt;
}
```

Rules the contract enforces:

- `action == ACCEPT` requires `chshScaled >= minChsh` **and** `qberScaled <= maxQber`. The floor is a veto, never a grant: the model may narrow, not widen.
- Commit requires `t` distinct attestation signatures over the EIP-712 digest (t-of-n orgs), not one node's word.
- `attributionHash` covers claims (feature id, delta), never raw attention weights — weights are not bit-reproducible across hardware and could never be re-checked.
- `keyCommitment` may only be opened after the session is retired; otherwise a leaked nonce turns the chain into a key oracle.
- `QUARANTINE` requires `t` attestations and emits the evidence hash that justified it.

### 4.2 Model input

L = 26 tokens: `[CURR]` (8 features), 16 `[HIST]` of the same link, 8 `[NEIGH]` of adjacent links, 1 `[GLOBAL]` drift estimate. Each history/neighbour token carries a relative-time embedding and a link-id embedding. d_model 64, 4 heads, 3 layers, FF 128 — roughly 250k parameters.

## 5. Contracts (Foundry)

| contract | surface | invariant |
|---|---|---|
| `NodeRegistry` | `register(role, pubkey)`, `setStatus`, `reputationOf` | status changes need t-of-n; reputation is derived, never an admin setter |
| `SessionLedger` | `commitSession(SessionRecord, sigs)`, `revokeSession(id, reason, sigs)`, `openCommitment` | no ACCEPT below the physics floor; no commit without t signatures; revocation is idempotent |
| `PolicyRegistry` | `approveModel(hash)`, `setPhysicsFloors`, `epochOf` | a node cannot commit a decision from an unapproved model hash |

Tests: unit per rule, fuzz on scalar bounds, invariants (`no accept below floor`, `revocation monotone`, `reputation bounded`), gas snapshot per function. Measured on 0.8.24: commit 240k (cold, 7 slots — every session is cold), revoke 69k, open 32k, deploy 1.28M. Per-session commits are a testbed affordance; production batches session roots per epoch, which is the only way the write cost stops scaling with session count.

## 6. Physics core (Rust)

Scope: 4×4 complex density matrix; Bell state; Kraus channels — depolarizing, dephasing, amplitude damping/loss, dark counts; attacks — full and partial intercept-resend, detector blinding, efficiency mismatch, basis-dependent timing; drift process shared across links with per-link correlation; CHSH and QBER from the state, never from a random draw.

Already validated in Python (`qkd/e91_core.py`): clean S = 2.8284, full IR S = 1.4142 and QBER 25%, partial and depolarizing sweeps linear. The Rust port must reproduce those numbers as a golden test to 1e-6.

Outputs per session: the record fields, the true channel state (for the oracle), and the telemetry vector (for the model). Same seed → identical bytes.

## 7. ML

- Dataset: 120k sessions across 12 links, 6 scenarios, domain-randomised device parameters so the model cannot invert the simulator's constants.
- Split by **scenario instance and noise regime**, not by sample — otherwise the model memorises the drift process.
- Loss: cross-entropy on oracle action + temperature calibration on a held-out calibration set.
- Export: ONNX opset 17, fixed shapes, `modelVersion = keccak256(onnx bytes)`. Determinism check: same input, 1,000 runs, one output bit-pattern.
- Budget: inference p99 ≤ 2 ms on CPU; parameters ≤ 600k; VRAM if ever moved ≤ 3 GB.

## 8. Experiments

| id | scenario | what it must show |
|---|---|---|
| S1 | clean, stationary | no false quarantine |
| S2 | regional drift, all links | H1: SKR retained vs fixed threshold |
| S3 | full IR on one link | sanity: everyone catches it |
| S4 | partial IR 10–25% | H1: rate tax recognised, not aborted |
| S5 | blinding on one detector | H2: caught by telemetry, invisible to S |
| S6 | Byzantine node forging S | caught by attestations, not by the model |

Baselines: static E91, EWMA/CUSUM, MLP (no attention), per-link transformer (history only), full cross-link, and per-link + neighbour-summary features. Metrics: F1/AUROC per attack class, false quarantine, time-to-detect, SKR retained, decision latency, gas, VRAM.

## 9. Phases and exit criteria

| phase | work | exit criterion | effort |
|---|---|---|---|
| P0 | toolchain | forge builds, torch runs, cargo links | done |
| P1 | physics core in Rust | golden numbers match to 1e-6; 100k sessions/s on one core; every attack has a measurable telemetry signature | 2–3 d |
| P2 | dataset + baselines | static, EWMA, MLP, per-link numbers on S1–S6; neighbour-summary baseline runs | 3–4 d |
| P3 | contracts | all tests green, fuzz 10k runs, gas targets met | 2–3 d |
| P4 | node + integration | one command: anvil + 5 nodes + 200 sessions + a revocation, end to end | 3–4 d |
| P5 | experiments + report | full matrix, ablations, a page of real numbers | 3–4 d |

## 10. Risks and kill criteria

- **Simulator realism.** If the model can recover the attack parameter from features the real world does not expose, the result is fiction. Mitigation: domain randomisation, held-out regimes, signature tests per attack.
- **Attention parity.** If the neighbour-summary baseline is within 2 F1 points of the full model, drop cross-link attention and report it. This is the same result our EKS lab already produced on tabular evidence; expecting it here is honest.
- **Invisible attacks.** If blinding leaves no telemetry signature at the chosen fidelity, H2 is unprovable — say so, do not tune the simulator until it leaks.
- **Windows/ONNX friction.** `ort` needs `onnxruntime.dll` on the path (`ORT_DYLIB_PATH`); pin the version in the repo.
- **Chain latency.** anvil is instant; a real chain is not. Keep the optimistic-use path explicit or the demo quietly assumes instant finality.

## 11. What done looks like

One command, `experiments/run.py --scenario S5`, produces: a live anvil chain, five nodes, a session where the CHSH number stays above 2.8 and the model nonetheless quarantines the link, the revocation landing inside 10 s, the key commitment opened after retirement, and a printed table of gas, latency, and the attribution that justified the call.

## 12. Open decisions

1. Real chain target after anvil — none needed for the research; pick one only if a deployment partner appears.
2. Whether HARDEN means stronger privacy amplification (a real key-rate cut) or a shorter TTL (an operational cut). The simulator can model the first; the second is cheaper to demo.
3. Quarantine authority: automatic on model output, or automatic only for a hard subset and t-of-n for the rest.
4. Whether the EKS lease layer is wired in as Phase 6, so a flagged session cascades to data keys, or kept out of scope for the paper.