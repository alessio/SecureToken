// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../../src/TwoFactorToken.sol";

/// Test-only subclass for Echidna, which cannot produce device signatures.
/// It sets enrollment state directly and moves tokens with an internal transfer. The production
/// paths (enroll, secureTransfer, device-signed setters) are covered by the Foundry suite.
contract TokenUnderTest is TwoFactorToken {
    constructor(string memory n, string memory s, uint256 supply, uint256 delay)
        TwoFactorToken(n, s, supply, delay)
    {}

    function testEnroll(address account, address auth, address guardian, address backup) external {
        authenticatorOf[account] = auth;
        guardianOf[account] = guardian;
        backupOf[account] = backup;
    }

    function testSend(address from, address to, uint256 amt) external {
        _transfer(from, to, amt);
    }
}
