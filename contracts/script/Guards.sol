// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

/// Guards shared by the deployment scripts (D1.1, #65): the chain is a testnet or a local chain
/// and is the one the operator meant, and the signer is a real one. The contract cannot know any
/// of this, so the scripts check it before anything is sent.
library Guards {
    uint256 internal constant ANVIL_CHAIN_ID = 31337;
    uint256 internal constant SEPOLIA_CHAIN_ID = 11155111;
    /// msg.sender in run() when no --sender or --account is given: nobody holds its key.
    address internal constant FOUNDRY_DEFAULT_SENDER = 0x1804c8AB1F12E6bbf3894d4083f33e07309d1f38;

    error ChainNotAllowed(uint256 chainId);
    error ChainMismatch(uint256 expected, uint256 actual);
    error DefaultSender();

    /// `expected` is what the operator asked for, `actual` is block.chainid.
    function checkChain(uint256 expected, uint256 actual) internal pure {
        if (actual != ANVIL_CHAIN_ID && actual != SEPOLIA_CHAIN_ID) revert ChainNotAllowed(actual);
        if (expected != actual) revert ChainMismatch(expected, actual);
    }

    function checkSender(address sender) internal pure {
        if (sender == FOUNDRY_DEFAULT_SENDER) revert DefaultSender();
    }
}
