// Cross-implementation parity check for the SessionLedger EIP-712 digest.
//   npm i ethers
//   node parity/check.mjs <ledgerAddress> <expectedDigest>
// The record below is the fixed reference record from test_digest_reference().
import { TypedDataEncoder, keccak256, toUtf8Bytes, solidityPackedKeccak256 } from "ethers";

const h = (s) => keccak256(toUtf8Bytes(s));
const rec = {
  sessionId: h("session-1"),
  linkId: h("link-7"),
  keyCommitment: solidityPackedKeccak256(["bytes32", "bytes32"], [h("key"), h("nonce")]),
  evidenceHash: h("evidence"),
  attributionHash: h("attribution"),
  modelVersion: h("bellchain-attn-v1"),
  chshScaled: 27000,
  qberScaled: 500,
  detectionScaled: 3000,
  action: 0,
  pairCount: 1200,
  observedAt: 1700000000,
};

const types = {
  Session: [
    { name: "sessionId", type: "bytes32" },
    { name: "linkId", type: "bytes32" },
    { name: "keyCommitment", type: "bytes32" },
    { name: "evidenceHash", type: "bytes32" },
    { name: "attributionHash", type: "bytes32" },
    { name: "modelVersion", type: "bytes32" },
    { name: "chshScaled", type: "uint16" },
    { name: "qberScaled", type: "uint16" },
    { name: "detectionScaled", type: "uint16" },
    { name: "action", type: "uint8" },
    { name: "pairCount", type: "uint32" },
    { name: "observedAt", type: "uint64" },
  ],
};

const domain = { name: "BellChain", version: "1", chainId: 31337, verifyingContract: process.argv[2] };
const digest = TypedDataEncoder.hash(domain, types, rec);
const expected = process.argv[3];
console.log(digest);
if (expected && digest.toLowerCase() !== expected.toLowerCase()) {
  console.error("MISMATCH: contract and off-chain signer disagree");
  process.exit(1);
}
if (expected) console.log("parity ok");