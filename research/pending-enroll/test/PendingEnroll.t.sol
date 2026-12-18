// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {PendingEnrollToken} from "../src/PendingEnrollToken.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

/// Deterministic scenarios for the enrollment race. The "wallet key" is this contract (the account). A thief who
/// holds that key uses the thief's device; the owner holds the owner's device and the cancel key.
contract PendingEnrollTest {
    Vm internal constant vm = Vm(VM_ADDR);
    uint256 internal constant CK = 0xC0;
    uint256 internal constant OD = 0xD0;
    uint256 internal constant TD = 0xD1;
    uint256 internal constant DELAY = 3 days;
    address internal recipient = address(0xBEEF);

    PendingEnrollToken internal token;
    address internal ck;
    address internal od;
    address internal td;

    function setUp() public {
        ck = vm.addr(CK);
        od = vm.addr(OD);
        td = vm.addr(TD);
        token = new PendingEnrollToken("P", "P", 1_000e18, 2 days, ck, DELAY);
    }

    // ---------- signing helpers ----------

    function _dom() internal view returns (bytes32) {
        return keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes("P")), keccak256(bytes("1")), block.chainid, address(token)));
    }

    function _enrollSig(uint256 key, address dev, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        bytes32 sh = keccak256(abi.encode(token.ENROLL_TYPEHASH(), address(this), dev, address(0), address(0), nonce, dl));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        return abi.encodePacked(r, s, v);
    }

    function _transferSig(uint256 key, uint256 amount, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        bytes32 sh = keccak256(abi.encode(token.TRANSFER_TYPEHASH(), address(this), recipient, amount, nonce, dl));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        return abi.encodePacked(r, s, v);
    }

    /// The cancel key's co-signature over the same Enroll digest the device signed.
    function _cosig(uint256 key, address dev, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        return _enrollSig(key, dev, nonce, dl);
    }

    /// Thief (wallet key + thief device) starts a pending enrollment.
    function _thiefPends() internal returns (uint256 dl) {
        dl = block.timestamp + 1 days;
        uint256 n = token.nonces(address(this));
        token.enroll(td, address(0), address(0), n, dl, _enrollSig(TD, td, n, dl));
    }

    // ---------- scenarios ----------

    /// The race: the thief enrolls first. The device is pending, not active, so the thief cannot spend.
    function test_thiefEnrollmentIsPendingAndCannotSpend() public {
        _thiefPends();
        (address dev, , bool exists) = token.pendingOf(address(this));
        require(exists && dev == td, "thief enrollment not pending");
        require(token.authenticatorOf(address(this)) == address(0), "pending device became active immediately");
        uint256 dl = block.timestamp + 1 hours;
        try token.secureTransfer(address(this), recipient, 1e18, token.nonces(address(this)), dl,
            _transferSig(TD, 1e18, token.nonces(address(this)), dl)) {
            revert("a pending device spent");
        } catch {}
    }

    /// The cancel key vetoes the thief's pending enrollment. It is gone, and cannot be activated.
    function test_cancelKeyVetoesThiefEnrollment() public {
        _thiefPends();
        vm.prank(ck);
        token.cancelEnrollment(address(this));
        (, , bool exists) = token.pendingOf(address(this));
        require(!exists, "cancel did not clear the pending enrollment");
        vm.warp(block.timestamp + DELAY + 1);
        try token.activatePending(address(this)) {
            revert("a cancelled enrollment activated");
        } catch {}
    }

    /// The wallet key alone cannot cancel: it is not the cancel key.
    function test_walletKeyCannotCancel() public {
        _thiefPends();
        try token.cancelEnrollment(address(this)) {
            revert("the wallet key cancelled a pending enrollment");
        } catch {}
        (, , bool exists) = token.pendingOf(address(this));
        require(exists, "pending enrollment disappeared");
    }

    /// Activation is refused until the delay has passed, and allowed exactly at the boundary.
    function test_activationBoundary() public {
        uint256 t0 = block.timestamp;
        _thiefPends();
        vm.warp(t0 + DELAY - 1);
        try token.activatePending(address(this)) {
            revert("activated one second early");
        } catch {}
        vm.warp(t0 + DELAY);
        token.activatePending(address(this));
        require(token.authenticatorOf(address(this)) == td, "not activated at the boundary");
    }

    /// The honest limit of the design: if the owner never cancels, the thief wins after the delay.
    function test_ownerAbsentPastDelayLosesTheRace() public {
        uint256 t0 = block.timestamp;
        _thiefPends();
        vm.warp(t0 + DELAY);
        token.activatePending(address(this));
        require(token.authenticatorOf(address(this)) == td, "documented limit: thief activated when owner stayed silent");
    }

    /// The owner recovers the account: cancel key co-signs the owner's enrollment, which replaces the pending one.
    function test_ownerEnrollsWithCancelKeyCosignAndReplacesPending() public {
        _thiefPends();
        uint256 dl = block.timestamp + 1 hours;
        uint256 n = token.nonces(address(this));
        token.enrollWithCancelKey(od, address(0), address(0), n, dl,
            _enrollSig(OD, od, n, dl), _cosig(CK, od, n, dl));
        require(token.authenticatorOf(address(this)) == od, "owner not enrolled immediately");
        (, , bool exists) = token.pendingOf(address(this));
        require(!exists, "pending enrollment survived the owner's enrollment");
    }

    /// A co-signature from anyone other than the cancel key is refused.
    function test_wrongCosignatureRefused() public {
        uint256 dl = block.timestamp + 1 hours;
        uint256 n = token.nonces(address(this));
        try token.enrollWithCancelKey(od, address(0), address(0), n, dl,
            _enrollSig(OD, od, n, dl), _cosig(TD, od, n, dl)) {
            revert("a co-signature by the thief's device was accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == bytes4(keccak256("BadCancelSignature()")), "wrong refusal reason");
        }
    }

    /// The cancel key alone cannot enroll or spend: it is not the account, and it holds no device.
    function test_cancelKeyAloneCannotEnrollOrSpend() public {
        uint256 dl = block.timestamp + 1 hours;
        vm.prank(ck);
        try token.enroll(ck, address(0), address(0), 0, dl, _enrollSig(CK, ck, 0, dl)) {
            // It enrolls its own (empty) account, never this one. Check that this account is untouched.
        } catch {}
        require(token.authenticatorOf(address(this)) == address(0), "cancel key affected the owner's account");
        try token.secureTransfer(address(this), recipient, 1e18, 0, dl, _transferSig(CK, 1e18, 0, dl)) {
            revert("the cancel key spent");
        } catch {}
    }

    /// The thief keeps re-pending and the owner keeps cancelling: no activation ever happens.
    function test_repeatedThiefPendingsAreAllCancelled() public {
        for (uint256 i = 0; i < 20; i++) {
            _thiefPends();
            vm.prank(ck);
            token.cancelEnrollment(address(this));
            vm.warp(block.timestamp + DELAY + 1);
            try token.activatePending(address(this)) {
                revert("a cancelled enrollment activated in a loop");
            } catch {}
        }
        require(token.authenticatorOf(address(this)) == address(0), "activated during the loop");
    }

    /// After the owner disables 2FA, the thief can open a new pending enrollment. The cancel key vetoes it again.
    function test_disableThenThiefPendingIsCancelledAgain() public {
        uint256 dl = block.timestamp + 1 hours;
        uint256 n = token.nonces(address(this));
        token.enrollWithCancelKey(od, address(0), address(0), n, dl, _enrollSig(OD, od, n, dl), _cosig(CK, od, n, dl));
        uint256 dl2 = block.timestamp + 1 hours;
        uint256 n2 = token.nonces(address(this));
        bytes32 sh = keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), address(this), address(0), n2, dl2));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(OD, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        token.setAuthenticator(address(this), address(0), n2, dl2, abi.encodePacked(r, s, v));
        require(token.authenticatorOf(address(this)) == address(0), "disable failed");
        _thiefPends();
        vm.prank(ck);
        token.cancelEnrollment(address(this));
        (, , bool exists) = token.pendingOf(address(this));
        require(!exists, "re-pending not cancelled");
    }

    /// Limit by design: a cancel key that is also compromised lets the thief co-sign and enroll immediately.
    function test_compromisedCancelKeyEnrollsImmediately() public {
        uint256 dl = block.timestamp + 1 hours;
        uint256 n = token.nonces(address(this));
        token.enrollWithCancelKey(td, address(0), address(0), n, dl, _enrollSig(TD, td, n, dl), _cosig(CK, td, n, dl));
        require(token.authenticatorOf(address(this)) == td, "co-signed enrollment did not activate");
    }

    /// An account without a cancel key keeps the immediate enrollment of v6 (the race is open in that configuration).
    function test_accountWithoutCancelKeyIsImmediate() public {
        PendingEnrollToken t2 = new PendingEnrollToken("Q", "Q", 1e18, 2 days, address(0), 0);
        uint256 dl = block.timestamp + 1 hours;
        bytes32 sh = keccak256(abi.encode(t2.ENROLL_TYPEHASH(), address(this), td, address(0), address(0), uint256(0), dl));
        bytes32 dom = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes("Q")), keccak256(bytes("1")), block.chainid, address(t2)));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(TD, keccak256(abi.encodePacked("\x19\x01", dom, sh)));
        t2.enroll(td, address(0), address(0), 0, dl, abi.encodePacked(r, s, v));
        require(t2.authenticatorOf(address(this)) == td, "legacy enrollment was not immediate");
    }

    /// Constructor rules: the cancel key may not be the account, and the delay must be at least an hour.
    function test_constructorRules() public {
        try new PendingEnrollToken("X", "X", 1e18, 2 days, address(this), DELAY) {
            revert("cancel key equal to the deployer accepted");
        } catch {}
        try new PendingEnrollToken("X", "X", 1e18, 2 days, ck, 10 minutes) {
            revert("a 10-minute enrollment delay accepted");
        } catch {}
    }
}
