// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {Guards} from "./Guards.sol";
import {VM, ScriptLog} from "./ScriptVm.sol";

/// Deploys TwoFactorToken (D1.1, #65). Every value is chosen on purpose (no defaults), the chain
/// is a testnet or a local chain and the one asked for, and the signer is a real one. It reads no
/// key, RPC URL or explorer key: the signer comes from forge's own flags (--account on Sepolia,
/// --unlocked --sender on anvil). It is run by `forge script`, which needs no base contract.
contract Deploy {
    struct Config {
        string name;
        string symbol;
        uint256 supply;
        uint256 recoveryDelay;
        uint256 chainId;
    }

    /// Equals TwoFactorToken.MIN_RECOVERY_DELAY (checked by a test).
    uint256 public constant MIN_DELAY = 2 days;
    /// A script guard only. executeAfter is a uint64 and the wait is at most 8 x the delay (R12);
    /// 30 days keeps the worst wait at 240 days and catches a delay typed in milliseconds.
    uint256 public constant MAX_DELAY = 30 days;

    error EmptyName();
    error EmptySymbol();
    error ZeroSupply();
    error DelayTooShort(uint256 given, uint256 min);
    error DelayTooLong(uint256 given, uint256 max);
    error PostCondition(string what);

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
        if (bytes(c.name).length == 0) revert EmptyName();
        if (bytes(c.symbol).length == 0) revert EmptySymbol();
        if (c.supply == 0) revert ZeroSupply();
        if (c.recoveryDelay < MIN_DELAY) revert DelayTooShort(c.recoveryDelay, MIN_DELAY);
        if (c.recoveryDelay > MAX_DELAY) revert DelayTooLong(c.recoveryDelay, MAX_DELAY);
        Guards.checkChain(c.chainId, actualChainId);
    }

    function deploy(Config memory c, address deployer) public returns (TwoFactorToken token) {
        check(c, block.chainid);

        VM.startBroadcast(deployer);
        token = new TwoFactorToken(c.name, c.symbol, c.supply, c.recoveryDelay);
        VM.stopBroadcast();

        _post(token.recoveryDelay() == c.recoveryDelay, "recoveryDelay");
        _post(_same(token.name(), c.name), "name");
        _post(_same(token.symbol(), c.symbol), "symbol");
        _post(token.totalSupply() == c.supply, "totalSupply");
        _post(token.balanceOf(deployer) == c.supply, "balanceOf(deployer)");
        _post(token.authenticatorOf(deployer) == address(0), "deployer is Locked");

        ScriptLog.log(string.concat(
            "TwoFactorToken ", _hex(address(token)),
            " chain ", _dec(block.chainid),
            " deployer ", _hex(deployer),
            " name \"", c.name, "\" symbol \"", c.symbol, "\"",
            " supply ", _dec(c.supply),
            " recoveryDelay ", _dec(c.recoveryDelay)
        ));
    }

    /// The deployer is msg.sender, the supply holder (R16); the walkthrough's first step enrolls it.
    function run() external returns (TwoFactorToken token) {
        Guards.checkSender(msg.sender);
        token = deploy(configFromEnv(), msg.sender);
    }

    function _post(bool ok, string memory what) private pure {
        if (!ok) revert PostCondition(what);
    }

    function _same(string memory a, string memory b) private pure returns (bool) {
        return keccak256(bytes(a)) == keccak256(bytes(b));
    }

    function _dec(uint256 value) private pure returns (string memory) {
        if (value == 0) return "0";
        uint256 digits;
        for (uint256 v = value; v != 0; v /= 10) digits++;
        bytes memory out = new bytes(digits);
        while (value != 0) {
            out[--digits] = bytes1(uint8(48 + value % 10));
            value /= 10;
        }
        return string(out);
    }

    function _hex(address a) private pure returns (string memory) {
        bytes memory alphabet = "0123456789abcdef";
        bytes20 raw = bytes20(a);
        bytes memory out = new bytes(42);
        out[0] = "0";
        out[1] = "x";
        for (uint256 i = 0; i < 20; i++) {
            out[2 + 2 * i] = alphabet[uint8(raw[i]) >> 4];
            out[3 + 2 * i] = alphabet[uint8(raw[i]) & 0x0f];
        }
        return string(out);
    }
}
