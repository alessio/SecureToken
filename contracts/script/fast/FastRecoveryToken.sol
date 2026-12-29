// SPDX-License-Identifier: CC0-1.0
// TESTNET ONLY, never for mainnet or for value: the recovery delay is minutes, not days.
// Made from contracts/src/TwoFactorToken.sol by `python3 tools/deploy/deploy_tool.py fast-token write`. Do not edit.
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {EIP712} from "@openzeppelin/contracts/utils/cryptography/EIP712.sol";
import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";
import {IERC1271} from "@openzeppelin/contracts/interfaces/IERC1271.sol";

/// ERC20 where every account starts Locked. A locked account can receive tokens but cannot spend them.
/// Enrollment (enroll) requires the account's wallet key to submit it and a device signature to prove
/// possession of the new authenticator. Enrolled accounts spend only through secureTransfer.
contract FastRecoveryToken is ERC20, EIP712 {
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

    uint256 public constant MIN_RECOVERY_DELAY = 5 minutes;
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

    error Locked();
    error TwoFactorRequired();
    error AlreadyEnrolled();
    error NotEnrolled();
    error Expired();
    error BadNonce();
    error BadSignature();
    error NotGuardian();
    error NoGuardian();
    error InvalidAuthenticator();
    error RecoveryPending();
    error NoPendingRecovery();
    error RecoveryNotReady();
    error DelayTooShort();
    error TestChainOnly();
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

    constructor(string memory name_, string memory symbol_, uint256 supply, uint256 recoveryDelay_)
        ERC20(name_, symbol_)
        EIP712(name_, "1")
    {
        if (block.chainid != 11155111 && block.chainid != 31337) revert TestChainOnly();
        if (recoveryDelay_ < MIN_RECOVERY_DELAY) revert DelayTooShort();
        recoveryDelay = recoveryDelay_;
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

    /// The account's wallet key submits this (msg.sender must be the account), and deviceSig must be an
    /// EIP-712 Enroll signature from authenticator_ over the same roles. Both factors are required.
    /// guardian_ and backup_ may be address(0) (optional roles).
    function enroll(
        address authenticator_,
        address guardian_,
        address backup_,
        uint256 nonce,
        uint256 deadline,
        bytes calldata deviceSig
    ) external {
        address account = _msgSender();
        if (authenticatorOf[account] != address(0)) revert AlreadyEnrolled();
        if (authenticator_ == address(0)) revert InvalidAuthenticator();
        if (block.timestamp > deadline) revert Expired();
        if (nonce != nonces[account]) revert BadNonce();
        if (_collides(account, authenticator_, guardian_, backup_)) revert InvalidAuthenticator();
        if (guardian_ != address(0) && _collides(account, guardian_, authenticator_, backup_)) revert InvalidAuthenticator();
        if (backup_ != address(0) && _collides(account, backup_, authenticator_, guardian_)) revert InvalidAuthenticator();

        bytes32 structHash = keccak256(abi.encode(
            ENROLL_TYPEHASH, account, authenticator_, guardian_, backup_, nonce, deadline));
        _checkAuthenticatorSignature(authenticator_, _hashTypedDataV4(structHash), deviceSig);

        nonces[account] = nonce + 1;
        authenticatorOf[account] = authenticator_;
        guardianOf[account] = guardian_;
        backupOf[account] = backup_;
        delete pendingRecovery[account];
        vetoCount[account] = 0;
        emit Enrolled(account, authenticator_, guardian_, backup_);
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
    function _checkAuthenticatorSignature(address authenticator_, bytes32 digest, bytes calldata sig) internal view {
        if (authenticator_.code.length == 0) {
            if (digest.recover(sig) != authenticator_) revert BadSignature();
        } else {
            if (IERC1271(authenticator_).isValidSignature(digest, sig) != IERC1271.isValidSignature.selector) {
                revert BadSignature();
            }
        }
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
        _checkAuthenticatorSignature(auth, _hashTypedDataV4(structHash), sig);
        nonces[account] = nonce + 1;
    }
}
