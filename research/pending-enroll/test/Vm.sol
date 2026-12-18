// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

// Minimal cheatcode interface, so the suite does not depend on forge-std.
interface Vm {
    function addr(uint256 privateKey) external pure returns (address);
    function sign(uint256 privateKey, bytes32 digest) external pure returns (uint8 v, bytes32 r, bytes32 s);
    function warp(uint256 newTimestamp) external;
    function etch(address target, bytes calldata newRuntimeBytecode) external;
    function chainId(uint256 newChainId) external;
    function prank(address msgSender) external;
}

address constant VM_ADDR = address(uint160(uint256(keccak256("hevm cheat code"))));
