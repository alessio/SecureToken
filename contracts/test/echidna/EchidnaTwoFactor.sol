// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../../src/TwoFactorToken.sol";
import {TokenUnderTest} from "./TokenUnderTest.sol";

/// Echidna harness for the recovery and veto state machine, plus the v5 lock rule.
/// Accounts are enrolled through the test-only setter; every caller is a separate actor contract.
contract Actor {
    TokenUnderTest internal immutable t;
    address internal immutable owner;
    EchidnaTwoFactor internal immutable g;

    constructor(TokenUnderTest t_, address owner_, EchidnaTwoFactor g_) {
        t = t_;
        owner = owner_;
        g = g_;
    }

    function propose(address cand) external {
        bool allowed = address(this) == t.guardianOf(owner);
        try t.proposeRecovery(owner, cand) {
            if (!allowed) g.markPropose();
        } catch {}
    }

    function cancel() external {
        bool allowed = address(this) == t.backupOf(owner);
        try t.cancelRecovery(owner) {
            if (!allowed) g.markCancel();
            if (allowed) g.markBackupVeto();
        } catch {}
    }

    function execute() external {
        (, uint64 ex) = t.pendingRecovery(owner);
        try t.executeRecovery(owner) {
            if (block.timestamp < ex) g.markEarly();
            g.markExecuted();
        } catch {}
    }

    /// Plain transfer by an actor: disabled for every account, so success is a violation.
    function transfer(address to, uint256 amt) external {
        try t.transfer(to, amt) {
            g.markPlain();
        } catch {}
    }
}

contract EchidnaTwoFactor {
    uint256 internal constant SUPPLY = 1_000_000e18;
    uint256 internal constant DELAY = 2 days;
    address internal constant AUTH = address(0xA11CE);
    address internal constant NEWAUTH = address(0xB0B);

    TokenUnderTest public token;
    Actor public guardianA;
    Actor public backupA;
    Actor public attackerA;

    mapping(address => bool) internal isActor;

    // ---------- ghost flags: any true value is a violation ----------
    bool public flagPropose;
    bool public flagCancel;
    bool public flagEarly;
    bool public flagPlain;
    bool public flagOwnerTransfer;
    bool public flagVetoCap;

    // ---------- reachability markers: a property on these should FALSIFY ----------
    bool public reachRecoveryExecuted;
    bool public reachBackupVeto;
    bool public reachWalletVetoCapHit;

    modifier onlyActor() {
        require(isActor[msg.sender], "not an actor");
        _;
    }

    function markPropose() external onlyActor { flagPropose = true; }
    function markCancel() external onlyActor { flagCancel = true; }
    function markEarly() external onlyActor { flagEarly = true; }
    function markPlain() external onlyActor { flagPlain = true; }
    function markExecuted() external onlyActor { reachRecoveryExecuted = true; }
    function markBackupVeto() external onlyActor { reachBackupVeto = true; }

    constructor() {
        token = new TokenUnderTest("TwoFactorToken", "T2F", SUPPLY, DELAY);
        guardianA = new Actor(token, address(this), this);
        backupA = new Actor(token, address(this), this);
        attackerA = new Actor(token, address(this), this);
        isActor[address(guardianA)] = true;
        isActor[address(backupA)] = true;
        isActor[address(attackerA)] = true;

        // Fund the actors (internal transfer), then enroll the account through the test-only setter.
        token.testSend(address(this), address(guardianA), 10_000e18);
        token.testSend(address(this), address(backupA), 10_000e18);
        token.testSend(address(this), address(attackerA), 10_000e18);
        token.testEnroll(address(this), AUTH, address(guardianA), address(backupA));
    }

    // ---------- fuzzed actions ----------

    function _cand(uint8 c) internal view returns (address) {
        uint8 k = c % 5;
        if (k == 0) return NEWAUTH;
        if (k == 1) return AUTH;
        if (k == 2) return address(0);
        if (k == 3) return address(backupA);
        return address(guardianA);
    }

    /// Owner plain transfer: disabled while enrolled, so success is a violation.
    function ownerTransfer(address to, uint256 amt) external {
        try token.transfer(to, amt) {
            flagOwnerTransfer = true;
        } catch {}
    }

    /// Owner veto with the wallet key: at most MAX_WALLET_VETOES per cycle.
    function ownerCancel() external {
        _ownerCancel();
    }

    function _ownerCancel() internal {
        uint8 vc = token.vetoCount(address(this));
        try token.cancelRecovery(address(this)) {
            if (vc >= 3) flagVetoCap = true;
        } catch {
            if (vc >= 3) reachWalletVetoCapHit = true;
        }
    }

    function guardianPropose(uint8 c) external { guardianA.propose(_cand(c)); }
    function attackerPropose(uint8 c) external { attackerA.propose(_cand(c)); }
    function guardianCancel() external { guardianA.cancel(); }
    function backupCancel() external { backupA.cancel(); }
    function attackerCancel() external { attackerA.cancel(); }
    function anyExecute(uint8 who) external {
        if (who % 3 == 0) guardianA.execute();
        else if (who % 3 == 1) backupA.execute();
        else attackerA.execute();
    }

    /// Griefing loop from the threat model: the guardian re-proposes, the wallet key vetoes, four times.
    function griefCycle(uint8 c) external {
        for (uint8 i = 0; i < 4; i++) {
            guardianA.propose(_cand(c));
            _ownerCancel();
        }
    }

    /// Actors try plain transfers (always disabled).
    function actorTransfer(uint8 who, uint8 to, uint256 amt) external {
        address dst = to % 2 == 0 ? address(guardianA) : address(backupA);
        if (who % 3 == 0) guardianA.transfer(dst, amt);
        else if (who % 3 == 1) backupA.transfer(dst, amt);
        else attackerA.transfer(dst, amt);
    }

    // ---------- properties (must return true) ----------

    function echidna_supply_constant() public view returns (bool) {
        return token.totalSupply() == SUPPLY;
    }

    /// Tracked holders can never hold more than the total supply.
    function echidna_holders_within_supply() public view returns (bool) {
        uint256 sum = token.balanceOf(address(this)) + token.balanceOf(address(guardianA))
            + token.balanceOf(address(backupA)) + token.balanceOf(address(attackerA));
        return sum <= SUPPLY;
    }

    function echidna_plain_transfer_disabled() public view returns (bool) {
        return !flagPlain && !flagOwnerTransfer;
    }

    function echidna_only_guardian_proposes() public view returns (bool) {
        return !flagPropose;
    }

    function echidna_only_owner_or_backup_cancels() public view returns (bool) {
        return !flagCancel;
    }

    function echidna_no_early_execution() public view returns (bool) {
        return !flagEarly;
    }

    function echidna_wallet_veto_cap() public view returns (bool) {
        return !flagVetoCap && token.vetoCount(address(this)) <= 3;
    }

    function echidna_roles_distinct() public view returns (bool) {
        address a = token.authenticatorOf(address(this));
        address g = token.guardianOf(address(this));
        address b = token.backupOf(address(this));
        return a != address(this) && a != g && a != b && g != address(this) && g != b && b != address(this);
    }

    function echidna_delay_bounded() public view returns (bool) {
        (address na, uint64 ex) = token.pendingRecovery(address(this));
        if (na == address(0)) return true;
        return uint256(ex) <= block.timestamp + DELAY * 8;
    }

    // Reachability: these are EXPECTED to be falsified during a healthy run.
    function echidna_reach_recovery_executes() public view returns (bool) { return !reachRecoveryExecuted; }
    function echidna_reach_backup_veto() public view returns (bool) { return !reachBackupVeto; }
    function echidna_reach_wallet_veto_cap() public view returns (bool) { return !reachWalletVetoCapHit; }
}
