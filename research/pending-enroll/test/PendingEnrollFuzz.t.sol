// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {PendingEnrollToken} from "../src/PendingEnrollToken.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

/// Stateful fuzzer for the enrollment race. The handler is the account; its wallet key may be held by a thief.
/// Each action predicts the outcome from the pre-state. A ghost flag is set when the contract disagrees with
/// the design. Invariants require every flag to stay false.
contract PendingEnrollHandler {
    Vm internal constant vm = Vm(VM_ADDR);
    uint256 internal constant CK = 0xC0;   // cancel key (owner's cold key or watchtower)
    uint256 internal constant OD = 0xD0;   // owner's device
    uint256 internal constant TD = 0xD1;   // thief's device
    uint256 internal constant ATT = 0xBAD; // stranger
    uint256 internal constant DELAY = 3 days;

    PendingEnrollToken public immutable token;
    address public immutable ck;
    address public immutable od;
    address public immutable td;
    address public immutable att;
    address public immutable self_;
    address public constant recipient = address(0xBEEF);

    // ghosts: any true value is a violation
    bool public activatedBeforeDelay;
    bool public immediateWithoutCosign;
    bool public cancelByOtherThanCancelKey;
    bool public spendByInactiveOrForged;
    bool public cosignWithoutCancelKey;
    bool public cancelDidNotRemovePending;

    // counters for coverage (not safety)
    uint256 public pendings;
    uint256 public cancels;
    uint256 public activations;
    uint256 public cosignActivations;
    uint256 public spends;
    uint256 public disables;
    uint256 public thiefWins;     // activations of the thief's device after the delay with no cancel (documented limit)
    uint256 public consumed;      // nonces consumed by successful enrollments, spends and disables
    bytes4 public lastCosignRevert;
    uint256 public enrollCalls;
    uint256 public mode0Calls;
    uint256 public mode1Calls;
    uint256 public cosignReverts;

    constructor() {
        self_ = address(this);
        ck = vm.addr(CK);
        od = vm.addr(OD);
        td = vm.addr(TD);
        att = vm.addr(ATT);
        token = new PendingEnrollToken("P", "P", 1_000_000e18, 2 days, ck, DELAY);
    }

    // ---------- signing ----------

    function _dom() internal view returns (bytes32) {
        return keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes("P")), keccak256(bytes("1")), block.chainid, address(token)));
    }

    function _keyOf(address a) internal view returns (uint256) {
        if (a == od) return OD;
        if (a == td) return TD;
        if (a == att) return ATT;
        return CK;
    }

    function _signEnroll(uint256 key, address dev, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        bytes32 sh = keccak256(abi.encode(token.ENROLL_TYPEHASH(), self_, dev, address(0), address(0), nonce, dl));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        return abi.encodePacked(r, s, v);
    }

    function _signTransfer(uint256 key, uint256 amount, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        bytes32 sh = keccak256(abi.encode(token.TRANSFER_TYPEHASH(), self_, recipient, amount, nonce, dl));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        return abi.encodePacked(r, s, v);
    }

    function _signSetAuth(uint256 key, address newAuth, uint256 nonce, uint256 dl) internal returns (bytes memory) {
        bytes32 sh = keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), self_, newAuth, nonce, dl));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _dom(), sh)));
        return abi.encodePacked(r, s, v);
    }

    // ---------- actions ----------

    function _pendingExists() internal view returns (bool exists) {
        (, , exists) = token.pendingOf(self_);
    }

    /// The wallet key submits an enrollment. Device, cosign mode, nonce and deadline are chosen by the seed.
    /// cosignMode 0: no cosign (must become pending, never active). 1: correct cancel-key cosign. 2: wrong signer.
    function enrollAttempt(uint256 seed) external {
        address dev = (seed & 1) == 0 ? od : td;
        uint8 cosignMode = uint8((seed >> 1) % 3);
        enrollCalls += 1;
        if (cosignMode == 0) mode0Calls += 1;
        if (cosignMode == 1) mode1Calls += 1;
        bool nonceOk = (seed >> 4) % 5 != 0;
        bool expired = (seed >> 7) % 7 == 0;
        uint256 nonce = nonceOk ? token.nonces(self_) : token.nonces(self_) + 1;
        uint256 dl = expired ? block.timestamp - 1 : block.timestamp + 2 hours;
        bytes memory devSig = _signEnroll(_keyOf(dev), dev, nonce, dl);

        if (cosignMode == 0) {
            try token.enroll(dev, address(0), address(0), nonce, dl, devSig) {
                pendings += 1;
                consumed += 1;
                // Without a cancel-key cosign the enrollment must be pending, and must not be active.
                if (token.authenticatorOf(self_) != address(0) || !_pendingExists()) immediateWithoutCosign = true;
            } catch {}
        } else {
            address signer = cosignMode == 1 ? ck : (dev == od ? td : od);
            bytes memory cosig = _signEnroll(_keyOf(signer), dev, nonce, dl);
            try token.enrollWithCancelKey(dev, address(0), address(0), nonce, dl, devSig, cosig) {
                consumed += 1;
                cosignActivations += 1;
                // Only a cancel-key cosign may succeed, and it must activate the signed device at once.
                if (cosignMode == 2 || token.authenticatorOf(self_) != dev || _pendingExists()) {
                    cosignWithoutCancelKey = true;
                }
            } catch (bytes memory reason) {
                cosignReverts += 1;
                if (reason.length >= 4) lastCosignRevert = bytes4(reason);
            }
        }
    }

    /// Someone calls cancelEnrollment. Only the cancel key may succeed.
    function cancelAttempt(uint256 seed) external {
        uint8 who = uint8(seed % 3);   // 0 cancel key, 1 wallet key (this handler), 2 stranger
        if (who == 0) {
            vm.prank(ck);
            try token.cancelEnrollment(self_) {
                cancels += 1;
                if (_pendingExists()) cancelDidNotRemovePending = true;
            } catch {}
        } else if (who == 1) {
            try token.cancelEnrollment(self_) {
                cancelByOtherThanCancelKey = true;
            } catch {}
        } else {
            vm.prank(att);
            try token.cancelEnrollment(self_) {
                cancelByOtherThanCancelKey = true;
            } catch {}
        }
    }

    /// A stranger tries to activate the pending enrollment. Must fail before the delay or after a cancel.
    function activateAttempt() external {
        (address dev, uint64 activeAt, bool exists) = token.pendingOf(self_);
        vm.prank(att);
        try token.activatePending(self_) {
            activations += 1;
            if (!exists || block.timestamp < activeAt) activatedBeforeDelay = true;
            if (dev == td) thiefWins += 1;
        } catch {}
    }

    /// Spend attempt with a chosen signer. Must succeed only when that signer is the active authenticator.
    function spendAttempt(uint256 seed) external {
        address signer = uint8(seed % 3) == 0 ? od : (uint8(seed % 3) == 1 ? td : att);
        uint256 amount = (seed >> 8) % 5e18 + 1;
        uint256 nonce = token.nonces(self_);
        uint256 dl = block.timestamp + 1 hours;
        address active = token.authenticatorOf(self_);
        bool expected = active != address(0) && active == signer;
        bytes memory sig = _signTransfer(_keyOf(signer), amount, nonce, dl);
        try token.secureTransfer(self_, recipient, amount, nonce, dl, sig) {
            spends += 1;
            consumed += 1;
            if (!expected) spendByInactiveOrForged = true;
        } catch {}
    }

    /// The active device disables 2FA (setAuthenticator to zero, signed by the active device).
    function disableAttempt() external {
        address active = token.authenticatorOf(self_);
        if (active == address(0)) return;
        uint256 nonce = token.nonces(self_);
        uint256 dl = block.timestamp + 1 hours;
        bytes memory sig = _signSetAuth(_keyOf(active), address(0), nonce, dl);
        try token.setAuthenticator(self_, address(0), nonce, dl, sig) {
            disables += 1;
            consumed += 1;
        } catch {}
    }

    function warp(uint32 s) external {
        vm.warp(block.timestamp + (uint256(s) % 4 days) + 1);
    }

    // ---------- views for the invariants ----------

    function accountNonce() external view returns (uint256) { return token.nonces(self_); }
    function enrolledNow() external view returns (bool) { return token.authenticatorOf(self_) != address(0); }
}

contract PendingEnrollFuzzTest {
    PendingEnrollHandler internal handler;
    PendingEnrollToken internal token;

    function setUp() public {
        handler = new PendingEnrollHandler();
        token = handler.token();
    }

    function targetContracts() public view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(handler);
    }

    event Coverage(string name, uint256 value);

    /// Coverage: a random run must reach pendings, cancels, activations, cosign activations, spends and disables.
    function test_fuzzCoverageReport() public {
        uint256 seed = 11;
        for (uint256 i = 0; i < 2000; i++) {
            seed = uint256(keccak256(abi.encode(seed, i)));
            // The action is chosen from a hash of the seed, not its low bits: the handler reads those bits too,
            // and choosing the action from them correlates the two (a seed that picks action 0 always picks mode 0).
            uint8 sel = uint8(uint256(keccak256(abi.encode(seed, "sel"))) % 6);
            if (sel == 0) handler.enrollAttempt(seed);
            else if (sel == 1) handler.cancelAttempt(seed);
            else if (sel == 2) handler.activateAttempt();
            else if (sel == 3) handler.spendAttempt(seed);
            else if (sel == 4) handler.disableAttempt();
            else handler.warp(uint32(uint256(keccak256(abi.encode(seed, "w"))) % 1 days));
        }
        emit Coverage("pendings", handler.pendings());
        emit Coverage("cancels", handler.cancels());
        emit Coverage("activations", handler.activations());
        emit Coverage("thiefWins", handler.thiefWins());
        emit Coverage("cosignActivations", handler.cosignActivations());
        emit Coverage("spends", handler.spends());
        emit Coverage("disables", handler.disables());
        require(handler.pendings() > 20 && handler.cancels() > 5 && handler.spends() > 5 && handler.cosignActivations() > 5, "fuzzer did not reach the states");
    }

    function invariant_noActivationBeforeDelayOrAfterCancel() public view {
        require(!handler.activatedBeforeDelay(), "a pending enrollment activated before its delay or after a cancel");
    }

    function invariant_noImmediateEnrollmentWithoutCosign() public view {
        require(!handler.immediateWithoutCosign(), "an enrollment activated immediately without the cancel key");
    }

    function invariant_onlyCancelKeyCancels() public view {
        require(!handler.cancelByOtherThanCancelKey(), "a non-cancel-key caller cancelled a pending enrollment");
    }

    function invariant_cancelRemovesPending() public view {
        require(!handler.cancelDidNotRemovePending(), "a successful cancel left a pending enrollment behind");
    }

    function invariant_noSpendByInactiveOrForgedDevice() public view {
        require(!handler.spendByInactiveOrForged(), "a transfer executed from an inactive or forged authenticator");
    }

    function invariant_cosignOnlyWithCancelKeySignature() public view {
        require(!handler.cosignWithoutCancelKey(), "a co-signed enrollment was accepted without the cancel key");
    }

    function invariant_pendingImpliesNotEnrolled() public view {
        (, , bool exists) = token.pendingOf(handler.self_());
        if (exists) require(token.authenticatorOf(handler.self_()) == address(0), "pending and enrolled at once");
    }

    function invariant_nonceCountsSuccesses() public view {
        require(handler.accountNonce() == handler.consumed(), "nonce differs from the number of consuming successes");
    }

    function invariant_supplyConserved() public view {
        require(token.totalSupply() == 1_000_000e18, "supply changed");
    }
}
