// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {MigratingTwoFactorToken} from "./MigratingTwoFactorToken.sol";

/// Migrates a legacy ERC20 into a 2FA token, 1 for 1.
///
/// How it works:
///   1. The holder approves this contract for `amount` of the legacy token.
///   2. `migrate(amount)` sends `amount` legacy tokens to the sink (0x...dEaD by default).
///      The sink is a burn address: nobody holds its key, so the tokens are out of circulation.
///   3. The contract checks that the sink received exactly `amount` (fee-on-transfer tokens are refused),
///      then mints `amount` of the new 2FA token to the holder.
///
/// Properties:
///   - Supply of the new token always equals the total migrated. It can never exceed what was burned.
///   - The new tokens start Locked. The holder must enroll a device before spending (see TwoFactorToken).
///   - No owner, no pause, no admin. The migration closes at `migrationEnd`.
///   - The migrator holds no legacy tokens after each call.
contract LegacyMigrator is ReentrancyGuard {
    using SafeERC20 for IERC20;

    /// The burn sink. No one holds the key for this address.
    address public constant DEAD = 0x000000000000000000000000000000000000dEaD;

    IERC20 public immutable legacy;
    MigratingTwoFactorToken public immutable token;
    /// Unix time after which migrate() reverts.
    uint256 public immutable migrationEnd;
    uint256 public totalMigrated;

    error MigrationClosed();
    error MigrationEndInPast();
    error ZeroAmount();
    error FeeOnTransferNotSupported(uint256 sent, uint256 received);
    error DecimalsMustBe18(uint8 found);
    error DecimalsUnknown();

    event Migrated(address indexed holder, uint256 amount, uint256 totalMigrated);

    constructor(IERC20 legacy_, uint256 migrationEnd_, string memory tokenName, string memory tokenSymbol, uint256 recoveryDelay) {
        if (migrationEnd_ <= block.timestamp) revert MigrationEndInPast();
        // The 1:1 peg assumes the same decimals. Refuse a legacy token whose decimals differ or are unknown.
        try IERC20Metadata(address(legacy_)).decimals() returns (uint8 d) {
            if (d != 18) revert DecimalsMustBe18(d);
        } catch {
            revert DecimalsUnknown();
        }
        legacy = legacy_;
        migrationEnd = migrationEnd_;
        token = new MigratingTwoFactorToken(tokenName, tokenSymbol, recoveryDelay, address(this));
    }

    /// Burns `amount` of the caller's legacy tokens and issues the same amount of the 2FA token.
    function migrate(uint256 amount) external nonReentrant {
        if (block.timestamp >= migrationEnd) revert MigrationClosed();
        if (amount == 0) revert ZeroAmount();

        uint256 sinkBefore = legacy.balanceOf(DEAD);
        legacy.safeTransferFrom(msg.sender, DEAD, amount);
        // Nothing else can change the sink's balance inside this call (nonReentrant), so the difference is exact.
        uint256 received = legacy.balanceOf(DEAD) - sinkBefore;
        if (received != amount) revert FeeOnTransferNotSupported(amount, received);

        totalMigrated += amount;
        token.mintFromMigration(msg.sender, amount);
        emit Migrated(msg.sender, amount, totalMigrated);
    }
}
