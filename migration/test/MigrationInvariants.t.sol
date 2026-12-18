// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {LegacyMigrator} from "../src/LegacyMigrator.sol";
import {MigratingTwoFactorToken} from "../src/MigratingTwoFactorToken.sol";
import {LegacyToken} from "./Mocks.sol";
import {Vm, VM_ADDR} from "./Vm.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";

/// Random holders migrate random amounts. Invariants: the new supply equals what was burned, the sink
/// holds at least what was migrated, and the migrator never keeps legacy tokens.
contract MigrationHandler {
    Vm internal constant vm = Vm(VM_ADDR);
    address internal constant DEAD = 0x000000000000000000000000000000000000dEaD;

    LegacyToken public immutable legacy;
    LegacyMigrator public immutable migrator;
    address[4] internal holders;

    constructor(LegacyToken legacy_, LegacyMigrator migrator_) {
        legacy = legacy_;
        migrator = migrator_;
        for (uint256 i = 0; i < 4; i++) {
            holders[i] = vm.addr(0x100 + i);
            legacy_.mint(holders[i], 1_000_000e18);
        }
    }

    function migrate(uint8 who, uint96 amount) external {
        address h = holders[who % 4];
        uint256 amt = uint256(amount) % 10_000e18;
        if (amt == 0) return;
        vm.prank(h);
        legacy.approve(address(migrator), amt);
        vm.prank(h);
        try migrator.migrate(amt) {} catch {}
    }
}

contract MigrationInvariantsTest {
    Vm internal constant vm = Vm(VM_ADDR);
    address internal constant DEAD = 0x000000000000000000000000000000000000dEaD;

    LegacyToken internal legacy;
    LegacyMigrator internal migrator;
    MigratingTwoFactorToken internal token;
    MigrationHandler internal handler;

    function setUp() public {
        legacy = new LegacyToken();
        migrator = new LegacyMigrator(IERC20(address(legacy)), block.timestamp + 365 days, "2FA Token", "T2F", 2 days);
        token = migrator.token();
        handler = new MigrationHandler(legacy, migrator);
    }

    function targetContracts() public view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(handler);
    }

    function invariant_newSupplyEqualsMigrated() public view {
        require(token.totalSupply() == migrator.totalMigrated(), "new supply differs from total migrated");
    }

    function invariant_newSupplyNeverExceedsBurned() public view {
        require(token.totalSupply() <= legacy.balanceOf(DEAD), "new supply exceeds legacy tokens burned");
    }

    function invariant_migratorKeepsNoLegacy() public view {
        require(legacy.balanceOf(address(migrator)) == 0, "migrator holds legacy tokens");
    }

    function invariant_noTokenLostOrCreated() public view {
        // Holders' legacy balances plus the sink equal the original supply: nothing created or destroyed.
        uint256 total = legacy.totalSupply();
        uint256 sum = legacy.balanceOf(DEAD);
        for (uint256 i = 0; i < 4; i++) {
            sum += legacy.balanceOf(vm.addr(0x100 + i));
        }
        require(sum == total, "legacy tokens created or lost");
    }
}
