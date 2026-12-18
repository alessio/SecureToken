// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

/// Deterministic checks for the v5 lock and enrollment rules, one scenario per test.
contract EnrollmentTest {
    Vm internal constant vm = Vm(VM_ADDR);
    uint256 internal constant PK_DEV = 0xD0D0;
    uint256 internal constant PK_OTHER = 0xBAD1;
    uint256 internal constant PK_GUARD = 0x6A6A;
    uint256 internal constant PK_BACKUP = 0xB4B4;

    TwoFactorToken internal token;
    bytes32 internal domainSep;
    address internal dev;
    address internal guardianA;
    address internal backupA;
    address internal alice;
    address internal attacker;

    function setUp() public {
        token = new TwoFactorToken("TwoFactorToken", "T2F", 1_000_000e18, 2 days);
        domainSep = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256("TwoFactorToken"),
            keccak256("1"),
            block.chainid,
            address(token)
        ));
        dev = vm.addr(PK_DEV);
        guardianA = vm.addr(PK_GUARD);
        backupA = vm.addr(PK_BACKUP);
        alice = vm.addr(0xA11CE);
        attacker = vm.addr(0xEE);
    }

    // ---------- signing helpers ----------

    function _sign(uint256 pk, bytes32 structHash) internal view returns (bytes memory) {
        bytes32 digest = keccak256(abi.encodePacked("\x19\x01", domainSep, structHash));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, digest);
        return abi.encodePacked(r, s, v);
    }

    function _enrollSig(uint256 pk, address account, address a, address g, address b, uint256 nonce, uint256 dl)
        internal view returns (bytes memory)
    {
        return _sign(pk, keccak256(abi.encode(token.ENROLL_TYPEHASH(), account, a, g, b, nonce, dl)));
    }

    function _setAuthSig(uint256 pk, address account, address newAuth, uint256 nonce, uint256 dl)
        internal view returns (bytes memory)
    {
        return _sign(pk, keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), account, newAuth, nonce, dl)));
    }

    function _setGuardianSig(uint256 pk, address account, address g, uint256 nonce, uint256 dl)
        internal view returns (bytes memory)
    {
        return _sign(pk, keccak256(abi.encode(token.SET_GUARDIAN_TYPEHASH(), account, g, nonce, dl)));
    }

    function _transferSig(uint256 pk, address from, address to, uint256 amt, uint256 nonce, uint256 dl)
        internal view returns (bytes memory)
    {
        return _sign(pk, keccak256(abi.encode(token.TRANSFER_TYPEHASH(), from, to, amt, nonce, dl)));
    }

    function _enroll(uint256 nonce) internal {
        token.enroll(dev, guardianA, backupA, nonce, block.timestamp + 1 days,
            _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, nonce, block.timestamp + 1 days));
    }

    // ---------- lock ----------

    /// A new account holds tokens but cannot spend them, by any route.
    function test_newAccountIsLocked() public {
        try token.transfer(alice, 1) { revert("plain transfer succeeded"); } catch {}
        try token.transferFrom(address(this), alice, 1) { revert("transferFrom succeeded"); } catch {}
        try token.secureTransfer(address(this), alice, 1, 0, block.timestamp + 1, "") {
            revert("secureTransfer succeeded while Locked");
        } catch {}
        require(token.balanceOf(address(this)) == 1_000_000e18, "balance changed");
    }

    /// Locked accounts can still receive: the enrolled account pays a locked recipient.
    function test_lockedAccountCanReceive() public {
        _enroll(0);
        uint256 dl = block.timestamp + 1 hours;
        token.secureTransfer(address(this), alice, 100e18, 1, dl, _transferSig(PK_DEV, address(this), alice, 100e18, 1, dl));
        require(token.balanceOf(alice) == 100e18, "locked recipient did not receive");
        require(token.authenticatorOf(alice) == address(0), "recipient became enrolled without enrolling");
    }

    // ---------- enrollment ----------

    function test_enrollHappyPath() public {
        _enroll(0);
        require(token.authenticatorOf(address(this)) == dev, "authenticator not set");
        require(token.guardianOf(address(this)) == guardianA, "guardian not set");
        require(token.backupOf(address(this)) == backupA, "backup not set");
        require(token.nonces(address(this)) == 1, "enrollment did not consume its nonce");
        try token.transfer(alice, 1) { revert("plain transfer allowed after enrollment"); } catch {}
    }

    /// Anyone else submitting the same device signature cannot enroll the account.
    function test_enrollRejectsOtherSubmitter() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, 0, dl);
        vm.prank(attacker);
        try token.enroll(dev, guardianA, backupA, 0, dl, sig) { revert("another submitter enrolled the account"); } catch {}
        require(token.authenticatorOf(attacker) == address(0), "attacker enrolled");
    }

    function test_enrollRejectsWrongDeviceKey() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_OTHER, address(this), dev, guardianA, backupA, 0, dl);
        try token.enroll(dev, guardianA, backupA, 0, dl, sig) { revert("signature from another key accepted"); } catch {}
    }

    /// The device signed different roles than the ones submitted.
    function test_enrollRejectsChangedRoles() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, 0, dl);
        try token.enroll(dev, attacker, backupA, 0, dl, sig) { revert("changed guardian accepted"); } catch {}
    }

    function test_enrollRejectsExpired() public {
        uint256 dl = block.timestamp - 1;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, 0, dl);
        try token.enroll(dev, guardianA, backupA, 0, dl, sig) { revert("expired enrollment accepted"); } catch {}
    }

    function test_enrollRejectsRoleCollision() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, dev, backupA, 0, dl);
        try token.enroll(dev, dev, backupA, 0, dl, sig) { revert("guardian equal to authenticator accepted"); } catch {}
    }

    /// The account cannot be its own guardian (the check on the guardian slot, separate from the device slot).
    function test_enrollRejectsGuardianIsAccount() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, address(this), backupA, 0, dl);
        try token.enroll(dev, address(this), backupA, 0, dl, sig) { revert("account used as its own guardian"); } catch {}
    }

    /// The account cannot be its own backup.
    function test_enrollRejectsBackupIsAccount() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, guardianA, address(this), 0, dl);
        try token.enroll(dev, guardianA, address(this), 0, dl, sig) { revert("account used as its own backup"); } catch {}
    }

    function test_enrollRejectsAccountAsDevice() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), address(this), guardianA, backupA, 0, dl);
        try token.enroll(address(this), guardianA, backupA, 0, dl, sig) { revert("account used as its own authenticator"); } catch {}
    }

    function test_enrollRejectsSecondEnrollment() public {
        _enroll(0);
        uint256 dl = block.timestamp + 1 days;
        bytes memory sig = _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, 1, dl);
        try token.enroll(dev, guardianA, backupA, 1, dl, sig) { revert("already enrolled account enrolled again"); } catch {}
    }

    // ---------- disable, replay, re-enrollment ----------

    function test_disableReturnsToLocked() public {
        _enroll(0);
        uint256 dl = block.timestamp + 1 days;
        token.setAuthenticator(address(this), address(0), 1, dl, _setAuthSig(PK_DEV, address(this), address(0), 1, dl));
        require(token.authenticatorOf(address(this)) == address(0), "account not disabled");
        uint256 dl2 = block.timestamp + 1 hours;
        try token.secureTransfer(address(this), alice, 1, 2, dl2, _transferSig(PK_DEV, address(this), alice, 1, 2, dl2)) {
            revert("Locked account spent after disable");
        } catch {}
    }

    /// Once disabled, the old enrollment signature cannot be replayed to re-enroll.
    function test_oldEnrollmentCannotBeReplayed() public {
        uint256 dl = block.timestamp + 1 days;
        bytes memory oldSig = _enrollSig(PK_DEV, address(this), dev, guardianA, backupA, 0, dl);
        token.enroll(dev, guardianA, backupA, 0, dl, oldSig);
        token.setAuthenticator(address(this), address(0), 1, dl, _setAuthSig(PK_DEV, address(this), address(0), 1, dl));
        try token.enroll(dev, guardianA, backupA, 0, dl, oldSig) { revert("replayed enrollment accepted"); } catch {}
    }

    function test_reenrollAfterDisable() public {
        _enroll(0);
        uint256 dl = block.timestamp + 1 days;
        token.setAuthenticator(address(this), address(0), 1, dl, _setAuthSig(PK_DEV, address(this), address(0), 1, dl));
        uint256 dev2pk = 0xD2D2;
        address dev2 = vm.addr(dev2pk);
        bytes memory sig2 = _enrollSig(dev2pk, address(this), dev2, guardianA, address(0), 2, dl);
        token.enroll(dev2, guardianA, address(0), 2, dl, sig2);
        require(token.authenticatorOf(address(this)) == dev2, "re-enrollment failed");
        require(token.backupOf(address(this)) == address(0), "backup not replaced by re-enrollment");
    }

    // ---------- role changes need the device ----------

    function test_guardianChangeNeedsDeviceSignature() public {
        _enroll(0);
        uint256 dl = block.timestamp + 1 days;
        try token.setGuardian(address(this), attacker, 1, dl, _setGuardianSig(PK_OTHER, address(this), attacker, 1, dl)) {
            revert("guardian changed with a non-device signature");
        } catch {}
        token.setGuardian(address(this), attacker, 1, dl, _setGuardianSig(PK_DEV, address(this), attacker, 1, dl));
        require(token.guardianOf(address(this)) == attacker, "device-signed guardian change failed");
    }

    function test_lockedAccountCannotSetRoles() public {
        uint256 dl = block.timestamp + 1 days;
        try token.setGuardian(address(this), attacker, 0, dl, _setGuardianSig(PK_DEV, address(this), attacker, 0, dl)) {
            revert("role set on a Locked account");
        } catch {}
    }
}
