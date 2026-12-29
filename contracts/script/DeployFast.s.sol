// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {FastRecoveryToken} from "./fast/FastRecoveryToken.sol";
import {Guards} from "./Guards.sol";
import {VM} from "./ScriptVm.sol";

/// Deploys FastRecoveryToken (FT.A, #160), the testnet-only copy of TwoFactorToken with a recovery
/// delay of minutes, for repeated test runs. Never release evidence: that is Deploy.s.sol.
/// It reads the same variables as Deploy.s.sol, and each script refuses the other's values.
contract DeployFast {
    struct Config {
        string name;
        string symbol;
        uint256 supply;
        uint256 recoveryDelay;
        uint256 chainId;
    }

    /// Equals FastRecoveryToken.MIN_RECOVERY_DELAY (checked by a test).
    uint256 public constant MIN_DELAY = 5 minutes;
    /// Far below the real token's 2 days, so that no value fits both scripts.
    uint256 public constant MAX_DELAY = 1 hours;

    error NameMustStartWithTest();
    error EmptySymbol();
    error ZeroSupply();
    error DelayTooShort(uint256 given, uint256 min);
    error DelayTooLong(uint256 given, uint256 max);

    /// All five variables are required. envUint names the variable when it is missing or bad.
    function configFromEnv() public view returns (Config memory) {
        return Config({
            name: VM.envString("TOKEN_NAME"),
            symbol: VM.envString("TOKEN_SYMBOL"),
            supply: VM.envUint("TOKEN_SUPPLY"),
            recoveryDelay: VM.envUint("RECOVERY_DELAY"),
            chainId: VM.envUint("TARGET_CHAIN_ID")
        });
    }

    /// The first failure wins, so an error always names one cause.
    function check(Config memory c, uint256 actualChainId) public pure {
        if (!_saysTest(bytes(c.name))) revert NameMustStartWithTest();
        if (bytes(c.symbol).length == 0) revert EmptySymbol();
        if (c.supply == 0) revert ZeroSupply();
        if (c.recoveryDelay < MIN_DELAY) revert DelayTooShort(c.recoveryDelay, MIN_DELAY);
        if (c.recoveryDelay > MAX_DELAY) revert DelayTooLong(c.recoveryDelay, MAX_DELAY);
        Guards.checkChain(c.chainId, actualChainId);
    }

    function deploy(Config memory c, address deployer) public returns (FastRecoveryToken token) {
        check(c, block.chainid);
        VM.startBroadcast(deployer);
        token = new FastRecoveryToken(c.name, c.symbol, c.supply, c.recoveryDelay);
        VM.stopBroadcast();
    }

    /// The deployer is msg.sender, the supply holder, as in Deploy.s.sol. Forge prints the token's address.
    function run() external returns (FastRecoveryToken token) {
        Guards.checkSender(msg.sender);
        token = deploy(configFromEnv(), msg.sender);
    }

    /// Wallets and explorers show the name, so it must say what the token is: "TEST " and then more.
    function _saysTest(bytes memory name) private pure returns (bool) {
        return name.length > 5 && name[0] == "T" && name[1] == "E" && name[2] == "S" && name[3] == "T" && name[4] == " ";
    }
}
