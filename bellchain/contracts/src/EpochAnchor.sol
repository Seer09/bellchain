// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {NodeRegistry} from "./NodeRegistry.sol";

/// @title EpochAnchor
/// @notice One anchor per epoch instead of one transaction per session. The root
///         commits to every session record in the epoch; the worst action is bound
///         into the same root, so an epoch cannot quietly hide a quarantine.
contract EpochAnchor {
    bytes32 public constant EPOCH_TYPEHASH =
        keccak256("Epoch(bytes32 epochId,bytes32 root,uint32 count,uint8 worstAction,uint64 closedAt)");
    bytes32 public constant DOMAIN_TYPEHASH =
        keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)");

    NodeRegistry public immutable registry;
    uint16 public immutable threshold;

    mapping(bytes32 => bool) public closed;
    mapping(bytes32 => bytes32) public rootOf;
    mapping(bytes32 => uint32) public countOf;
    mapping(bytes32 => uint8) public worstOf;

    error AlreadyClosed();
    error DuplicateOrg();
    error NotActive();
    error BadThreshold();
    error EmptyEpoch();
    error BadRecovery();

    event EpochClosed(bytes32 indexed epochId, bytes32 root, uint32 count, uint8 worstAction, uint8 sigs);

    constructor(NodeRegistry r, uint16 t) {
        if (t == 0) revert BadThreshold();
        registry = r;
        threshold = t;
    }

    function digest(bytes32 epochId, bytes32 root, uint32 count, uint8 worstAction, uint64 closedAt)
        public view returns (bytes32)
    {
        bytes32 ph = keccak256(abi.encode(EPOCH_TYPEHASH, epochId, root, count, worstAction, closedAt));
        bytes32 dh = keccak256(abi.encode(DOMAIN_TYPEHASH, keccak256("BellChainEpoch"), keccak256("1"),
            block.chainid, address(this)));
        return keccak256(abi.encodePacked("\x19\x01", dh, ph));
    }

    function closeEpoch(bytes32 epochId, bytes32 root, uint32 count, uint8 worstAction, uint64 closedAt,
        bytes[] calldata sigs) external
    {
        if (closed[epochId]) revert AlreadyClosed();
        if (count == 0) revert EmptyEpoch();
        if (sigs.length < threshold) revert BadThreshold();
        bytes32 d = digest(epochId, root, count, worstAction, closedAt);
        address[] memory seen = new address[](sigs.length);
        uint256 n;
        for (uint256 i; i < sigs.length; i++) {
            address s = _recover(d, sigs[i]);
            if (s == address(0)) revert BadRecovery();
            if (!registry.isActive(s)) revert NotActive();
            for (uint256 j; j < n; j++) {
                if (seen[j] == s) revert DuplicateOrg();
            }
            seen[n++] = s;
        }
        closed[epochId] = true;
        rootOf[epochId] = root;
        countOf[epochId] = count;
        worstOf[epochId] = worstAction;
        emit EpochClosed(epochId, root, count, worstAction, uint8(n));
    }

    /// @notice Inclusion proof: walk the sorted-pair path from leaf to the epoch root.
    function verifySession(bytes32 epochId, bytes32 leaf, bytes32[] calldata proof) external view returns (bool) {
        bytes32 h = leaf;
        for (uint256 i; i < proof.length; i++) {
            bytes32 p = proof[i];
            h = h <= p ? keccak256(abi.encodePacked(h, p)) : keccak256(abi.encodePacked(p, h));
        }
        return closed[epochId] && h == rootOf[epochId];
    }

    function _recover(bytes32 d, bytes calldata sig) internal pure returns (address) {
        if (sig.length != 65) return address(0);
        bytes32 r = bytes32(sig[0:32]);
        bytes32 s = bytes32(sig[32:64]);
        uint8 v = uint8(sig[64]);
        if (v < 27) v += 27;
        return ecrecover(d, v, r, s);
    }
}