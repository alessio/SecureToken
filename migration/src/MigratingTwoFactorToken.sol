// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "./TwoFactorToken.sol";

/// The 2FA token that a migration issues. It starts with zero supply. The only way to mint is
/// `mintFromMigration`, and only the migrator fixed at deployment can call it. Supply therefore
/// equals what was burned (sent to the sink) in the legacy token.
contract MigratingTwoFactorToken is TwoFactorToken {
    address public immutable migrator;

    error NotMigrator();

    constructor(string memory name_, string memory symbol_, uint256 recoveryDelay_, address migrator_)
        TwoFactorToken(name_, symbol_, 0, recoveryDelay_)
    {
        migrator = migrator_;
    }

    function mintFromMigration(address to, uint256 amount) external {
        if (msg.sender != migrator) revert NotMigrator();
        _mint(to, amount);
    }
}
