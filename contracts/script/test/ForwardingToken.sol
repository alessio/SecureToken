// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// Test-only (D1.3b, #71). A token whose every call is delegated to a real TwoFactorToken's code, so
/// that it behaves like the token (msg.sender, storage and the EIP-712 domain are this contract's own)
/// except for the functions a subclass defines itself. TwoFactorToken's functions are not `virtual`, so
/// a test token cannot inherit from it. It has no constructor and no supply: the test enrolls accounts
/// through it, as a wallet would.
abstract contract ForwardingToken {
    address internal immutable IMPLEMENTATION;

    constructor(address implementation) {
        IMPLEMENTATION = implementation;
    }

    fallback() external payable {
        address impl = IMPLEMENTATION;
        assembly {
            calldatacopy(0, 0, calldatasize())
            let ok := delegatecall(gas(), impl, 0, calldatasize(), 0, 0)
            returndatacopy(0, 0, returndatasize())
            switch ok
            case 0 { revert(0, returndatasize()) }
            default { return(0, returndatasize()) }
        }
    }
}
