// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {LegacyMigrator} from "../src/LegacyMigrator.sol";
import {MigratingTwoFactorToken} from "../src/MigratingTwoFactorToken.sol";
import {LegacyToken, FeeToken, NoBoolToken, ReentrantToken, SixDecimalToken} from "./Mocks.sol";
import {Vm, VM_ADDR} from "./Vm.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";

contract LegacyMigratorTest {
    Vm internal constant vm = Vm(VM_ADDR);
    address internal constant DEAD = 0x000000000000000000000000000000000000dEaD;
    uint256 internal constant DELAY = 2 days;

    LegacyToken internal legacy;
    LegacyMigrator internal migrator;
    MigratingTwoFactorToken internal token;
    address internal alice;
    address internal bob;

    function setUp() public {
        legacy = new LegacyToken();
        migrator = new LegacyMigrator(IERC20(address(legacy)), block.timestamp + 365 days, "2FA Token", "T2F", DELAY);
        token = migrator.token();
        alice = vm.addr(0xA1);
        bob = vm.addr(0xB0);
        legacy.mint(alice, 100e18);
        legacy.mint(bob, 50e18);
    }

    function _approveAndMigrate(address who, uint256 amount) internal {
        vm.prank(who);
        legacy.approve(address(migrator), amount);
        vm.prank(who);
        migrator.migrate(amount);
    }

    // ---------- the happy path ----------

    function test_migrateBurnsLegacyAndIssuesTheSameAmount() public {
        _approveAndMigrate(alice, 40e18);
        require(legacy.balanceOf(DEAD) == 40e18, "sink did not receive the burn");
        require(legacy.balanceOf(alice) == 60e18, "legacy balance not reduced by exactly the amount");
        require(token.balanceOf(alice) == 40e18, "new token not issued 1:1");
        require(migrator.totalMigrated() == 40e18, "total not tracked");
        require(token.totalSupply() == 40e18, "new supply does not equal migrated");
    }

    function test_migratorHoldsNoLegacyAfterMigration() public {
        _approveAndMigrate(alice, 10e18);
        require(legacy.balanceOf(address(migrator)) == 0, "migrator kept legacy tokens");
    }

    function test_issuedTokensStartLocked() public {
        _approveAndMigrate(alice, 40e18);
        require(token.authenticatorOf(alice) == address(0), "migrated account should start Locked");
        vm.prank(alice);
        try token.transfer(bob, 1) {
            revert("a Locked migrated account moved tokens");
        } catch {}
        require(token.balanceOf(alice) == 40e18, "balance changed");
    }

    function test_severalMigrationsKeepSupplyEqualToBurned() public {
        _approveAndMigrate(alice, 30e18);
        _approveAndMigrate(bob, 20e18);
        _approveAndMigrate(alice, 5e18);
        require(token.totalSupply() == 55e18, "supply");
        require(legacy.balanceOf(DEAD) == 55e18, "burned");
        require(migrator.totalMigrated() == 55e18, "total");
    }

    // ---------- refusals ----------

    function test_zeroAmountRefused() public {
        vm.prank(alice);
        try migrator.migrate(0) {
            revert("zero migration accepted");
        } catch {}
    }

    function test_noAllowanceRefused() public {
        vm.prank(alice);
        try migrator.migrate(1e18) {
            revert("migration without allowance accepted");
        } catch {}
        require(legacy.balanceOf(alice) == 100e18 && token.totalSupply() == 0, "state changed");
    }

    function test_refusedAfterMigrationEnd() public {
        _approveAndMigrate(alice, 1e18);
        vm.warp(block.timestamp + 366 days);
        vm.prank(bob);
        legacy.approve(address(migrator), 1e18);
        vm.prank(bob);
        try migrator.migrate(1e18) {
            revert("migration accepted after the end");
        } catch {}
    }

    function test_feeOnTransferTokenRefusedAndNothingChanges() public {
        FeeToken fee = new FeeToken();
        LegacyMigrator m = new LegacyMigrator(IERC20(address(fee)), block.timestamp + 30 days, "F", "F", DELAY);
        fee.mint(alice, 100e18);
        vm.prank(alice);
        fee.approve(address(m), 100e18);
        vm.prank(alice);
        try m.migrate(100e18) {
            revert("fee-on-transfer token accepted");
        } catch {}
        require(fee.balanceOf(alice) == 100e18, "legacy balance changed");
        require(m.token().totalSupply() == 0 && m.totalMigrated() == 0, "new supply changed");
    }

    function test_tokenThatReturnsNoBoolStillMigrates() public {
        NoBoolToken nb = new NoBoolToken();
        LegacyMigrator m = new LegacyMigrator(IERC20(address(nb)), block.timestamp + 30 days, "N", "N", DELAY);
        nb.mint(alice, 10e18);
        vm.prank(alice);
        nb.approve(address(m), 10e18);
        vm.prank(alice);
        m.migrate(10e18);
        require(nb.balanceOf(DEAD) == 10e18, "sink did not receive");
        require(m.token().balanceOf(alice) == 10e18, "not issued");
    }

    function test_reentrantLegacyTokenIsBlocked() public {
        ReentrantToken re = new ReentrantToken();
        LegacyMigrator m = new LegacyMigrator(IERC20(address(re)), block.timestamp + 30 days, "R", "R", DELAY);
        re.arm(m);
        re.mint(alice, 10e18);
        vm.prank(alice);
        re.approve(address(m), 10e18);
        vm.prank(alice);
        try m.migrate(5e18) {
            revert("reentrant migration accepted");
        } catch (bytes memory reason) {
            // The nested call must be stopped by the guard itself, not by some other check.
            bytes4 expected = bytes4(keccak256("ReentrancyGuardReentrantCall()"));
            require(reason.length >= 4 && bytes4(reason) == expected, "reverted for a reason other than the reentrancy guard");
        }
        require(re.balanceOf(alice) == 10e18 && m.totalMigrated() == 0, "state changed");
    }

    // ---------- the token ----------

    function test_onlyTheMigratorMints() public {
        try token.mintFromMigration(alice, 1e18) {
            revert("someone other than the migrator minted");
        } catch {}
        require(token.totalSupply() == 0, "supply changed");
    }

    function test_deploymentRefusesPastEnd() public {
        try new LegacyMigrator(IERC20(address(legacy)), block.timestamp, "X", "X", DELAY) {
            revert("past end accepted");
        } catch {}
    }

    function test_deploymentRefusesNon18Decimals() public {
        SixDecimalToken six = new SixDecimalToken();
        try new LegacyMigrator(IERC20(address(six)), block.timestamp + 30 days, "X", "X", DELAY) {
            revert("non-18-decimal token accepted");
        } catch {}
    }

    function test_deploymentRefusesShortRecoveryDelay() public {
        try new LegacyMigrator(IERC20(address(legacy)), block.timestamp + 30 days, "X", "X", 1 days) {
            revert("recovery delay below the 2-day minimum accepted");
        } catch {}
    }
}
