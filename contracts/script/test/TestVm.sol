// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// The cheatcodes the script tests use, beyond ScriptVm. Test-only; no forge-std (D1.1, #65).
interface TestVm {
    function getNonce(address account) external view returns (uint64);
    function prank(address msgSender) external;
    function expectRevert(bytes calldata revertData) external;
}

address constant TEST_VM_ADDR = address(uint160(uint256(keccak256("hevm cheat code"))));
