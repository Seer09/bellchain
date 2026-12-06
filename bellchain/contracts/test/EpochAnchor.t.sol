// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {NodeRegistry} from "../src/NodeRegistry.sol";
import {EpochAnchor} from "../src/EpochAnchor.sol";

contract EpochAnchorTest is Test {
    NodeRegistry reg;
    EpochAnchor anchor;
    uint256 pkA = 0xA11CE;
    uint256 pkB = 0xB0B;
    uint256 pkC = 0xCAFE;

    function setUp() public {
        vm.chainId(31337);
        reg = new NodeRegistry(address(this));
        reg.register(vm.addr(pkA), keccak256("a"), 1);
        reg.register(vm.addr(pkB), keccak256("b"), 1);
        reg.register(vm.addr(pkC), keccak256("c"), 1);
        anchor = new EpochAnchor(reg, 2);
    }

    function _sig(uint256 pk, bytes32 d) internal pure returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, d);
        return abi.encodePacked(r, s, v);
    }

    function testCloseEpochWithThreshold() public {
        bytes32 id = keccak256("epoch-1");
        bytes32 root = keccak256("root");
        bytes32 d = anchor.digest(id, root, 600, 3, 1000);
        bytes[] memory sigs = new bytes[](2);
        sigs[0] = _sig(pkA, d);
        sigs[1] = _sig(pkB, d);
        anchor.closeEpoch(id, root, 600, 3, 1000, sigs);
        assertTrue(anchor.closed(id));
        assertEq(anchor.rootOf(id), root);
        assertEq(anchor.countOf(id), 600);
        assertEq(anchor.worstOf(id), 3);
    }

    function testDuplicateOrgReverts() public {
        bytes32 id = keccak256("epoch-2");
        bytes32 d = anchor.digest(id, keccak256("r"), 10, 0, 1);
        bytes[] memory sigs = new bytes[](2);
        sigs[0] = _sig(pkA, d);
        sigs[1] = _sig(pkA, d);
        vm.expectRevert(EpochAnchor.DuplicateOrg.selector);
        anchor.closeEpoch(id, keccak256("r"), 10, 0, 1, sigs);
    }

    function testBelowThresholdReverts() public {
        bytes32 id = keccak256("epoch-3");
        bytes32 d = anchor.digest(id, keccak256("r"), 10, 0, 1);
        bytes[] memory sigs = new bytes[](1);
        sigs[0] = _sig(pkA, d);
        vm.expectRevert(EpochAnchor.BadThreshold.selector);
        anchor.closeEpoch(id, keccak256("r"), 10, 0, 1, sigs);
    }

    function testDoubleCloseReverts() public {
        bytes32 id = keccak256("epoch-4");
        bytes32 d = anchor.digest(id, keccak256("r"), 10, 2, 5);
        bytes[] memory sigs = new bytes[](2);
        sigs[0] = _sig(pkA, d);
        sigs[1] = _sig(pkC, d);
        anchor.closeEpoch(id, keccak256("r"), 10, 2, 5, sigs);
        vm.expectRevert(EpochAnchor.AlreadyClosed.selector);
        anchor.closeEpoch(id, keccak256("r"), 10, 2, 5, sigs);
    }

    function testRevokedOrgCannotSign() public {
        reg.setStatus(vm.addr(pkB), 3);
        bytes32 id = keccak256("epoch-5");
        bytes32 d = anchor.digest(id, keccak256("r"), 10, 0, 1);
        bytes[] memory sigs = new bytes[](2);
        sigs[0] = _sig(pkA, d);
        sigs[1] = _sig(pkB, d);
        vm.expectRevert(EpochAnchor.NotActive.selector);
        anchor.closeEpoch(id, keccak256("r"), 10, 0, 1, sigs);
    }
}