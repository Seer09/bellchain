// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {NodeRegistry} from "../src/NodeRegistry.sol";
import {PolicyRegistry} from "../src/PolicyRegistry.sol";
import {SessionLedger} from "../src/SessionLedger.sol";

/// @notice Local/anvil deployment. DEployer key comes from the environment; on a
///         real chain `gov` must be the consortium multisig, not the deployer.
contract Deploy is Script {
    function run() external {
        uint256 pk = vm.envUint("DEPLOYER_KEY");
        uint8 threshold = uint8(vm.envOr("THRESHOLD", uint256(2)));

        vm.startBroadcast(pk);
        NodeRegistry reg = new NodeRegistry(msg.sender);
        PolicyRegistry pol = new PolicyRegistry(msg.sender);
        SessionLedger led = new SessionLedger(reg, pol, threshold);
        vm.stopBroadcast();

        console.log("NodeRegistry    ", address(reg));
        console.log("PolicyRegistry  ", address(pol));
        console.log("SessionLedger   ", address(led));
        console.log("threshold       ", threshold);
    }
}