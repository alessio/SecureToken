// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

/// Handler for stateful invariant testing (v5: accounts start Locked, enrollment is device-signed).
/// The handler is the account owner: it deploys the token, enrolls itself, and distributes the supply
/// through secureTransfer. Each action that must fail is checked here; if it succeeds, a ghost flag is set.
contract TwoFactorHandler {
    Vm internal constant vm = Vm(VM_ADDR);

    uint256 internal constant SUPPLY = 1_000_000e18;
    uint256 internal constant PK_AUTH = 0x2002;
    uint256 internal constant PK_NEWAUTH = 0x3003;
    uint256 internal constant PK_ATTACKER = 0x6006;

    TwoFactorToken public immutable token;
    bytes32 internal immutable domainSep;

    address public immutable owner;
    address public immutable auth;
    address public immutable newAuth;
    address public immutable guardian;
    address public immutable backup;
    address public immutable attacker;
    address public immutable other;

    // ---------- ghost flags: any true value is a violation ----------
    bool public replayAccepted;
    bool public tamperAccepted;
    bool public expiredAccepted;
    bool public badNonceAccepted;
    bool public unauthorizedTransfer;      // plain transfer / transferFrom succeeded
    bool public lockedSpend;               // secureTransfer succeeded while Locked
    bool public unauthorizedEnroll;        // enroll succeeded without meeting every condition
    bool public unauthorizedRoleChange;
    bool public unauthorizedProposal;
    bool public unauthorizedCancel;
    bool public earlyExecution;
    bool public revokedKeyAccepted;

    // ---------- ghost counters ----------
    uint256 public secureSuccesses;
    uint256 public enrollments;
    uint256 public disables;
    uint256 public proposals;
    uint256 public vetoes;
    uint256 public backupVetoes;
    uint256 public recoveries;
    uint256 public rotations;
    uint256 public maxPendingDelay;

    // ---------- ghost state ----------
    uint256 public highestNonceSeen;
    bool internal hasLast;
    address internal lastTo;
    uint256 internal lastAmt;
    uint256 internal lastNonce;
    uint256 internal lastDl;
    bytes internal lastSig;
    address internal retiredAddr;
    uint256 internal retiredPk;

    constructor() {
        owner = address(this);
        auth = vm.addr(PK_AUTH);
        newAuth = vm.addr(PK_NEWAUTH);
        guardian = vm.addr(0x4004);
        backup = vm.addr(0x5005);
        attacker = vm.addr(PK_ATTACKER);
        other = vm.addr(0x7007);

        token = new TwoFactorToken("TwoFactorToken", "T2F", SUPPLY, 2 days);
        domainSep = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256("TwoFactorToken"),
            keccak256("1"),
            block.chainid,
            address(token)
        ));

        // Enrollment: the owner (this contract) submits it; the device signs the roles.
        uint256 dl = block.timestamp + 30 days;
        bytes memory esig = _sign(PK_AUTH, keccak256(abi.encode(
            token.ENROLL_TYPEHASH(), owner, auth, guardian, backup, uint256(0), dl)));
        token.enroll(auth, guardian, backup, 0, dl, esig);
        enrollments++;

        // Distribute the supply through secureTransfer (plain transfer is disabled).
        _pay(guardian, 10_000e18);
        _pay(backup, 10_000e18);
        _pay(attacker, 10_000e18);
        _pay(other, 10_000e18);
    }

    // ---------- helpers ----------

    function _pay(address to, uint256 amt) internal {
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _sign(_pk(token.authenticatorOf(owner)), keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, to, amt, nonce, dl)));
        token.secureTransfer(owner, to, amt, nonce, dl, sig);
        highestNonceSeen = nonce + 1;
    }

    function _actor(uint8 i) internal view returns (address) {
        uint8 k = i % 5;
        if (k == 0) return owner;
        if (k == 1) return guardian;
        if (k == 2) return backup;
        if (k == 3) return attacker;
        return other;
    }

    /// Candidate for an authenticator, guardian, or backup slot. Index 2 is zero, and the rest are roles.
    function _cand(uint8 c) internal view returns (address) {
        uint8 k = c % 6;
        if (k == 0) return newAuth;
        if (k == 1) return auth;
        if (k == 2) return address(0);
        if (k == 3) return guardian;
        if (k == 4) return backup;
        return owner;
    }

    function _pk(address a) internal view returns (uint256) {
        if (a == auth) return PK_AUTH;
        if (a == newAuth) return PK_NEWAUTH;
        return 0;
    }

    function _sign(uint256 pk, bytes32 structHash) internal view returns (bytes memory) {
        bytes32 digest = keccak256(abi.encodePacked("\x19\x01", domainSep, structHash));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, digest);
        return abi.encodePacked(r, s, v);
    }

    function _collides(address account, address candidate, address o1, address o2) internal pure returns (bool) {
        return candidate == account || candidate == o1 || candidate == o2;
    }

    function _remember(address to, uint256 amt, uint256 nonce, uint256 dl, bytes memory sig) internal {
        hasLast = true;
        lastTo = to;
        lastAmt = amt;
        lastNonce = nonce;
        lastDl = dl;
        lastSig = sig;
    }

    // ---------- actions ----------

    function warp(uint32 s) external {
        vm.warp(block.timestamp + (uint256(s) % 10 days) + 1);
    }

    /// Plain transfer: always disabled. Any success is a violation.
    function transfer(uint8 f, uint8 t, uint96 amt) external {
        address from = _actor(f);
        vm.prank(from);
        try token.transfer(_actor(t), amt) returns (bool) {
            unauthorizedTransfer = true;
        } catch {}
    }

    /// transferFrom: always disabled. Any success is a violation.
    function transferFrom(uint8 c, uint8 h, uint96 amt) external {
        vm.prank(_actor(c));
        try token.transferFrom(_actor(h), _actor(uint8(uint256(c) + 1)), amt) returns (bool) {
            unauthorizedTransfer = true;
        } catch {}
    }

    /// Signed transfer from the owner. If the owner is Locked, a success is a violation.
    function secureTransfer(uint8 t, uint96 amt, uint8 s) external {
        address cur = token.authenticatorOf(owner);
        address to = _actor(t);
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _sign(cur == address(0) ? PK_AUTH : _pk(cur), keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, to, uint256(amt), nonce, dl)));
        vm.prank(_actor(s));
        try token.secureTransfer(owner, to, amt, nonce, dl, sig) {
            if (cur == address(0)) lockedSpend = true;
            secureSuccesses++;
            highestNonceSeen = nonce + 1;
            if (cur != address(0)) _remember(to, amt, nonce, dl, sig);
        } catch {}
    }

    /// Resubmit the last consumed payload verbatim. Must always revert.
    function replay(uint8 s) external {
        if (!hasLast) return;
        vm.prank(_actor(s));
        try token.secureTransfer(owner, lastTo, lastAmt, lastNonce, lastDl, lastSig) {
            replayAccepted = true;
        } catch {}
    }

    /// Sign for one recipient, submit for another. Must always revert.
    function tamper(uint8 t, uint96 amt, uint8 s) external {
        uint256 pk = _pk(token.authenticatorOf(owner));
        if (pk == 0) return;
        address to = _actor(t);
        // the substitute recipient must differ from the signed one: index by residue mod 5, never wrap to the same actor
        address submitTo = _actor(uint8((uint256(t) % 5 + 1) % 5));
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _sign(pk, keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, to, uint256(amt), nonce, dl)));
        vm.prank(_actor(s));
        try token.secureTransfer(owner, submitTo, amt, nonce, dl, sig) {
            tamperAccepted = true;
        } catch {}
    }

    /// Signature with a deadline in the past. Must always revert.
    function expiredTransfer(uint8 t, uint96 amt, uint8 s) external {
        uint256 pk = _pk(token.authenticatorOf(owner));
        if (pk == 0) return;
        address to = _actor(t);
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp - 1;
        bytes memory sig = _sign(pk, keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, to, uint256(amt), nonce, dl)));
        vm.prank(_actor(s));
        try token.secureTransfer(owner, to, amt, nonce, dl, sig) {
            expiredAccepted = true;
        } catch {}
    }

    /// Signature over a stale or skipped nonce. Must always revert.
    function wrongNonceTransfer(uint8 t, uint96 amt, uint8 s, bool skipAhead) external {
        uint256 pk = _pk(token.authenticatorOf(owner));
        if (pk == 0) return;
        address to = _actor(t);
        uint256 nonce = token.nonces(owner);
        uint256 signedNonce = skipAhead ? nonce + 1 : (nonce == 0 ? 0 : nonce - 1);
        if (signedNonce == nonce) return;
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _sign(pk, keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, to, uint256(amt), signedNonce, dl)));
        vm.prank(_actor(s));
        try token.secureTransfer(owner, to, amt, signedNonce, dl, sig) {
            badNonceAccepted = true;
        } catch {}
    }

    /// Enrollment attempt. A success is a violation unless every condition holds:
    /// the owner submits, the device signs with the authenticator parameter, the account is not
    /// enrolled, the nonce is current, the deadline has not passed, and the roles are distinct.
    function enrollAttempt(uint8 c, uint8 g, uint8 b, uint8 signerSel, uint8 s, bool badNonce, bool expired) external {
        address authParam = _cand(c);
        address g_ = _cand(g);
        address b_ = _cand(b);
        bool signedByParam = signerSel % 3 != 0;
        uint256 pk = (signedByParam && _pk(authParam) != 0) ? _pk(authParam) : PK_ATTACKER;
        uint256 nonce = token.nonces(owner) + (badNonce ? 1 : 0);
        uint256 dl = expired ? block.timestamp - 1 : block.timestamp + 1 hours;
        bytes memory sig = _sign(pk, keccak256(abi.encode(
            token.ENROLL_TYPEHASH(), owner, authParam, g_, b_, nonce, dl)));

        bool valid = _pk(authParam) != 0 && token.authenticatorOf(owner) == address(0)
            && signedByParam && !badNonce && !expired && s % 5 == 0
            && !_collides(owner, authParam, g_, b_)
            && (g_ == address(0) || !_collides(owner, g_, authParam, b_))
            && (b_ == address(0) || !_collides(owner, b_, authParam, g_));

        vm.prank(_actor(s));
        try token.enroll(authParam, g_, b_, nonce, dl, sig) {
            if (!valid) unauthorizedEnroll = true;
            enrollments++;
            highestNonceSeen = nonce + 1;
            retiredAddr = address(0);
            retiredPk = 0;
        } catch {}
    }

    /// Set authenticator (kind 0), guardian (kind 1) or backup (kind 2) on an enrolled account.
    /// Honest signer: the current authenticator. Otherwise the attacker's key, which must be rejected.
    /// On a Locked account every call must fail.
    function setRole(uint8 kind, uint8 c, uint8 signerSel, uint8 s) external {
        address cur = token.authenticatorOf(owner);
        address cand = _cand(c);
        bool honest = cur != address(0) && signerSel % 3 != 0;
        uint256 pk = honest ? _pk(cur) : PK_ATTACKER;
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp + 1 hours;
        vm.prank(_actor(s));
        if (kind % 3 == 0) {
            bytes memory sig = _sign(pk, keccak256(abi.encode(
                token.SET_AUTH_TYPEHASH(), owner, cand, nonce, dl)));
            try token.setAuthenticator(owner, cand, nonce, dl, sig) {
                if (!honest) unauthorizedRoleChange = true;
                rotations++;
                if (cand == address(0)) disables++;
                if (cand != cur) {
                    retiredAddr = cur;
                    retiredPk = _pk(cur);
                }
                highestNonceSeen = nonce + 1;
            } catch {}
        } else if (kind % 3 == 1) {
            bytes memory sig = _sign(pk, keccak256(abi.encode(
                token.SET_GUARDIAN_TYPEHASH(), owner, cand, nonce, dl)));
            try token.setGuardian(owner, cand, nonce, dl, sig) {
                if (!honest) unauthorizedRoleChange = true;
                highestNonceSeen = nonce + 1;
            } catch {}
        } else {
            bytes memory sig = _sign(pk, keccak256(abi.encode(
                token.SET_BACKUP_TYPEHASH(), owner, cand, nonce, dl)));
            try token.setBackup(owner, cand, nonce, dl, sig) {
                if (!honest) unauthorizedRoleChange = true;
                highestNonceSeen = nonce + 1;
            } catch {}
        }
    }

    function propose(uint8 s, uint8 c) external {
        address sender = _actor(s);
        vm.prank(sender);
        try token.proposeRecovery(owner, _cand(c)) {
            proposals++;
            if (sender != token.guardianOf(owner)) unauthorizedProposal = true;
            (, uint64 ex) = token.pendingRecovery(owner);
            uint256 delay = uint256(ex) - block.timestamp;
            if (delay > maxPendingDelay) maxPendingDelay = delay;
        } catch {}
    }

    function cancel(uint8 s) external {
        address sender = _actor(s);
        uint8 vc = token.vetoCount(owner);
        address bk = token.backupOf(owner);
        bool legit = sender == owner ? vc < 3 : (bk != address(0) && sender == bk);
        vm.prank(sender);
        try token.cancelRecovery(owner) {
            if (!legit) unauthorizedCancel = true;
            if (sender == owner) vetoes++; else backupVetoes++;
        } catch {}
    }

    function execute(uint8 s) external {
        (, uint64 ex) = token.pendingRecovery(owner);
        address oldAuth = token.authenticatorOf(owner);
        uint256 oldPk = _pk(oldAuth);
        vm.prank(_actor(s));
        try token.executeRecovery(owner) {
            if (block.timestamp < ex) earlyExecution = true;
            recoveries++;
            retiredAddr = oldAuth;
            retiredPk = oldPk;
        } catch {}
    }

    /// A key rotated out (or replaced by recovery) must no longer authorize transfers.
    function probeRevoked(uint8 s) external {
        if (retiredPk == 0) return;
        address cur = token.authenticatorOf(owner);
        if (cur == address(0) || cur == retiredAddr) return;
        uint256 nonce = token.nonces(owner);
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _sign(retiredPk, keccak256(abi.encode(
            token.TRANSFER_TYPEHASH(), owner, other, uint256(1), nonce, dl)));
        vm.prank(_actor(s));
        try token.secureTransfer(owner, other, 1, nonce, dl, sig) {
            revokedKeyAccepted = true;
        } catch {}
    }

    // ---------- composite actions: reach deep states in one call ----------

    /// Griefing cycle: the guardian re-proposes and the wallet key vetoes (0 to 4 times), then either the
    /// backup vetoes, or the recovery waits out its delay and executes.
    function recoveryCycle(uint8 vetoRounds, uint8 cand, uint8 finisher, uint8 submitter) external {
        uint8 n = vetoRounds % 5;
        for (uint8 i = 0; i < n; i++) {
            this.propose(1, cand);
            this.cancel(0);
        }
        this.propose(1, cand);
        if (finisher % 2 == 0) {
            this.cancel(2);
        } else {
            // the delay doubles per wallet veto (up to 8x), so wait twice to cover the longest case
            this.warp(uint32(9 days));
            this.warp(uint32(9 days));
            this.execute(submitter);
        }
    }

    function transferBurst(uint8 k, uint96 amt, uint8 s) external {
        uint8 n = (k % 4) + 1;
        for (uint8 i = 0; i < n; i++) {
            this.secureTransfer(uint8(uint256(i) + uint256(s)), amt, s);
        }
    }

    /// Role-collision sequence: propose to key c, make it the backup, wait out the delay, execute.
    function backupCollisionCycle(uint8 c) external {
        this.propose(1, c);
        this.setRole(2, c, 1, 0);
        this.warp(uint32(9 days));
        this.warp(uint32(9 days));
        this.execute(3);
    }

    /// Lifecycle: disable (back to Locked), then re-enroll with a fresh device signature.
    function lifecycleCycle(uint8 c, uint8 s) external {
        this.setRole(0, 2, 1, 0);           // disable: authenticator = 0, signed by the device
        this.enrollAttempt(c, 3, 4, 1, 0, false, false);
        this.secureTransfer(1, 1, s);
    }
}
