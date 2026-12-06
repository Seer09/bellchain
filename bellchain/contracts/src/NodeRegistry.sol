// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title NodeRegistry
/// @notice Who may attest a session. Status changes are governance-driven in the
///         testbed; before any deployment this becomes an organisation quorum.
contract NodeRegistry {
    uint8 public constant ACTIVE = 1;
    uint8 public constant QUARANTINED = 2;
    uint8 public constant REVOKED = 3;

    struct Node {
        bytes32 orgId;
        uint8 role;
        uint8 status;
        uint64 registeredAt;
    }

    address public gov;
    uint256 public nodeCount;
    mapping(address => Node) public nodes;

    event NodeRegistered(address indexed node, bytes32 orgId, uint8 role);
    event NodeStatusChanged(address indexed node, uint8 status);

    error NotGov();
    error AlreadyRegistered();
    error UnknownNode();
    error BadStatus();

    modifier onlyGov() {
        if (msg.sender != gov) revert NotGov();
        _;
    }

    constructor(address gov_) {
        gov = gov_;
    }

    function register(address node, bytes32 orgId, uint8 role) external onlyGov {
        if (nodes[node].status != 0) revert AlreadyRegistered();
        nodes[node] = Node(orgId, role, ACTIVE, uint64(block.timestamp));
        nodeCount++;
        emit NodeRegistered(node, orgId, role);
    }

    function setStatus(address node, uint8 status) external onlyGov {
        if (nodes[node].status == 0) revert UnknownNode();
        if (status < ACTIVE || status > REVOKED) revert BadStatus();
        nodes[node].status = status;
        emit NodeStatusChanged(node, status);
    }

    function isActive(address node) external view returns (bool) {
        return nodes[node].status == ACTIVE;
    }

    function orgOf(address node) external view returns (bytes32) {
        return nodes[node].orgId;
    }
}