# Entangled Key System

Logical entanglement (threshold root, KEKs, leases, witness) over DEKs, with a consortium
ledger for anchoring and a transformer that ranks and explains access decisions.

Everything here is a lab: the design doc, three experiments, and a reference prototype.

| path | what it is |
|---|---|
| `PLAN.md` | design doc, v0.3 — decisions, tensions, hierarchy, latency budget, threat model, measured results (§15) |
| `docs/architecture.html` | the design as one page |
| `docs/results.html` | what the lab found, with numbers |
| `lab/exp1_latency.py` | 20k reads across three quorum topologies, p99 against the 100 ms budget |
| `lab/exp2_attention.py` | transformer vs logistic vs tree on a conjunctive policy; occlusion faithfulness; inference latency |
| `lab/exp2b_tree.py` | tree depth chosen on validation, scored once on test |
| `lab/exp3_revocation.py` | 1.08M reads across five revocation paths; unauthorized window and availability |
| `prototype/eks_demo.py` | 3-of-5 ceremony, KEK/DEK unwrap, lease mint/verify/revoke, tamper and budget rejection |
| `lab/results/` | JSON output + the trained policy (`policy.pt`) the prototype loads |

Run: `python lab/exp1_latency.py`, `python lab/exp2_attention.py`, `python lab/exp3_revocation.py`, `python prototype/eks_demo.py`.
(exp2 must run before the prototype: it writes `lab/results/policy.pt`.)

## Headline findings

- 100 ms holds with regional quorums (p99 60 ms); a global quorum puts 5% of reads over budget.
- 10 s revocation needs three independent bulletin mirrors; one channel costs 5.6% availability.
- The transformer ties a depth-7 tree on accuracy (0.963 vs 0.964). Its justification is attribution (98.5% occlusion sufficiency), not classification.

Crypto note: `cryptography` is not installed here, so the prototype uses SHA-256 keystream and HMAC
as stand-ins for AES-KW and Ed25519, and a dealer for DKG. Structure and failure modes are real;
the primitives are not.