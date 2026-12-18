// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {TwoFactorHandler} from "./TwoFactorHandler.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

contract TwoFactorInvariantsTest {
    Vm internal constant vm = Vm(VM_ADDR);
    uint256 internal constant DELAY = 2 days;
    uint256 internal constant SUPPLY = 1_000_000e18;

    TwoFactorHandler internal handler;
    TwoFactorToken internal token;

    function setUp() public {
        handler = new TwoFactorHandler();
        token = handler.token();
    }

    /// Foundry reads the fuzzing targets from this function, so only the handler is driven.
    function targetContracts() public view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(handler);
    }

    // ---------- value and accounting ----------

    function invariant_supplyIsConstant() public view {
        require(token.totalSupply() == SUPPLY, "supply changed");
    }

    function invariant_tokensConserved() public view {
        uint256 sum = token.balanceOf(handler.owner()) + token.balanceOf(handler.guardian())
            + token.balanceOf(handler.backup()) + token.balanceOf(handler.attacker())
            + token.balanceOf(handler.other());
        require(sum == SUPPLY, "balances do not sum to supply");
    }

    // ---------- lock and enrollment ----------

    function invariant_noPlainTransfer() public view {
        require(!handler.unauthorizedTransfer(), "plain transfer or transferFrom succeeded");
    }

    function invariant_noSpendWhileLocked() public view {
        require(!handler.lockedSpend(), "tokens moved from a Locked account");
    }

    function invariant_noUnauthorizedEnrollment() public view {
        require(!handler.unauthorizedEnroll(), "enrollment succeeded without the account key, device signature, or valid roles");
    }

    // ---------- authentication ----------

    function invariant_noReplay() public view {
        require(!handler.replayAccepted(), "consumed signature accepted again");
    }

    function invariant_noTamperedPayload() public view {
        require(!handler.tamperAccepted(), "payload accepted with a different recipient or amount");
    }

    function invariant_noExpiredSignature() public view {
        require(!handler.expiredAccepted(), "expired signature accepted");
    }

    function invariant_noStaleOrSkippedNonce() public view {
        require(!handler.badNonceAccepted(), "signature over a stale or skipped nonce accepted");
    }

    function invariant_noRevokedKey() public view {
        require(!handler.revokedKeyAccepted(), "rotated-out authenticator still authorizes transfers");
    }

    function invariant_noNonceRegression() public view {
        require(token.nonces(handler.owner()) >= handler.highestNonceSeen(), "nonce went backwards");
    }

    function invariant_noUnauthorizedRoleChange() public view {
        require(!handler.unauthorizedRoleChange(), "authenticator/guardian/backup changed without a valid signature");
    }

    // ---------- recovery and veto ----------

    function invariant_onlyGuardianProposes() public view {
        require(!handler.unauthorizedProposal(), "non-guardian proposed a recovery");
    }

    function invariant_onlyOwnerOrBackupCancels() public view {
        require(!handler.unauthorizedCancel(), "unauthorized party cancelled a recovery");
    }

    function invariant_noEarlyExecution() public view {
        require(!handler.earlyExecution(), "recovery executed before its delay");
    }

    function invariant_vetoCapHolds() public view {
        require(token.vetoCount(handler.owner()) <= 3, "wallet-key veto cap exceeded");
    }

    function invariant_delayBounded() public view {
        require(handler.maxPendingDelay() <= DELAY * 8, "recovery delay exceeds 8x bound");
    }

    function invariant_rolesDistinct() public view {
        address o = handler.owner();
        address a = token.authenticatorOf(o);
        address g = token.guardianOf(o);
        address b = token.backupOf(o);
        if (a != address(0)) {
            require(a != o && a != g && a != b, "authenticator collides with another role");
        }
        if (g != address(0)) {
            require(g != o && g != b, "guardian collides with another role");
        }
        if (b != address(0)) {
            require(b != o, "backup equals account");
        }
    }

    function invariant_pendingWellFormed() public view {
        (address na, ) = token.pendingRecovery(handler.owner());
        if (na != address(0)) {
            require(token.authenticatorOf(handler.owner()) != address(0), "recovery pending on a Locked account");
        }
    }

    // ---------- deterministic checks (guard against a vacuous fuzz run) ----------

    /// Full recovery path: guardian proposes, time passes, a third party executes, old key is revoked.
    function test_recoveryPathIsReachable() public {
        handler.propose(1, 0);
        require(handler.proposals() == 1, "proposal did not succeed");
        handler.warp(uint32(DELAY));
        handler.execute(3);
        require(handler.recoveries() == 1, "recovery did not execute after the delay");
        require(token.authenticatorOf(handler.owner()) == handler.newAuth(), "authenticator not replaced");
        handler.probeRevoked(3);
        require(!handler.revokedKeyAccepted(), "old authenticator still accepted after recovery");
    }

    /// Veto path: the wallet key vetoes three times, a fourth veto is refused, the backup key still vetoes.
    function test_vetoCapAndBackupReachable() public {
        for (uint256 i = 0; i < 3; i++) {
            handler.propose(1, 0);
            handler.cancel(0);
        }
        require(token.vetoCount(handler.owner()) == 3, "wallet vetoes not counted");
        handler.propose(1, 0);
        handler.cancel(0);
        require(token.vetoCount(handler.owner()) == 3, "veto cap not enforced");
        (address pendingAuth, ) = token.pendingRecovery(handler.owner());
        require(pendingAuth == handler.newAuth(), "recovery cleared by refused veto");
        handler.cancel(2);
        require(handler.backupVetoes() == 1, "backup veto did not succeed");
        require(!handler.unauthorizedCancel(), "unauthorized cancel recorded");
    }

    /// Reproduces the role-collision bug fixed in v4: a recovery to key N, then the backup set to N.
    function test_backupCollisionAfterRecovery() public {
        address n = handler.newAuth();
        handler.propose(1, 0);
        (address pa, ) = token.pendingRecovery(handler.owner());
        require(pa == n, "setup: proposal missing");
        handler.setRole(2, 0, 1, 0);
        require(token.backupOf(handler.owner()) == n, "setup: backup not set to N");
        handler.warp(uint32(9 days));
        handler.warp(uint32(9 days));
        handler.execute(3);
        require(token.authenticatorOf(handler.owner()) != token.backupOf(handler.owner()),
            "authenticator and backup are the same key");
    }

    /// A backup change must discard a pending recovery.
    function test_setBackupDiscardsPendingRecovery() public {
        handler.propose(1, 0);
        (address pa, ) = token.pendingRecovery(handler.owner());
        require(pa != address(0), "setup: no pending recovery");
        handler.setRole(2, 2, 1, 0);
        (address pb, ) = token.pendingRecovery(handler.owner());
        require(pb == address(0), "pending recovery survived a backup change");
    }

    /// Lifecycle: disable returns the account to Locked; re-enrollment works; spending resumes.
    function test_lifecycleReachable() public {
        handler.setRole(0, 2, 1, 0);
        require(token.authenticatorOf(handler.owner()) == address(0), "disable did not lock the account");
        handler.enrollAttempt(0, 3, 4, 1, 0, false, false);
        require(token.authenticatorOf(handler.owner()) == handler.newAuth(), "re-enrollment did not succeed");
        handler.secureTransfer(1, 1, 0);
        require(handler.secureSuccesses() >= 1, "signed transfer did not succeed after re-enrollment");
        require(!handler.lockedSpend() && !handler.unauthorizedEnroll(), "lifecycle violation recorded");
    }

    event Coverage(string name, uint256 value);

    /// Drives the handler with pseudo-random actions and reports which states were reached. Does not assert counts.
    function test_coverageReport() public {
        uint256 seed = 42;
        for (uint256 i = 0; i < 3000; i++) {
            seed = uint256(keccak256(abi.encode(seed, i)));
            _dispatch(seed);
        }
        emit Coverage("secureSuccesses", handler.secureSuccesses());
        emit Coverage("enrollments", handler.enrollments());
        emit Coverage("disables", handler.disables());
        emit Coverage("proposals", handler.proposals());
        emit Coverage("vetoes", handler.vetoes());
        emit Coverage("backupVetoes", handler.backupVetoes());
        emit Coverage("recoveries", handler.recoveries());
        emit Coverage("rotations", handler.rotations());
    }

    /// One pseudo-random action chosen from the seed. Kept separate to limit stack depth.
    function _dispatch(uint256 seed) internal {
        uint8 sel = uint8(seed % 17);
        uint8 a = uint8(seed >> 8);
        uint8 b = uint8(seed >> 16);
        uint8 c = uint8(seed >> 24);
        uint96 amt = uint96(seed >> 32) % 3000e18;
        if (sel == 0) handler.secureTransfer(a, amt, b);
        else if (sel == 1) handler.replay(a);
        else if (sel == 2) handler.tamper(a, amt, b);
        else if (sel == 3) handler.setRole(a, b, c, uint8(seed >> 40));
        else if (sel == 4 || sel == 5) handler.propose(a, b);
        else if (sel == 6 || sel == 7) handler.cancel(a);
        else if (sel == 8) handler.execute(a);
        else if (sel == 9) handler.warp(uint32(seed >> 48));
        else if (sel == 10) handler.probeRevoked(a);
        else if (sel == 11) { if (c % 2 == 0) handler.expiredTransfer(a, amt, b); else handler.wrongNonceTransfer(a, amt, b, c % 3 == 0); }
        else if (sel == 12) handler.recoveryCycle(a, b, c, uint8(seed >> 40));
        else if (sel == 13) handler.transfer(a, b, amt);
        else if (sel == 14) handler.transferBurst(a, amt, b);
        else if (sel == 15) _enrollStep(seed, a, b, c);
        else handler.lifecycleCycle(a, b);
    }

    function _enrollStep(uint256 seed, uint8 a, uint8 b, uint8 c) internal {
        bool badNonce = (seed >> 56) % 4 == 0;
        bool expired = (seed >> 60) % 4 == 0;
        handler.enrollAttempt(a, b, c, uint8(seed >> 40), uint8(seed >> 48), badNonce, expired);
    }
}
