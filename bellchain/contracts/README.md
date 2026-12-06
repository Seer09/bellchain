# bellchain/contracts

Foundry project: the durable half of BellChain. Contracts hold no secret material —
a session key appears only as `keccak256(key, nonce)` and can only be opened after
the session is revoked or retired.

```
forge test            # 14 tests
forge test --gas-report
forge build --sizes
forge script script/Deploy.s.sol --broadcast --rpc-url $RPC   # needs DEPLOYER_KEY
```

## Files

| file | role |
|---|---|
| `src/NodeRegistry.sol` | which nodes may attest, and which org each belongs to |
| `src/PolicyRegistry.sol` | approved model hashes, CHSH floor, QBER ceiling |
| `src/SessionLedger.sol` | EIP-712 t-of-n commit, revoke, deferred commitment opening |

## Invariants (each has a test)

1. No `ACCEPT` or `HARDEN` below the Bell floor (`S >= 2.0000`) or above the QBER ceiling.
2. `PolicyRegistry.setFloors` cannot go below 20000 or above 1500 — governance can tighten, never loosen past physics.
3. A commit needs `t` signatures from **distinct organisations**, not just distinct keys. Two nodes of one operator do not meet the threshold.
4. `sessionId` is single-use; replay reverts.
5. Only approved model hashes can commit.
6. Commitment opens only after revocation or `retireDelay`, and a wrong key reverts.

## Measured gas (solc 0.8.24, optimizer 200)

| call | gas |
|---|---|
| `commitSession` | 240k cold (7 storage slots) |
| `revokeSession` | 69k |
| `openCommitment` | 32k |
| deployment | 1.28M |

Every session commit is cold: the cost does not amortise. That is fine at QKD rates
(one session per minute per link) and is the reason production batches session roots
per epoch instead.

## Cross-implementation parity

The digest is the one interface that must be identical everywhere. `forge test --mt test_digest_reference -vv`
prints the ledger address and digest for a fixed record; `parity/check.mjs` recomputes it with ethers:

```
npm i ethers
node parity/check.mjs 0xF62849F9A0B5Bf2913b396098F7c7019b51A820a 0xb9011300b2242a945895eff3132277545a0469db9036741d229f468cec8e3ae1
# -> parity ok
```

That pair was checked against solc 0.8.24 output and matched exactly, so viem/web3/ethers signers
produce signatures this ledger accepts.

## Trust notes

- `gov` is a single EOA in the testbed. On any real deployment it is the consortium
  multisig, and `setStatus` should itself require an org quorum.
- Signatures are ECDSA over EIP-712; the digest bind the chain id and this contract
  address, so a signature cannot be replayed on a fork or a sibling deployment.
- `attributionHash` commits to claims (feature id, delta), not raw attention weights:
  weights are not bit-reproducible across hardware and must not be signed as if they were.