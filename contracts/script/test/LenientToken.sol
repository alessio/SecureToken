// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {ForwardingToken} from "./ForwardingToken.sol";

/// Test-only (D1.3b, #71): a token whose `transfer` returns true instead of reverting, and which
/// otherwise behaves like TwoFactorToken. Checks must report it as a failed `locked-transfer`.
contract LenientToken is ForwardingToken {
    constructor(address implementation) ForwardingToken(implementation) {}

    function transfer(address, uint256) external pure returns (bool) {
        return true;
    }
}
