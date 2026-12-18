// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../../src/TwoFactorToken.sol";
import {Deploy} from "../Deploy.s.sol";
import {Guards} from "../Guards.sol";
import {TestVm, TEST_VM_ADDR} from "./TestVm.sol";

/// Unit tests 1 to 13 of spec #65 (D1.1). Run with `FOUNDRY_TEST=script/test forge test` from
/// contracts/. No test calls vm.setEnv (process-global, and Foundry runs tests in parallel): the
/// environment is tested from Node, in tools/script-dry-run.
contract DeployScriptTest {
    TestVm internal constant vm = TestVm(TEST_VM_ADDR);
    address internal constant ALICE = address(0xA11CE);

    Deploy internal script;

    function setUp() public {
        script = new Deploy();
    }

    function good() internal pure returns (Deploy.Config memory) {
        return Deploy.Config({
            name: "Two Factor Token",
            symbol: "TFT",
            supply: 1_000_000e18,
            recoveryDelay: 2 days,
            chainId: 31337
        });
    }

    // 1
    function test01_goodConfigPasses() public view {
        Deploy.Config memory c = good();
        script.check(c, 31337);
        c.recoveryDelay = 30 days;
        script.check(c, 31337);
        c = good();
        c.chainId = 11155111;
        script.check(c, 11155111);
    }

    // 2
    function test02_emptyName() public {
        Deploy.Config memory c = good();
        c.name = "";
        vm.expectRevert(abi.encodeWithSelector(Deploy.EmptyName.selector));
        script.check(c, 31337);
    }

    // 3
    function test03_emptySymbol() public {
        Deploy.Config memory c = good();
        c.symbol = "";
        vm.expectRevert(abi.encodeWithSelector(Deploy.EmptySymbol.selector));
        script.check(c, 31337);
    }

    // 4
    function test04_zeroSupply() public {
        Deploy.Config memory c = good();
        c.supply = 0;
        vm.expectRevert(abi.encodeWithSelector(Deploy.ZeroSupply.selector));
        script.check(c, 31337);
    }

    // 5
    function test05_delayTooShort() public {
        Deploy.Config memory c = good();
        c.recoveryDelay = 2 days - 1;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooShort.selector, 172799, 172800));
        script.check(c, 31337);
        c.recoveryDelay = 0;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooShort.selector, 0, 172800));
        script.check(c, 31337);
    }

    // 6
    function test06_delayTooLong() public {
        Deploy.Config memory c = good();
        c.recoveryDelay = 30 days + 1;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooLong.selector, 2592001, 2592000));
        script.check(c, 31337);
        c.recoveryDelay = 172800000; // two days typed in milliseconds
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooLong.selector, 172800000, 2592000));
        script.check(c, 31337);
    }

    // 7
    function test07_chainNotAllowed() public {
        uint256[4] memory ids = [uint256(1), 10, 137, 17000];
        for (uint256 i = 0; i < ids.length; i++) {
            Deploy.Config memory c = good();
            c.chainId = ids[i];
            vm.expectRevert(abi.encodeWithSelector(Guards.ChainNotAllowed.selector, ids[i]));
            script.check(c, ids[i]);
        }
    }

    // 8
    function test08_chainMismatch() public {
        Deploy.Config memory c = good();
        c.chainId = 11155111;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainMismatch.selector, 11155111, 31337));
        script.check(c, 31337);
    }

    // 9
    function test09_precedence() public {
        Deploy.Config memory c = Deploy.Config({name: "", symbol: "", supply: 0, recoveryDelay: 0, chainId: 1});
        vm.expectRevert(abi.encodeWithSelector(Deploy.EmptyName.selector));
        script.check(c, 2);
        c.name = "N";
        vm.expectRevert(abi.encodeWithSelector(Deploy.EmptySymbol.selector));
        script.check(c, 2);
        c.symbol = "S";
        vm.expectRevert(abi.encodeWithSelector(Deploy.ZeroSupply.selector));
        script.check(c, 2);
        c.supply = 1;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooShort.selector, 0, 172800));
        script.check(c, 2);
        c.recoveryDelay = 172800000;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooLong.selector, 172800000, 2592000));
        script.check(c, 2);
        c.recoveryDelay = 2 days;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainNotAllowed.selector, 2));
        script.check(c, 2);
    }

    // 10
    function test10_deployMintsToLockedDeployer() public {
        Deploy.Config memory c = good();
        TwoFactorToken token = script.deploy(c, ALICE);
        require(keccak256(bytes(token.name())) == keccak256(bytes(c.name)), "name");
        require(keccak256(bytes(token.symbol())) == keccak256(bytes(c.symbol)), "symbol");
        require(token.totalSupply() == c.supply, "totalSupply");
        require(token.recoveryDelay() == c.recoveryDelay, "recoveryDelay");
        require(token.balanceOf(ALICE) == c.supply, "balanceOf");
        require(token.authenticatorOf(ALICE) == address(0), "locked");
        require(vm.getNonce(ALICE) == 1, "nonce");
        vm.expectRevert(abi.encodeWithSelector(TwoFactorToken.Locked.selector));
        vm.prank(ALICE);
        token.transfer(address(0xB0B), 1);
    }

    // 11
    function test11_minDelayMatchesContract() public {
        TwoFactorToken token = script.deploy(good(), ALICE);
        require(script.MIN_DELAY() == token.MIN_RECOVERY_DELAY(), "MIN_DELAY");
    }

    // 12
    function test12_badConfigCreatesNothing() public {
        Deploy.Config memory c = good();
        c.recoveryDelay = 1;
        vm.expectRevert(abi.encodeWithSelector(Deploy.DelayTooShort.selector, 1, 172800));
        script.deploy(c, ALICE);
        require(vm.getNonce(ALICE) == 0, "no contract was created");
    }

    // 13
    function test13_runRefusesTheDefaultSender() public {
        vm.expectRevert(abi.encodeWithSelector(Guards.DefaultSender.selector));
        vm.prank(Guards.FOUNDRY_DEFAULT_SENDER);
        script.run();
    }
}
