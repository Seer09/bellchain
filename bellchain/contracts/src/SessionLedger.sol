// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {NodeRegistry} from "./NodeRegistry.sol";
import {PolicyRegistry} from "./PolicyRegistry.sol";

/// @title SessionLedger
/// @notice Immutable record of a QKD session and the policy decision taken on it.
///         No secret material is ever stored: the key appears only as a commitment,
///         and the commitment may only be opened after the session is retired.
contract SessionLedger {
    uint8 public constant ACCEPT = 0;
    uint8 public constant HARDEN = 1;
    uint8 public constant ABORT_RETRY = 2;
    uint8 public constant QUARANTINE = 3;

    /// Fields are ordered for storage packing: the six hashes take six slots and
    /// the five scalars share one (19 bytes), so a cold commit writes 7 slots.
    struct SessionRecord {
        bytes32 sessionId;
        bytes32 linkId;
        bytes32 keyCommitment;
        bytes32 evidenceHash;
        bytes32 attributionHash;
        bytes32 modelVersion;
        uint16 chshScaled;
        uint16 qberScaled;
        uint16 detectionScaled;
        uint8 action;
        uint32 pairCount;
        uint64 observedAt;
    }

    NodeRegistry public immutable registry;
    PolicyRegistry public immutable policy;
    uint8 public immutable threshold;
    uint64 public retireDelay = 1 days;

    bytes32 public immutable DOMAIN_SEPARATOR;
    bytes32 public constant SESSION_TYPEHASH = keccak256(
        "Session(bytes32 sessionId,bytes32 linkId,bytes32 keyCommitment,bytes32 evidenceHash,bytes32 attributionHash,bytes32 modelVersion,uint16 chshScaled,uint16 qberScaled,uint16 detectionScaled,uint8 action,uint32 pairCount,uint64 observedAt)"
    );
    bytes32 public constant REVOKE_TYPEHASH = keccak256("Revoke(bytes32 sessionId,uint8 reason)");

    mapping(bytes32 => SessionRecord) private _records;
    mapping(bytes32 => bool) public committed;
    mapping(bytes32 => bool) public revoked;

    event SessionCommitted(
        bytes32 indexed sessionId,
        bytes32 indexed linkId,
        uint8 action,
        uint16 chshScaled,
        uint16 qberScaled,
        bytes32 modelVersion,
        bytes32 evidenceHash
    );
    event SessionRevoked(bytes32 indexed sessionId, uint8 reason);
    event CommitmentOpened(bytes32 indexed sessionId);

    error AlreadyCommitted();
    error UnknownSession();
    error AlreadyRevoked();
    error ModelNotApproved();
    error BadAction();
    error BellFloor();
    error QberCeiling();
    error ThresholdNotMet();
    error DuplicateSigner();
    error DuplicateOrg();
    error SignerInactive();
    error BadSignature();
    error NotRetired();
    error BadOpening();

    constructor(NodeRegistry registry_, PolicyRegistry policy_, uint8 threshold_) {
        require(threshold_ > 0, "threshold");
        registry = registry_;
        policy = policy_;
        threshold = threshold_;
        DOMAIN_SEPARATOR = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256("BellChain"),
                keccak256("1"),
                block.chainid,
                address(this)
            )
        );
    }

    function commitSession(SessionRecord calldata r, bytes[] calldata sigs) external {
        if (committed[r.sessionId]) revert AlreadyCommitted();
        if (!policy.modelApproved(r.modelVersion)) revert ModelNotApproved();
        if (r.action > QUARANTINE) revert BadAction();
        if (r.action <= HARDEN) {
            if (r.chshScaled < policy.minChsh()) revert BellFloor();
            if (r.qberScaled > policy.maxQber()) revert QberCeiling();
        }
        _verify(digest(r), sigs);
        committed[r.sessionId] = true;
        _records[r.sessionId] = r;
        emit SessionCommitted(
            r.sessionId, r.linkId, r.action, r.chshScaled, r.qberScaled, r.modelVersion, r.evidenceHash
        );
    }

    function revokeSession(bytes32 sessionId, uint8 reason, bytes[] calldata sigs) external {
        if (!committed[sessionId]) revert UnknownSession();
        if (revoked[sessionId]) revert AlreadyRevoked();
        _verify(revokeDigest(sessionId, reason), sigs);
        revoked[sessionId] = true;
        emit SessionRevoked(sessionId, reason);
    }

    /// @notice Reveal a key after retirement. The key itself is never emitted; an
    ///         auditor checks it against the on-chain commitment off-chain.
    function openCommitment(bytes32 sessionId, bytes32 key, bytes32 nonce) external {
        SessionRecord storage r = _records[sessionId];
        if (!committed[sessionId]) revert UnknownSession();
        if (!(revoked[sessionId] || block.timestamp >= r.observedAt + retireDelay)) revert NotRetired();
        if (keccak256(abi.encodePacked(key, nonce)) != r.keyCommitment) revert BadOpening();
        emit CommitmentOpened(sessionId);
    }

    function record(bytes32 sessionId) external view returns (SessionRecord memory) {
        return _records[sessionId];
    }

    function digest(SessionRecord calldata r) public view returns (bytes32) {
        bytes32 structHash = keccak256(
            abi.encode(
                SESSION_TYPEHASH,
                r.sessionId,
                r.linkId,
                r.keyCommitment,
                r.evidenceHash,
                r.attributionHash,
                r.modelVersion,
                r.chshScaled,
                r.qberScaled,
                r.detectionScaled,
                r.action,
                r.pairCount,
                r.observedAt
            )
        );
        return keccak256(abi.encodePacked("\x19\x01", DOMAIN_SEPARATOR, structHash));
    }

    function revokeDigest(bytes32 sessionId, uint8 reason) public view returns (bytes32) {
        bytes32 structHash = keccak256(abi.encode(REVOKE_TYPEHASH, sessionId, reason));
        return keccak256(abi.encodePacked("\x19\x01", DOMAIN_SEPARATOR, structHash));
    }

    function _verify(bytes32 d, bytes[] calldata sigs) internal view {
        uint256 n = sigs.length;
        if (n < threshold) revert ThresholdNotMet();
        address[] memory seen = new address[](n);
        bytes32[] memory orgs = new bytes32[](n);
        uint256 c;
        for (uint256 i; i < n; ++i) {
            address signer = _recover(d, sigs[i]);
            if (!registry.isActive(signer)) revert SignerInactive();
            bytes32 org = registry.orgOf(signer);
            for (uint256 j; j < c; ++j) {
                if (seen[j] == signer) revert DuplicateSigner();
                // t-of-n counts organisations, not nodes: one operator cannot
                // satisfy the threshold with two of its own machines.
                if (orgs[j] == org) revert DuplicateOrg();
            }
            seen[c] = signer;
            orgs[c] = org;
            c++;
        }
        if (c < threshold) revert ThresholdNotMet();
    }

    function _recover(bytes32 d, bytes calldata sig) internal pure returns (address) {
        if (sig.length != 65) revert BadSignature();
        bytes32 r;
        bytes32 s;
        uint8 v;
        assembly {
            r := calldataload(sig.offset)
            s := calldataload(add(sig.offset, 32))
            v := byte(0, calldataload(add(sig.offset, 64)))
        }
        if (v < 27) v += 27;
        if (v != 27 && v != 28) revert BadSignature();
        if (uint256(s) > 0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0) {
            revert BadSignature();
        }
        address signer = ecrecover(d, v, r, s);
        if (signer == address(0)) revert BadSignature();
        return signer;
    }
}