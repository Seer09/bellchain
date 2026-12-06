# Entangled Key System (EKS) — DEK profile

v0.3 · locked: **data-encryption keys** · **consortium of several orgs** · **100 ms decision-to-use**
v0.3 adds §15: what the lab measured, and the four design changes it forced. Design text above is unchanged from v0.2.

## 0. Decisions locked

| # | Question | Answer | What it forces |
|---|---|---|---|
| D1 | What is protected | DEKs for data at rest | Envelope hierarchy; budgeted leases replace one-shot nullifiers; destruction is not revocation |
| D2 | Trust topology | Several mutually distrusting orgs | DKG ceremony (no trusted dealer); consortium chain; org-diverse quorum; governance over model and policy |
| D3 | Latency | 100 ms decision-to-use | Consensus leaves the hot path; anchoring is asynchronous; the guarantee weakens to bounded-window optimism |

Unanswered from v0.1: quantum or logical entanglement. **Working assumption: logical.** A consortium cannot share entangled photons across org boundaries today, so physical entanglement stays an optional entropy source for the root. Revisit only if a partner actually operates a QKD link.

## 1. What changed from v0.1

| v0.1 | v0.2 | Why |
|---|---|---|
| One-shot nullifier per use | Lease with a use and byte budget | DEKs are read repeatedly; a one-shot design would be unusable |
| `Used` requires an anchored decision | Lease requires a signed decision; anchor lands within one epoch | 100 ms forbids a consensus round-trip on the request path |
| Cascade = deny all members | Cascade = deny; **destroy** is a separate, two-person, delayed operation | Revoking authorization must never silently destroy data |
| Single custodian, Shamir split | t-of-n DKG across orgs, org-diversity enforced | A dealer who assembles the root is exactly the party the consortium exists to distrust |
| Attention on every request | Attention on authorization decisions and anomaly triage | Per-op inference at DEK volume is waste; per-lease inference is where the stakes are |
| DEKs derived from the root | DEKs random, wrapped under KEKs | A derived DEK cannot be crypto-shredded without shredding the root |

## 2. Three tensions the answers create

**T1 — Reuse versus one-shot.** A DEK is used thousands of times; a nullifier is spent once. Resolution: the unit of authorization becomes a *lease* over a key domain with a budget (`max_ops`, `max_bytes`) and a short TTL. Consumption is aggregated, not per-use. Residual: budget exhaustion mid-stream is a real error path that must be designed, not discovered.

**T2 — Anchor versus 100 ms.** You cannot both consult consensus and answer in 100 ms, in a WAN across orgs. Resolution: the online path is signed by an epoch-delegated authority and verified locally; the anchor is asynchronous, batched per epoch; conflicts are detected at reconciliation. Residual: up to one epoch of decisions can be unauthorized by a compromised node before its credential is revoked. This is the central risk in the design and must be written down in the security case, not hidden behind 'eventually consistent'.

**T3 — Destroy versus cascade.** 'No member outlives its set' is correct for authorization and catastrophic for data. Resolution: two distinct, non-overlapping state transitions. `Revoke` removes access and is reversible. `Destroy` removes material and is irreversible, requiring a two-person quorum, a delay window, and an explicit chain event. Cascade can revoke; cascade may never destroy.

## 3. Entanglement, consortium-grade

The root `rho` is produced by **t-of-n DKG** across the member orgs (FROST or GG20-class). No party ever assembles it, including the ceremony operator. The transcript is hashed and anchored; each org attests its own share.

- **Org diversity** is an enforced invariant: `t` must exceed the share count of any single org, checked in chaincode at `SetCreated`. Without it, 3-of-5 is really 1-of-1 with extra steps.
- **Members are KEKs, not DEKs.** L1 keys are derived from `rho` (`k_d = HKDF(rho, domain || epoch)`), witness-backed, and threshold-held. L2 DEKs are random and wrapped — leaves, outside the derivation graph. This is the correction that makes destruction possible.
- **Witness W** proves every L1 member shares one root and one ceremony. Options by cost: Merkle root + threshold signature, then Pedersen + Schnorr, then a recursive proof over the DKG transcript at P3.

## 4. Key hierarchy (the core of the design)

| Tier | Holder | Lifetime | Unseal cost | Rotation | Blast radius |
|---|---|---|---|---|---|
| **L0 root** | DKG shares in each org's HSM; never whole | Years | Rare, ceremony-grade | Re-DKG | Everything |
| **L1 KEK** | Threshold shares, per tenant × data domain | Unsealed into a broker for a lease (≤ 15 min) | 25–40 ms cold, then cached | Quarterly, or on incident | Every object in the domain |
| **L2 DEK** | Wrapped under KEK, stored beside the ciphertext | Object version | ~0.2 ms local (AES-KW) | New object version, rewrap | One object |

The point of the hierarchy: **quorum cost is amortized at L1, so the L2 path never touches a quorum and never touches the chain.** Without this split, 100 ms is not reachable across orgs.

## 5. Latency budget (targets; validated on the P1 bench, not assumed)

| Segment | Warm p99 | Cold p99 |
|---|---|---|
| TLS, authN, request context | 6 ms | 6 ms |
| Lease verify (signature, TTL, revocation bitmap) | 2 ms | 2 ms |
| Verdict lookup, cached | 0.5 ms | — |
| Attention scoring (grant path only) | — | 6 ms |
| Quorum KEK unseal | — | 30–40 ms |
| Local DEK unwrap | 1 ms | 1 ms |
| Service hop + queueing inside the VPC | 15 ms | 20 ms |
| **Total** | **~25 ms** | **~75 ms** |

**Forbidden on the hot path:** consensus, chain RPC, per-use ledger writes, quorum unseal when a KEK is cached, model inference when a verdict is cached. The warm path is a lease check; that is the whole trick.

Headroom above 75 ms cold is roughly 25 ms, which is thin for a WAN quorum, so the cold path needs jittered pre-warm, single-flight refresh per node (no stampede on lease expiry), and a measured fallback: if the quorum cannot answer in 60 ms, the request is pre-authorized from a short-lived local delegation rather than blocking past 100 ms.

## 6. Lease model

`Lease{lease_id, subject, domain, kek_id, dek_scope, not_after, max_ops, max_bytes, decision_id, epoch_credential}`

- Verified locally: epoch credential signature, expiry, revocation bitmap version. No chain call.
- Consumption is batched per lease and flushed once per epoch as aggregate counters; individual per-use records only for sensitivity class A objects.
- TTL bounds budget and blast radius; revocation no longer depends on it, because every verifier checks a revocation bulletin no older than **10 s**:

| Sensitivity | Lease TTL | Worst-case revocation lag | Quorum load |
|---|---|---|---|
| A (regulated, small volume) | 60 s | 10 s | High |
| B (default) | 10 min | 10 s | Moderate |
| C (bulk analytics) | 1 h | 10 s | Low |

**The 10 s bound is a liveness requirement on the bulletin, not on the chain.** Revocation cannot ride the 10–30 s anchor batch without blowing the bound, so it gets its own path: a threshold-signed `RevocationBulletin`, pushed to every verifier and mirrored by every org, with the chain as the durable record rather than the delivery mechanism. A verifier whose bulletin is older than 10 s refuses new leases. That single decision is what lets TTLs be long without widening revocation lag — and it moves the availability burden onto bulletin distribution.

Two asymmetry rules make the fast path safe: an org may unilaterally revoke its own credential for its own data (otherwise a compromised org can veto its own removal), while a cross-org cascade needs a quorum signature. And the 10 s guarantee is only real if the data path honours it — if the client or cache layer keeps unwrapped DEKs or plaintext beyond the bound, the key service is measuring the wrong thing.

## 7. Ledger

| Event | Payload |
|---|---|
| `SetCreated` | set_id, n, t, orgs, commitments, witness_hash, DKG transcript hash |
| `PolicyEpoch` | epoch, policy_hash, model_hash, decision-node roster |
| `EpochCredential` | node, epoch, delegation signature |
| `DecisionAnchored` | decision_id, subject, domain, evidence_root, model_hash, score_bucket, attribution_root |
| `LeaseRoot` | epoch, Merkle root over issued leases, aggregate counts |
| `RevocationBulletin` | seq, revoked credential/lease/set, threshold signatures |
| `Revoked` | lease, credential, member, or set; reason; effective epoch |
| `Destroyed` | key_id, two-person approvals, delay expiry |
| `Rotated` | old_set, new_set, linkage_proof |

Invariants, revised:

- **I1** — a lease must cite a decision signed under a credential valid at issue time, listing the issuing node.
- **I2** — lease budgets are cumulative across the set; exceeding `max_ops` or `max_bytes` invalidates the lease at the next verification.
- **I3** — a revoked credential invalidates every lease it issued within one bulletin bound (10 s); a verifier more than one bound stale refuses service.
- **I4** — `SetCreated` requires DKG attestations from at least `t` shares spanning at least `o` distinct orgs, with no org above the diversity cap.
- **I5** — `Destroyed` requires two independent approvals and an expired delay window; no cascade, no policy path, can substitute.
- **I6** — decisions may only cite state at height `h - d`; leases issued against a deeper fork are quarantined at reconciliation.

**Anchoring cadence** is 10–30 s, and revocation deliberately runs faster than it — the bulletin overtakes the batch. That is the reconciliation window in which an unauthorized-but-signed decision is still honored. Shorten it and you pay chain write cost; lengthen it and you widen the optimism window. Pick it explicitly as a security parameter.

**Privacy.** The chain sees per-epoch lease roots and aggregate counters, never subjects or objects. Cross-org correlation is bounded by the epoch.

## 8. Decision layer, where it actually runs

| Placement | Volume | What attention does | Budget |
|---|---|---|---|
| **Lease grant** | per subject × domain per TTL | Gate on evidence; pick the domain/KEK (pairing head); emit clause attribution | ≤ 6 ms, quantized CPU |
| **Anomaly triage** | sampled, plus every budget breach | Attend over the subject's recent ledger window; decide step-up, short-TTL downgrade, or revoke | seconds, off path |
| **Per-op** | millions/day | Nothing. Deterministic lease check | ≤ 2 ms |

Verdicts are cached keyed by (subject, domain, canonicalized risk features) with a TTL no longer than the lease. Caching is safe only because revocation is credential-level: a revocation invalidates the cache transitively.

**Rules still veto.** The model ranks evidence and produces the auditable reason; the grant requires hard rules, a valid epoch credential, an unspent budget, and a clean revocation view. Removing the top evidence must move the score (sufficiency test) or the decision abstains.

## 9. Multi-org trust and governance

- **Chain:** permissioned consortium (Besu QBFT or Fabric with per-tenant channels). Validators are member orgs. No gas, sub-second finality, known counterparties.
- **Decision nodes:** one per org; each holds an epoch credential delegated by the consortium. Single-signer latency, consortium-level revocation.
- **Model registry:** a policy epoch pins a model hash plus training manifest and eval hashes. Changing either requires a consortium vote and a cooling-off period — otherwise one org tunes the scorer in its own favor. This is a governance requirement, not a nice-to-have.
- **Residency:** data and DEKs never leave the owning org; only commitments and aggregate counters cross the channel.

## 10. Flows

**Warm access.** Request → lease verify (2 ms) → local DEK unwrap (1 ms) → read. No model, no chain, no quorum.

**Cold access.** No valid lease → assemble evidence → attention verdict (6 ms) → hard rules → epoch credential signature → quorum unseal of the KEK (30–40 ms) → lease minted → DEK unwrap. Decision record queued for the next epoch anchor.

**Revocation.** Org revokes a credential or lease → `Revoked` anchored → verifiers pick up the new bitmap within the staleness bound → all leases issued by that credential die. No fan-out messaging, no key material touched.

**Destruction.** Two-person approval → delay window (days) → `Destroyed` → KEK share or DEK wrap deleted. Note this is a *data-loss* event: it gets an incident number, not just an audit row.

**Dispute.** Auditor takes a decision record, pulls the batch inclusion proof, rebuilds evidence, reruns the pinned model, compares logits and attribution. Divergence opens an incident.

## 11. Threat model, additions for this profile

| Threat | Mitigation | Residual |
|---|---|---|
| Stolen epoch credential | Short epochs, roster rotation, anomaly triage on issuance volume | Unauthorized decisions for up to one reconciliation window |
| Compromised decision node | Org-local blast radius; credential revocable in one epoch | Data access within TTL |
| Cold-cache stampede | Single-flight refresh, jitter, pre-warm | Latency spike, not a breach |
| Destruction misfire | Two-person + delay + separate event | Insider with both shares; escalated to governance |
| Cross-org collusion | Org diversity cap; independent validators | t orgs colluding is out of scope — say so plainly |
| Stale revocation view | Explicit staleness bound, alarmed | Availability/safety dial, see open decision 3 |
| Model favoritism | Cooling-off, independent review, attribution audit | Slow-moving bias; mitigated by rules veto |
| Stolen DEK | Per-object scope, wrap rotation | One object, one version |

## 12. Limitations

- **Bounded optimism is the price of 100 ms.** The system can honor a decision that consensus would later reject, for up to one epoch.
- **A 10 s bound is aggressive for a WAN.** Bulletin distribution needs redundant mirrors on every org; a verifier that cannot reach two sources fails closed after 10 s, which turns a network blip into an availability incident.
- **Cold-path latency variance** comes from quorum geography; the budget assumes co-located brokers or regional quorums.
- **Per-object DEKs at scale** mean millions of wraps: broker metadata becomes its own system, with its own availability budget.
- **Destruction is irreversible** and lives next to a system that auto-revokes on anomaly. The separation is the only thing preventing a false positive from becoming permanent data loss.
- **The model is not the boundary.** It ranks, explains, and triages; rules, quorum, and revocation enforce.

## 13. Milestones

| Phase | Deliverable | Exit criterion |
|---|---|---|
| **P0** Spec + bench | Schemas, threat model, lease semantics, latency model, attention-vs-baseline experiment | A bench rig demonstrates the warm path under 25 ms p99 **and** attention beats logistic regression on attribution faithfulness, or the transformer is dropped before it costs anything |
| **P1** Single-org hot path | Envelope hierarchy, broker, lease mint/verify, local revocation bitmap, no chain yet | 100 ms p99 sustained at target QPS; lease expiry and budget exhaustion handled; replay deterministic |
| **P2** Consortium | DKG ceremony, permissioned chain, epoch credentials, async anchoring, reconciliation and conflict quarantine | Org-diversity invariant holds under adversarial roster changes; a revoked credential kills leases within one bound |
| **P3** Audit + governance | Auditor replayer, inclusion proofs, policy-epoch contracts, model registry with cooling-off, anomaly triage | An auditor verifies 1,000 decisions from chain data alone; a hostile model swap is blocked by governance |
| **P4** Hardening | HSM certification, destruction ceremony, PQC hybrid, external red team | Security review signoff; destruction drill executed without data loss |

## 14. Open decisions

1. **Consortium shape.** How many orgs, and what is `t`? The diversity cap needs a number: 3-of-5 with no org holding two shares, or 4-of-7?
2. **DEK granularity.** Per object version (millions of wraps, clean destruction) or per container plus versioned nonces (fewer keys, coarser destruction)? This drives broker scale and the meaning of 'destroy one record'.
3. ~~**Fail-closed window.**~~ **Decided: 10 s.** Consequences in §6: out-of-band revocation bulletins, long TTLs, and a hard liveness requirement on bulletin mirrors.
4. **Chain platform.** Any existing consortium infrastructure, or greenfield? Besu QBFT and Fabric differ in operational burden and channel privacy.
5. **HSM per org.** Cloud KMS, on-prem HSM, or enclaves? Threshold protocols behave differently under each, and P4 certification depends on the answer.
6. **Destruction authority.** Who holds the two approvals, and what retention obligation outranks deletion?
7. **Model ownership.** Which org trains, which reviews, and who can veto a policy epoch?

## 15. Measured (v0.3) — what the lab changed

Three experiments and one prototype, all runnable (`lab/`, `prototype/`). Measured on the development machine; raw JSON under `lab/results/`.

| Claim | Test | Result | Verdict |
|---|---|---|---|
| 100 ms survives threshold unseal | 20k reads, 5% cold, 3 topologies (`exp1`) | global 3-of-5 at 90 ms RTT: p99 576 ms, 4.96% over budget. Regional quorum: p99 60 ms, 0% over | holds **only** with regional quorums |
| 10 s revocation is enforceable | 1.08M reads, 10 revocations/h, 6 outages/h × 18 s (`exp3`) | one bulletin channel: 1.4 s lag but 5.6% of reads refused. Three mirrors: 1.2 s lag, 0 refusals, 131 unauthorized reads vs 2,550 for a 60 s TTL | holds **only** with redundancy |
| attention earns its place | 12k decisions, conjunctions in the label (`exp2`, `exp2b`) | transformer AUC 0.963, depth-7 tree 0.964 (depth chosen on validation), logistic 0.834. Transformer inference 0.53 ms p50, occlusion sufficiency 98.5% | **not as a classifier**; as an explainer |
| the pieces compose | 3-of-5 ceremony → lease → revoke (`prototype`) | unseal 0.92 ms, warm verify+unwrap 0.032 ms p50 / 0.091 ms p99, revocation and budget exhaustion distinguished, tampered lease rejected | mechanics hold |

### Adopted changes

1. **Regional KEK quorums.** Root stays cross-region (ceremony, rotation). Each region holds a 2-of-3 share set; a broker unseals only from its own region. §5's cold budget assumes this; §14 item 1 is now constrained by it — the consortium must span ≥3 regions with ≥3 orgs each, or accept a slower cold path.
2. **The 10 s bound applies to new leases, not to reads.** Reads holding a fresh lease keep serving through a single-mirror outage. A stale verifier refuses to *mint*, which is the only place the bound is security-relevant.
3. **Three independent bulletin mirrors are mandatory, not nice-to-have.** One channel converted a 1.4 s revocation lag into 5.6% unavailability; that trade is not acceptable for a data path.
4. **Attention is not the grant classifier.** Grants run on the deterministic policy plus a small tree (microseconds); the transformer scores the same evidence to produce the per-clause attribution that gets anchored and to triage anomalies. §13 P0's exit criterion is amended: the comparison is against a tree as well as logistic regression, and the transformer must win on faithfulness per millisecond, not raw AUC.

### Still unproven

- Network latencies are modelled, not crossed.
- Mirror outages are modelled as independent; correlated failure (one region, one control plane) is the case to design against.
- Cascade and destruction semantics are specified but not exercised in code.
- Threshold signatures, DKG, HSM custody, and PQC remain paper.

