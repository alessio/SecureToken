// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {EIP712} from "@openzeppelin/contracts/utils/cryptography/EIP712.sol";
import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";
import {IERC1271} from "@openzeppelin/contracts/interfaces/IERC1271.sol";

/// ERC20 where every account starts Locked. A locked account can receive tokens but cannot spend them.
/// Enrollment (enroll) requires the account's wallet key to submit it and a device signature to prove
/// possession of the new authenticator. Enrolled accounts spend only through secureTransfer.
contract PendingEnrollToken is ERC20, EIP712 {
    using ECDSA for bytes32;

    bytes32 public constant TRANSFER_TYPEHASH = keccak256(
        "SecureTransfer(address from,address to,uint256 amount,uint256 nonce,uint256 deadline)"
    );
    bytes32 public constant ENROLL_TYPEHASH = keccak256(
        "Enroll(address account,address authenticator,address guardian,address backup,uint256 nonce,uint256 deadline)"
    );
    bytes32 public constant SET_AUTH_TYPEHASH = keccak256(
        "SetAuthenticator(address account,address newAuthenticator,uint256 nonce,uint256 deadline)"
    );
    bytes32 public constant SET_GUARDIAN_TYPEHASH = keccak256(
        "SetGuardian(address account,address newGuardian,uint256 nonce,uint256 deadline)"
    );
    bytes32 public constant SET_BACKUP_TYPEHASH = keccak256(
        "SetBackup(address account,address newBackup,uint256 nonce,uint256 deadline)"
    );

    uint256 public constant MIN_RECOVERY_DELAY = 2 days;
    /// Wallet-key vetoes per recovery cycle. The backup key can veto without a limit.
    uint8 public constant MAX_WALLET_VETOES = 3;

    /// Fixed at deployment. Must be at least MIN_RECOVERY_DELAY.
    uint256 public immutable recoveryDelay;

    struct Recovery {
        address newAuthenticator;
        uint64 executeAfter;
    }

    /// address(0) means the account is Locked (not enrolled).
    mapping(address => address) public authenticatorOf;
    mapping(address => address) public guardianOf;
    mapping(address => address) public backupOf;
    mapping(address => Recovery) public pendingRecovery;
    mapping(address => uint256) public nonces;
    mapping(address => uint8) public vetoCount;
    /// Set when the authenticator is set: true if it is a contract (ERC-1271), false if an EOA (ECDSA only).
    /// Recorded, never re-derived from code: an EOA can later acquire code (EIP-7702), and that must not
    /// turn its signatures into a delegate's answers.
    mapping(address => bool) public authenticatorIsContract;

    error Locked();
    error TwoFactorRequired();
    error AlreadyEnrolled();
    error NotEnrolled();
    error Expired();
    error BadNonce();
    error BadSignature();
    error DelegatedEoaAuthenticator();
    error NotGuardian();
    error NoGuardian();
    error InvalidAuthenticator();
    error RecoveryPending();
    error NoPendingRecovery();
    error RecoveryNotReady();
    error DelayTooShort();
    error VetoLimitReached();
    error NotVetoer();

    event Enrolled(address indexed account, address indexed authenticator, address guardian, address backup);
    event AuthenticatorSet(address indexed account, address indexed authenticator);
    event GuardianSet(address indexed account, address indexed guardian);
    event BackupSet(address indexed account, address indexed backup);
    event RecoveryProposed(address indexed account, address indexed newAuthenticator, uint64 executeAfter);
    event RecoveryCancelled(address indexed account, address indexed newAuthenticator, address indexed canceller);
    event RecoveryExecuted(address indexed account, address indexed newAuthenticator);
    event SecureTransfer(address indexed from, address indexed to, uint256 amount);

    /// cancelKey_ may be zero (no pending path: enrollment is immediate, as before).
    /// Otherwise it is the deployer's cancel-only key: it can veto a pending enrollment and nothing else.
    constructor(
        string memory name_,
        string memory symbol_,
        uint256 supply,
        uint256 recoveryDelay_,
        address cancelKey_,
        uint256 enrollDelay_
    )
        ERC20(name_, symbol_)
        EIP712(name_, "1")
    {
        if (recoveryDelay_ < MIN_RECOVERY_DELAY) revert DelayTooShort();
        recoveryDelay = recoveryDelay_;
        if (cancelKey_ != address(0)) {
            if (cancelKey_ == msg.sender) revert CancelKeyMustDiffer();
            if (cancelKey_.code.length != 0) revert CancelKeyMustBeEoa();
            if (enrollDelay_ < 1 hours) revert EnrollDelayTooShort();
            cancelKeyOf[msg.sender] = cancelKey_;
        }
        enrollDelay = enrollDelay_;
        _mint(msg.sender, supply);
    }

    // ---------- Plain ERC20 spending is disabled for every account ----------

    /// Always reverts. Locked accounts get Locked, enrolled accounts get TwoFactorRequired.
    function transfer(address, uint256) public view override returns (bool) {
        if (authenticatorOf[_msgSender()] == address(0)) revert Locked();
        revert TwoFactorRequired();
    }

    /// Always reverts, for the same reasons as transfer.
    function transferFrom(address from, address, uint256) public view override returns (bool) {
        if (authenticatorOf[from] == address(0)) revert Locked();
        revert TwoFactorRequired();
    }

    // ---------- Enrollment: the locked-to-active step ----------

    // ---------- Pending enrollment (the enrollment race defence) ----------
    // Without a cancel key, enrollment is immediate (the v6 behaviour). With one, an enrollment that lacks the
    // cancel key's co-signature becomes PENDING for enrollDelay seconds, and only the cancel key can veto it.

    struct PendingEnrollment {
        address device;
        address guardian;
        address backup;
        uint64 activeAt;
        bool exists;
    }

    mapping(address => address) public cancelKeyOf;
    mapping(address => PendingEnrollment) public pendingEnrollmentOf;
    uint256 public immutable enrollDelay;

    error CancelKeyMustDiffer();
    error CancelKeyMustBeEoa();
    error EnrollDelayTooShort();
    error PendingEnrollmentExists();
    error NoPendingEnrollment();
    error EnrollmentNotReady();
    error NotCancelKey();
    error BadCancelSignature();
    error NoCancelKey();

    event EnrollmentPending(address indexed account, address indexed device, uint64 activeAt);
    event EnrollmentCancelled(address indexed account, address indexed canceller);
    event EnrollmentActivated(address indexed account, address indexed device);

    function pendingOf(address account) external view returns (address device, uint64 activeAt, bool exists) {
        PendingEnrollment storage p = pendingEnrollmentOf[account];
        return (p.device, p.activeAt, p.exists);
    }

    function _enrollChecks(address account, address a, address g, address b, uint256 nonce, uint256 deadline) internal view {
        if (authenticatorOf[account] != address(0)) revert AlreadyEnrolled();
        if (a == address(0)) revert InvalidAuthenticator();
        if (block.timestamp > deadline) revert Expired();
        if (nonce != nonces[account]) revert BadNonce();
        if (_collides(account, a, g, b)) revert InvalidAuthenticator();
        if (g != address(0) && _collides(account, g, a, b)) revert InvalidAuthenticator();
        if (b != address(0) && _collides(account, b, a, g)) revert InvalidAuthenticator();
    }

    function _enrollDigest(address account, address a, address g, address b, uint256 nonce, uint256 deadline)
        internal view returns (bytes32)
    {
        return _hashTypedDataV4(keccak256(abi.encode(ENROLL_TYPEHASH, account, a, g, b, nonce, deadline)));
    }

    function _activate(address account, address a, address g, address b) internal {
        authenticatorOf[account] = a;
        authenticatorIsContract[account] = _authenticatorKind(a);
        guardianOf[account] = g;
        backupOf[account] = b;
        delete pendingRecovery[account];
        vetoCount[account] = 0;
        emit Enrolled(account, a, g, b);
    }

    /// The wallet key submits. The device signs the roles. With a cancel key set, the enrollment is PENDING
    /// (unless enrollWithCancelKey is used) and activates after enrollDelay unless the cancel key vetoes it.
    function enroll(
        address authenticator_,
        address guardian_,
        address backup_,
        uint256 nonce,
        uint256 deadline,
        bytes calldata deviceSig
    ) external {
        address account = _msgSender();
        _enrollChecks(account, authenticator_, guardian_, backup_, nonce, deadline);
        bool isContract = _authenticatorKind(authenticator_);
        _checkAuthenticatorSignature(isContract, authenticator_, _enrollDigest(account, authenticator_, guardian_, backup_, nonce, deadline), deviceSig);
        nonces[account] = nonce + 1;
        if (cancelKeyOf[account] == address(0)) {
            _activate(account, authenticator_, guardian_, backup_);
            return;
        }
        if (pendingEnrollmentOf[account].exists) revert PendingEnrollmentExists();
        uint64 activeAt = uint64(block.timestamp + enrollDelay);
        pendingEnrollmentOf[account] = PendingEnrollment(authenticator_, guardian_, backup_, activeAt, true);
        emit EnrollmentPending(account, authenticator_, activeAt);
    }

    /// Immediate activation, with the cancel key's co-signature over the same Enroll digest. Replaces any pending
    /// enrollment. Requires the wallet key (msg.sender) and the device signature as well.
    function enrollWithCancelKey(
        address authenticator_,
        address guardian_,
        address backup_,
        uint256 nonce,
        uint256 deadline,
        bytes calldata deviceSig,
        bytes calldata cancelSig
    ) external {
        address account = _msgSender();
        address ck = cancelKeyOf[account];
        if (ck == address(0)) revert NoCancelKey();
        _enrollChecks(account, authenticator_, guardian_, backup_, nonce, deadline);
        bool isContract = _authenticatorKind(authenticator_);
        bytes32 digest = _enrollDigest(account, authenticator_, guardian_, backup_, nonce, deadline);
        _checkAuthenticatorSignature(isContract, authenticator_, digest, deviceSig);
        if (ECDSA.recover(digest, cancelSig) != ck) revert BadCancelSignature();
        nonces[account] = nonce + 1;
        delete pendingEnrollmentOf[account];
        _activate(account, authenticator_, guardian_, backup_);
    }

    /// Veto a pending enrollment. Only the account's cancel key can call it. The wallet key cannot.
    function cancelEnrollment(address account) external {
        address ck = cancelKeyOf[account];
        if (ck == address(0) || _msgSender() != ck) revert NotCancelKey();
        if (!pendingEnrollmentOf[account].exists) revert NoPendingEnrollment();
        delete pendingEnrollmentOf[account];
        emit EnrollmentCancelled(account, ck);
    }

    /// Anyone may activate a pending enrollment once its delay has passed and it has not been cancelled.
    function activatePending(address account) external {
        PendingEnrollment memory p = pendingEnrollmentOf[account];
        if (!p.exists) revert NoPendingEnrollment();
        if (block.timestamp < p.activeAt) revert EnrollmentNotReady();
        if (authenticatorOf[account] != address(0)) revert AlreadyEnrolled();
        delete pendingEnrollmentOf[account];
        _activate(account, p.device, p.guardian, p.backup);
        emit EnrollmentActivated(account, p.device);
    }

    // ---------- 2FA-gated transfer ----------

    function secureTransfer(
        address from,
        address to,
        uint256 amount,
        uint256 nonce,
        uint256 deadline,
        bytes calldata authSig
    ) external {
        if (authenticatorOf[from] == address(0)) revert Locked();
        bytes32 structHash = keccak256(abi.encode(TRANSFER_TYPEHASH, from, to, amount, nonce, deadline));
        _authorize(from, structHash, nonce, deadline, authSig);
        _transfer(from, to, amount);
        emit SecureTransfer(from, to, amount);
    }

    // ---------- Role changes on an enrolled account: device signature required ----------

    /// newAuthenticator == address(0) disables 2FA and returns the account to Locked.
    function setAuthenticator(
        address account,
        address newAuthenticator,
        uint256 nonce,
        uint256 deadline,
        bytes calldata sig
    ) external {
        bytes32 structHash = keccak256(abi.encode(SET_AUTH_TYPEHASH, account, newAuthenticator, nonce, deadline));
        _authorize(account, structHash, nonce, deadline, sig);
        if (newAuthenticator != address(0) && _collides(account, newAuthenticator, guardianOf[account], backupOf[account])) {
            revert InvalidAuthenticator();
        }
        delete pendingRecovery[account];
        vetoCount[account] = 0;
        authenticatorOf[account] = newAuthenticator;
        authenticatorIsContract[account] = newAuthenticator != address(0) && _authenticatorKind(newAuthenticator);
        emit AuthenticatorSet(account, newAuthenticator);
    }

    function setGuardian(
        address account,
        address newGuardian,
        uint256 nonce,
        uint256 deadline,
        bytes calldata sig
    ) external {
        bytes32 structHash = keccak256(abi.encode(SET_GUARDIAN_TYPEHASH, account, newGuardian, nonce, deadline));
        _authorize(account, structHash, nonce, deadline, sig);
        if (newGuardian != address(0) && _collides(account, newGuardian, authenticatorOf[account], backupOf[account])) {
            revert InvalidAuthenticator();
        }
        delete pendingRecovery[account];
        guardianOf[account] = newGuardian;
        emit GuardianSet(account, newGuardian);
    }

    function setBackup(
        address account,
        address newBackup,
        uint256 nonce,
        uint256 deadline,
        bytes calldata sig
    ) external {
        bytes32 structHash = keccak256(abi.encode(SET_BACKUP_TYPEHASH, account, newBackup, nonce, deadline));
        _authorize(account, structHash, nonce, deadline, sig);
        if (newBackup != address(0) && _collides(account, newBackup, authenticatorOf[account], guardianOf[account])) {
            revert InvalidAuthenticator();
        }
        delete pendingRecovery[account];
        backupOf[account] = newBackup;
        emit BackupSet(account, newBackup);
    }

    // ---------- Guardian recovery ----------

    /// Wait = recoveryDelay * 2^vetoCount, so each wallet-key veto doubles the wait (at most 8x).
    function proposeRecovery(address account, address newAuthenticator) external {
        address guardian = guardianOf[account];
        if (guardian == address(0)) revert NoGuardian();
        if (_msgSender() != guardian) revert NotGuardian();
        if (authenticatorOf[account] == address(0)) revert NotEnrolled();
        if (newAuthenticator == address(0)) revert InvalidAuthenticator();
        if (_collides(account, newAuthenticator, guardian, backupOf[account])) revert InvalidAuthenticator();
        if (pendingRecovery[account].newAuthenticator != address(0)) revert RecoveryPending();

        uint256 delay = recoveryDelay << vetoCount[account];
        uint64 executeAfter = uint64(block.timestamp + delay);
        pendingRecovery[account] = Recovery(newAuthenticator, executeAfter);
        emit RecoveryProposed(account, newAuthenticator, executeAfter);
    }

    /// Owner's wallet key: at most MAX_WALLET_VETOES per cycle. Backup key: unlimited.
    function cancelRecovery(address account) external {
        Recovery memory r = pendingRecovery[account];
        if (r.newAuthenticator == address(0)) revert NoPendingRecovery();

        address caller = _msgSender();
        if (caller == account) {
            if (vetoCount[account] >= MAX_WALLET_VETOES) revert VetoLimitReached();
            vetoCount[account] += 1;
        } else if (backupOf[account] != address(0) && caller == backupOf[account]) {
            // not counted against the limit
        } else {
            revert NotVetoer();
        }
        delete pendingRecovery[account];
        emit RecoveryCancelled(account, r.newAuthenticator, caller);
    }

    function executeRecovery(address account) external {
        Recovery memory r = pendingRecovery[account];
        if (r.newAuthenticator == address(0)) revert NoPendingRecovery();
        if (block.timestamp < r.executeAfter) revert RecoveryNotReady();
        // roles may have changed since the proposal; re-check at execution
        if (_collides(account, r.newAuthenticator, guardianOf[account], backupOf[account])) revert InvalidAuthenticator();

        delete pendingRecovery[account];
        vetoCount[account] = 0;
        authenticatorOf[account] = r.newAuthenticator;
        authenticatorIsContract[account] = _authenticatorKind(r.newAuthenticator);
        emit AuthenticatorSet(account, r.newAuthenticator);
        emit RecoveryExecuted(account, r.newAuthenticator);
    }

    // ---------- Internal ----------

    /// True if candidate equals the account or either of the other two roles.
    function _collides(address account, address candidate, address other1, address other2)
        internal
        pure
        returns (bool)
    {
        return candidate == account || candidate == other1 || candidate == other2;
    }

    /// An EOA authenticator must sign the digest directly (ECDSA). A contract authenticator (for example an
    /// enterprise approval policy) answers ERC-1271 for the digest. Either way the same digest is checked.
    function _checkAuthenticatorSignature(bool isContract, address authenticator_, bytes32 digest, bytes calldata sig)
        internal
        view
    {
        if (!isContract) {
            // EOA: ECDSA only, regardless of any code the address may have acquired since enrollment.
            if (digest.recover(sig) != authenticator_) revert BadSignature();
        } else {
            // Contract: fail closed if the code is gone (for example after a self-destruct).
            if (authenticator_.code.length == 0) revert BadSignature();
            if (IERC1271(authenticator_).isValidSignature(digest, sig) != IERC1271.isValidSignature.selector) {
                revert BadSignature();
            }
        }
    }

    /// Classifies a new authenticator. An address that carries an EIP-7702 delegation indicator (0xef0100 prefix)
    /// is refused as an EOA: its signatures would be ambiguous, because the delegate can answer for it.
    function _authenticatorKind(address a) internal view returns (bool isContract) {
        bytes memory code = a.code;
        if (code.length == 0) return false;
        if (code.length == 23 && code[0] == 0xef && code[1] == 0x01 && code[2] == 0x00) revert DelegatedEoaAuthenticator();
        return true;
    }

    function _authorize(
        address account,
        bytes32 structHash,
        uint256 nonce,
        uint256 deadline,
        bytes calldata sig
    ) internal {
        address auth = authenticatorOf[account];
        if (auth == address(0)) revert NotEnrolled();
        if (block.timestamp > deadline) revert Expired();
        if (nonce != nonces[account]) revert BadNonce();
        _checkAuthenticatorSignature(authenticatorIsContract[account], auth, _hashTypedDataV4(structHash), sig);
        nonces[account] = nonce + 1;
    }
}
