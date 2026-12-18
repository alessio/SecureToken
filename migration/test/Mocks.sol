// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {LegacyMigrator} from "../src/LegacyMigrator.sol";

/// Plain legacy token (18 decimals), mintable by the test for setup.
contract LegacyToken is ERC20 {
    constructor() ERC20("Legacy", "LGT") {}
    function mint(address to, uint256 amount) external { _mint(to, amount); }
}

/// Takes a 1% fee on every transfer, so the sink receives less than was sent.
contract FeeToken is ERC20 {
    address public constant DEAD = 0x000000000000000000000000000000000000dEaD;
    constructor() ERC20("Fee", "FEE") {}
    function mint(address to, uint256 amount) external { _mint(to, amount); }
    function _update(address from, address to, uint256 value) internal override {
        if (from != address(0) && to != address(0)) {
            uint256 fee = value / 100;
            super._update(from, address(0), fee);
            super._update(from, to, value - fee);
        } else {
            super._update(from, to, value);
        }
    }
}

/// Like USDT: transferFrom returns nothing instead of a bool.
contract NoBoolToken {
    string public constant name = "NoBool";
    string public constant symbol = "NBL";
    uint8 public constant decimals = 18;
    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    function mint(address to, uint256 amount) external { balanceOf[to] += amount; totalSupply += amount; }
    function approve(address spender, uint256 amount) external returns (bool) { allowance[msg.sender][spender] = amount; return true; }
    function transfer(address to, uint256 amount) external returns (bool) {
        balanceOf[msg.sender] -= amount; balanceOf[to] += amount; return true;
    }
    function transferFrom(address from, address to, uint256 amount) external {
        allowance[from][msg.sender] -= amount;
        balanceOf[from] -= amount;
        balanceOf[to] += amount;
    }
}

/// Calls back into the migrator once, while the migrator is sending to the sink. The callback is a valid
/// migration of the token contract's own balance, so without the reentrancy guard it would succeed.
/// With the guard, it must revert with ReentrancyGuardReentrantCall, and that reason reaches the caller.
contract ReentrantToken is ERC20 {
    address public constant DEAD = 0x000000000000000000000000000000000000dEaD;
    LegacyMigrator public target;
    bool internal armed;

    constructor() ERC20("Reenter", "RE") {}
    function mint(address to, uint256 amount) external { _mint(to, amount); }

    /// Gives this token contract a balance and an allowance to the migrator, and arms one callback.
    function arm(LegacyMigrator t) external {
        target = t;
        _mint(address(this), 100e18);
        _approve(address(this), address(t), type(uint256).max);
        armed = true;
    }

    function _update(address from, address to, uint256 value) internal override {
        if (armed && to == DEAD) {
            armed = false;
            target.migrate(1);
        }
        super._update(from, to, value);
    }
}

/// Six decimals: must be refused by the migrator's 1:1 check.
contract SixDecimalToken is ERC20 {
    constructor() ERC20("Six", "SIX") {}
    function decimals() public pure override returns (uint8) { return 6; }
}
