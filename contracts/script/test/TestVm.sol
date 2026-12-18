// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

/// The cheatcodes the script tests use, beyond ScriptVm. Test-only; no forge-std (D1.1, #65).
interface TestVm {
    function getNonce(address account) external view returns (uint64);
    function prank(address msgSender) external;
    function expectRevert(bytes calldata revertData) external;
    // D1.3a (#67): the Walkthrough tests.
    function deal(address account, uint256 newBalance) external;
    function chainId(uint256 newChainId) external;
    function warp(uint256 newTimestamp) external;
    function addr(uint256 privateKey) external pure returns (address);
    function deriveKey(string calldata mnemonic, uint32 index) external pure returns (uint256);
    function sign(uint256 privateKey, bytes32 digest) external pure returns (uint8 v, bytes32 r, bytes32 s);
}

address constant TEST_VM_ADDR = address(uint160(uint256(keccak256("hevm cheat code"))));
