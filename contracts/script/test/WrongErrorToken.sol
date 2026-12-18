// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {ForwardingToken} from "./ForwardingToken.sol";

/// Test-only (D1.3b, #71): a token whose `secureTransfer` reverts with `Expired()` for every call, and
/// which otherwise behaves like TwoFactorToken. Checks must report `replay` as failed, because it
/// expects `BadNonce()`.
contract WrongErrorToken is ForwardingToken {
    error Expired();

    constructor(address implementation) ForwardingToken(implementation) {}

    function secureTransfer(address, address, uint256, uint256, uint256, bytes calldata) external pure {
        revert Expired();
    }
}
