// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

/// The Foundry cheatcodes the deployment scripts use, and nothing else. The repository has no
/// forge-std on purpose, and contracts/test/Vm.sol is an imported file, so scripts declare their own.
interface ScriptVm {
    function envString(string calldata name) external view returns (string memory value);
    function envUint(string calldata name) external view returns (uint256 value);
    // D1.3a (#67): the walkthrough's optional variables, its address variable, key derivation and signing.
    function envAddress(string calldata name) external view returns (address value);
    function envOr(string calldata name, uint256 defaultValue) external view returns (uint256 value);
    function envOr(string calldata name, string calldata defaultValue) external view returns (string memory value);
    function deriveKey(string calldata mnemonic, uint32 index) external pure returns (uint256 privateKey);
    function addr(uint256 privateKey) external pure returns (address);
    function sign(uint256 privateKey, bytes32 digest) external pure returns (uint8 v, bytes32 r, bytes32 s);
    // D1.3b (#71): the checks run as pranked senders and send nothing.
    function prank(address msgSender) external;
    function startBroadcast(address signer) external;
    function startBroadcast(uint256 privateKey) external;
    function stopBroadcast() external;
}

// The cheatcode address: the last 20 bytes of keccak256("hevm cheat code").
ScriptVm constant VM = ScriptVm(address(uint160(uint256(keccak256("hevm cheat code")))));

/// console.log(string) without forge-std: a staticcall to the console address.
library ScriptLog {
    address internal constant CONSOLE = 0x000000000000000000636F6e736F6c652e6c6f67;

    function log(string memory message) internal view {
        (bool ok,) = CONSOLE.staticcall(abi.encodeWithSignature("log(string)", message));
        ok; // the console is a debugging aid: a failure to print is not a failure to deploy
    }
}
