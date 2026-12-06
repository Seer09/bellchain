// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title PolicyRegistry
/// @notice Approved model hashes and the physics floors the ledger enforces.
///         Governance may tighten the floors, never loosen them below the Bell bound.
contract PolicyRegistry {
    address public gov;
    mapping(bytes32 => bool) public modelApproved;

    /// 2.0000 in fixed point 1e4. A session at or below this cannot yield an ACCEPT.
    uint16 public minChsh = 20000;
    /// 11.00% in basis points.
    uint16 public maxQber = 1100;

    event ModelUpdated(bytes32 indexed modelHash, bool approved);
    event FloorsUpdated(uint16 minChsh, uint16 maxQber);

    error NotGov();
    error BadFloor();

    modifier onlyGov() {
        if (msg.sender != gov) revert NotGov();
        _;
    }

    constructor(address gov_) {
        gov = gov_;
    }

    function setModel(bytes32 modelHash, bool approved) external onlyGov {
        modelApproved[modelHash] = approved;
        emit ModelUpdated(modelHash, approved);
    }

    function setFloors(uint16 chsh_, uint16 qber_) external onlyGov {
        if (chsh_ < 20000 || chsh_ > 25000) revert BadFloor();
        if (qber_ > 1500) revert BadFloor();
        minChsh = chsh_;
        maxQber = qber_;
        emit FloorsUpdated(chsh_, qber_);
    }
}