// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {ForwardingToken} from "./ForwardingToken.sol";
import {TwoFactorToken} from "../../src/TwoFactorToken.sol";

/// Test-only (D1.3b, #71, review): a token whose `transfer` reverts with `Locked.selector` followed by
/// one extra word, and which otherwise behaves like TwoFactorToken. Revert data must match exactly, so
/// Checks must report `locked-transfer` as failed.
contract PaddedLockedToken is ForwardingToken {
    constructor(address implementation) ForwardingToken(implementation) {}

    function padded() public pure returns (bytes memory) {
        return abi.encodeWithSelector(TwoFactorToken.Locked.selector, uint256(1));
    }

    function transfer(address, uint256) external pure returns (bool) {
        bytes memory d = padded();
        assembly {
            revert(add(d, 32), mload(d))
        }
    }
}
