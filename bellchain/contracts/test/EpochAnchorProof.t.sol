// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {NodeRegistry} from "../src/NodeRegistry.sol";
import {EpochAnchor} from "../src/EpochAnchor.sol";

contract EpochAnchorProofTest is Test {
    NodeRegistry reg;
    EpochAnchor anc;
    uint256 pkA = 0xA11CE;
    uint256 pkB = 0xB0B;

    function setUp() public {
        vm.chainId(31337);
        reg = new NodeRegistry(address(this));
        reg.register(vm.addr(pkA), keccak256("a"), 1);
        reg.register(vm.addr(pkB), keccak256("b"), 1);
        anc = new EpochAnchor(reg, 2);
    }

    function _sig(uint256 pk, bytes32 d) internal pure returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, d);
        return abi.encodePacked(r, s, v);
    }

    function _close(bytes32 eid, bytes32 root) internal {
        bytes32 d = anc.digest(eid, root, 3, 3, 10);
        bytes[] memory sigs = new bytes[](2);
        sigs[0] = _sig(pkA, d);
        sigs[1] = _sig(pkB, d);
        anc.closeEpoch(eid, root, 3, 3, 10, sigs);
    }

    function testProofVerifiesAndForgeryFails() public {
        bytes32 a = keccak256("session-0");
        bytes32 b = keccak256("session-1");
        bytes32 root = a < b ? keccak256(abi.encodePacked(a, b)) : keccak256(abi.encodePacked(b, a));
        bytes32 eid = keccak256("epoch");
        _close(eid, root);

        bytes32[] memory prf = new bytes32[](1);
        prf[0] = b;
        assertTrue(anc.verifySession(eid, a, prf));
        assertFalse(anc.verifySession(eid, keccak256("session-0-forged"), prf));
    }

    function testProofAgainstUnclosedEpochFails() public {
        bytes32 a = keccak256("x");
        bytes32[] memory prf = new bytes32[](0);
        assertFalse(anc.verifySession(keccak256("nothing"), a, prf));
    }
}