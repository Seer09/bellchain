// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {NodeRegistry} from "../src/NodeRegistry.sol";
import {PolicyRegistry} from "../src/PolicyRegistry.sol";
import {SessionLedger} from "../src/SessionLedger.sol";

contract SessionLedgerTest is Test {
    NodeRegistry reg;
    PolicyRegistry pol;
    SessionLedger led;

    uint256 constant PK1 = 0xA11CE;
    uint256 constant PK2 = 0xB0B;
    uint256 constant PK3 = 0xCA201;
    uint256 constant PK4 = 0xD00D;
    bytes32 constant MODEL = keccak256("bellchain-attn-v1");

    function setUp() public {
        vm.chainId(31337);
        vm.warp(1_700_000_000);
        reg = new NodeRegistry(address(this));
        pol = new PolicyRegistry(address(this));
        led = new SessionLedger(reg, pol, 2);

        reg.register(vm.addr(PK1), "org-a", 1);
        reg.register(vm.addr(PK2), "org-b", 1);
        reg.register(vm.addr(PK3), "org-c", 1);
        reg.register(vm.addr(PK4), "org-d", 1);
        pol.setModel(MODEL, true);
    }

    function _rec() internal view returns (SessionLedger.SessionRecord memory r) {
        r.sessionId = keccak256("session-1");
        r.linkId = keccak256("link-7");
        r.keyCommitment = keccak256(abi.encodePacked(keccak256("key"), keccak256("nonce")));
        r.chshScaled = 27000;
        r.qberScaled = 500;
        r.detectionScaled = 3000;
        r.pairCount = 1200;
        r.action = 0;
        r.evidenceHash = keccak256("evidence");
        r.attributionHash = keccak256("attribution");
        r.modelVersion = MODEL;
        r.observedAt = uint64(block.timestamp);
    }

    function _sig(uint256 pk, bytes32 d) internal returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, d);
        return abi.encodePacked(r, s, v);
    }

    function _sigs(uint256 pkA, uint256 pkB, bytes32 d) internal returns (bytes[] memory out) {
        out = new bytes[](2);
        out[0] = _sig(pkA, d);
        out[1] = _sig(pkB, d);
    }

    function test_commit_ok() public {
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));

        led.commitSession(r, s);

        assertTrue(led.committed(r.sessionId));
        SessionLedger.SessionRecord memory got = led.record(r.sessionId);
        assertEq(got.chshScaled, 27000);
        assertEq(got.action, 0);
        assertEq(got.modelVersion, MODEL);
        assertEq(got.evidenceHash, r.evidenceHash);
    }

    function test_commit_below_bell_floor_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        r.chshScaled = 19999;
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));

        vm.expectRevert(SessionLedger.BellFloor.selector);
        led.commitSession(r, s);
    }

    function test_commit_above_qber_ceiling_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        r.qberScaled = 1101;
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));

        vm.expectRevert(SessionLedger.QberCeiling.selector);
        led.commitSession(r, s);
    }

    function test_abort_may_commit_below_floor() public {
        SessionLedger.SessionRecord memory r = _rec();
        r.action = 2;
        r.chshScaled = 14142;
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));

        led.commitSession(r, s);
        assertTrue(led.committed(r.sessionId));
    }

    function test_unapproved_model_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        r.modelVersion = keccak256("rogue-model");
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));

        vm.expectRevert(SessionLedger.ModelNotApproved.selector);
        led.commitSession(r, s);
    }

    function test_duplicate_session_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));
        led.commitSession(r, s);

        vm.expectRevert(SessionLedger.AlreadyCommitted.selector);
        led.commitSession(r, s);
    }

    function test_threshold_not_met_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = new bytes[](1);
        s[0] = _sig(PK1, led.digest(r));

        vm.expectRevert(SessionLedger.ThresholdNotMet.selector);
        led.commitSession(r, s);
    }

    function test_duplicate_signer_reverts() public {
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = new bytes[](2);
        s[0] = _sig(PK1, led.digest(r));
        s[1] = _sig(PK1, led.digest(r));

        vm.expectRevert(SessionLedger.DuplicateSigner.selector);
        led.commitSession(r, s);
    }

    function test_inactive_signer_reverts() public {
        reg.setStatus(vm.addr(PK3), 2);
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = _sigs(PK1, PK3, led.digest(r));

        vm.expectRevert(SessionLedger.SignerInactive.selector);
        led.commitSession(r, s);
    }

    function test_revoke_then_open_commitment() public {
        bytes32 key = keccak256("secret-key");
        bytes32 nonce = keccak256("nonce");
        SessionLedger.SessionRecord memory r = _rec();
        r.keyCommitment = keccak256(abi.encodePacked(key, nonce));
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));
        led.commitSession(r, s);

        bytes[] memory rs = _sigs(PK2, PK3, led.revokeDigest(r.sessionId, 1));
        led.revokeSession(r.sessionId, 1, rs);
        assertTrue(led.revoked(r.sessionId));

        led.openCommitment(r.sessionId, key, nonce);
        assertTrue(led.revoked(r.sessionId));

        vm.expectRevert(SessionLedger.BadOpening.selector);
        led.openCommitment(r.sessionId, keccak256("wrong"), nonce);
    }

    function test_open_before_retirement_reverts() public {
        bytes32 key = keccak256("secret-key");
        bytes32 nonce = keccak256("nonce");
        SessionLedger.SessionRecord memory r = _rec();
        r.keyCommitment = keccak256(abi.encodePacked(key, nonce));
        bytes[] memory s = _sigs(PK1, PK2, led.digest(r));
        led.commitSession(r, s);

        vm.warp(block.timestamp + 1 hours);
        vm.expectRevert(SessionLedger.NotRetired.selector);
        led.openCommitment(r.sessionId, key, nonce);

        vm.warp(block.timestamp + 1 days);
        led.openCommitment(r.sessionId, key, nonce);
    }

    function test_policy_cannot_lower_bell_floor() public {
        vm.expectRevert(PolicyRegistry.BadFloor.selector);
        pol.setFloors(19999, 1100);

        vm.expectRevert(PolicyRegistry.BadFloor.selector);
        pol.setFloors(20000, 1501);

        pol.setFloors(21000, 800);
        assertEq(pol.minChsh(), 21000);
    }

    /// Prints the values an off-chain signer must reproduce; checked against
    /// ethers in the parity step (see README).
    function test_digest_reference() public {
        SessionLedger.SessionRecord memory r = _rec();
        emit log_named_address("ledger", address(led));
        emit log_named_bytes32("digest", led.digest(r));
    }

    function test_two_nodes_of_one_org_cannot_meet_threshold() public {
        reg.register(vm.addr(0xE1E), "org-a", 1);
        SessionLedger.SessionRecord memory r = _rec();
        bytes[] memory s = _sigs(PK1, 0xE1E, led.digest(r));

        vm.expectRevert(SessionLedger.DuplicateOrg.selector);
        led.commitSession(r, s);
    }

    function test_revoke_unknown_session_reverts() public {
        bytes[] memory s = _sigs(PK1, PK2, led.revokeDigest(keccak256("nope"), 1));
        vm.expectRevert(SessionLedger.UnknownSession.selector);
        led.revokeSession(keccak256("nope"), 1, s);
    }
}