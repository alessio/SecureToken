// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {FastRecoveryToken} from "../fast/FastRecoveryToken.sol";
import {DeployFast} from "../DeployFast.s.sol";
import {Guards} from "../Guards.sol";
import {TestVm, TEST_VM_ADDR} from "./TestVm.sol";

/// Unit tests of spec #160 (FT.A): the testnet-only fast token and its deploy script.
contract DeployFastScriptTest {
    TestVm internal constant vm = TestVm(TEST_VM_ADDR);
    address internal constant ALICE = address(0xA11CE);

    DeployFast internal script;

    function setUp() public {
        script = new DeployFast();
    }

    function good() internal pure returns (DeployFast.Config memory) {
        return DeployFast.Config({
            name: "TEST Two Factor Token",
            symbol: "TFT",
            supply: 1_000_000e18,
            recoveryDelay: 10 minutes,
            chainId: 31337
        });
    }

    function test01_goodConfigPasses() public view {
        DeployFast.Config memory c = good();
        script.check(c, 31337);
        c.recoveryDelay = 5 minutes;
        script.check(c, 31337);
        c.recoveryDelay = 1 hours;
        c.chainId = 11155111;
        script.check(c, 11155111);
    }

    function test02_nameMustSayTest() public {
        string[10] memory bad =
            ["", "TEST", "TEST ", "test Token", "TESTToken", "E202FA Token", "REST Token", "TOST Token", "TEXT Token", "TESS Token"];
        for (uint256 i = 0; i < bad.length; i++) {
            DeployFast.Config memory c = good();
            c.name = bad[i];
            vm.expectRevert(abi.encodeWithSelector(DeployFast.NameMustStartWithTest.selector));
            script.check(c, 31337);
        }
    }

    function test03_emptySymbolAndZeroSupply() public {
        DeployFast.Config memory c = good();
        c.symbol = "";
        vm.expectRevert(abi.encodeWithSelector(DeployFast.EmptySymbol.selector));
        script.check(c, 31337);
        c = good();
        c.supply = 0;
        vm.expectRevert(abi.encodeWithSelector(DeployFast.ZeroSupply.selector));
        script.check(c, 31337);
    }

    /// The release delay (2 days) is refused, so a release .env cannot make a fast token by mistake.
    function test04_delayBounds() public {
        DeployFast.Config memory c = good();
        c.recoveryDelay = 299;
        vm.expectRevert(abi.encodeWithSelector(DeployFast.DelayTooShort.selector, 299, 300));
        script.check(c, 31337);
        uint256[3] memory long = [uint256(3601), 172800, 600000];
        for (uint256 i = 0; i < long.length; i++) {
            c.recoveryDelay = long[i];
            vm.expectRevert(abi.encodeWithSelector(DeployFast.DelayTooLong.selector, long[i], 3600));
            script.check(c, 31337);
        }
    }

    function test05_chainGuards() public {
        DeployFast.Config memory c = good();
        c.chainId = 1;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainNotAllowed.selector, 1));
        script.check(c, 1);
        c.chainId = 11155111;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainMismatch.selector, 11155111, 31337));
        script.check(c, 31337);
    }

    function test06_deployMintsToLockedDeployer() public {
        DeployFast.Config memory c = good();
        c.recoveryDelay = 7 minutes; // not the value every other test uses
        FastRecoveryToken token = script.deploy(c, ALICE);
        require(keccak256(bytes(token.name())) == keccak256(bytes(c.name)), "name");
        require(keccak256(bytes(token.symbol())) == keccak256(bytes(c.symbol)), "symbol");
        require(token.totalSupply() == c.supply, "totalSupply");
        require(token.recoveryDelay() == 420, "recoveryDelay");
        require(token.MIN_RECOVERY_DELAY() == script.MIN_DELAY(), "MIN_DELAY");
        require(token.balanceOf(ALICE) == c.supply, "balanceOf");
        require(token.authenticatorOf(ALICE) == address(0), "locked");
        require(vm.getNonce(ALICE) == 1, "nonce");
    }

    /// The token's own guard: it holds without any script of ours.
    function test07_theTokenRefusesOtherChains() public {
        uint256[5] memory bad = [uint256(1), 10, 137, 17000, 1337];
        for (uint256 i = 0; i < bad.length; i++) {
            vm.chainId(bad[i]);
            vm.expectRevert(abi.encodeWithSelector(FastRecoveryToken.TestChainOnly.selector));
            new FastRecoveryToken("TEST T", "T", 1, 600);
        }
        vm.chainId(11155111);
        require(new FastRecoveryToken("TEST T", "T", 1, 600).recoveryDelay() == 600, "sepolia");
    }

    function test08_runRefusesTheDefaultSender() public {
        vm.expectRevert(abi.encodeWithSelector(Guards.DefaultSender.selector));
        vm.prank(Guards.FOUNDRY_DEFAULT_SENDER);
        script.run();
    }
}
