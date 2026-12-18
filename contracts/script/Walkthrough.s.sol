// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {Guards} from "./Guards.sol";
import {VM, ScriptLog} from "./ScriptVm.sol";

/// The flow guide's walkthrough, resumable (D1.3a, #67). Each run reads the chain and sends, in
/// order, every step that is due and possible now, one transaction per step. It stops at the recovery
/// wait; run it again later and it does what is due, never repeating a step.
///
/// The holder is the deployer (the broadcast sender, who holds the supply, R16). Every other actor is
/// a throwaway key derived from WALKTHROUGH_MNEMONIC, which this script never logs, returns, writes or
/// sends across an external call (`run` calls `advance` internally, never through `this.`). Forge
/// itself can: if every word is a BIP-39 word but the phrase is invalid (a word missing, two swapped,
/// or one mistyped into another listed word), `vm.deriveKey` fails and forge prints the whole phrase
/// at default verbosity, in plain text in both stdout (the failing call's trace) and stderr, and
/// hex-encoded in stderr. Such a log holds the mnemonic: delete it
/// and use a new throwaway mnemonic. Never memoized (CLAUDE.md section 4), and never run with --json, --debug or
/// --dump: forge's JSON trace holds the mnemonic and the derived keys.
contract Walkthrough {
    uint256 public constant TO_ALICE = 100e18; // holder -> Locked Alice
    uint256 public constant TO_CLARE = 40e18; // Alice -> unenrolled Clare
    uint256 public constant AFTER_RECOVERY = 1e18; // Alice -> holder, signed by the new device
    uint256 public constant SIG_TTL = 1 hours; // deadline = block.timestamp + SIG_TTL
    uint256 public constant MAX_TOPUP = 0.1 ether;
    uint256 private constant DEFAULT_TOPUP = 0.01 ether;

    struct Config {
        TwoFactorToken token;
        uint256 chainId;
        uint256 topUp;
        string stopAfter;
    }

    error UnknownStep(string id);
    error ActorCollision(uint256 index);
    error TopUpTooLarge(uint256 given, uint256 max);
    error HolderBalanceTooLow(uint256 needed, uint256 have);
    error UnexpectedState(string what);

    // Derivation indexes (path m/44'/60'/0'/0/<index>).
    uint32 private constant HOLDER_DEVICE = 0;
    uint32 private constant ALICE = 1;
    uint32 private constant ALICE_DEVICE = 2;
    uint32 private constant NEW_DEVICE = 3;
    uint32 private constant GUARDIAN = 4;
    uint32 private constant CLARE = 5;
    uint32 private constant CLARE_DEVICE = 6;
    uint256 private constant ACTORS = 7;

    /// Everything one run needs. The keys never leave memory.
    struct Run {
        TwoFactorToken token;
        address holder;
        uint256 topUp;
        string stopAfter;
        bytes32 domain; // the token's EIP-712 domain separator
        uint256[7] keys;
        address[7] who;
        string steps;
    }

    /// TOKEN_ADDRESS and TARGET_CHAIN_ID are required. WALKTHROUGH_GAS_TOPUP defaults to 0.01 ether and
    /// WALKTHROUGH_STOP_AFTER to "". envAddress and envUint name the variable when it is missing or bad.
    function configFromEnv() public view returns (Config memory) {
        return Config({
            token: TwoFactorToken(VM.envAddress("TOKEN_ADDRESS")),
            chainId: VM.envUint("TARGET_CHAIN_ID"),
            topUp: VM.envOr("WALKTHROUGH_GAS_TOPUP", DEFAULT_TOPUP),
            stopAfter: VM.envOr("WALKTHROUGH_STOP_AFTER", "")
        });
    }

    /// The deployer (msg.sender) is the holder; the mnemonic is read here and handed on internally.
    function run() external returns (string memory steps, string memory status, uint256 resumeAt) {
        Guards.checkSender(msg.sender);
        string memory mnemonic = VM.envString("WALKTHROUGH_MNEMONIC");
        return advance(configFromEnv(), mnemonic, msg.sender);
    }

    /// Does what is due. `status` is "complete", "waiting" (resumeAt = the pending executeAfter) or
    /// "stopped" (just sent stopAfter). `steps` lists the step ids sent, in broadcast order.
    function advance(Config memory c, string memory mnemonic, address holder)
        public
        returns (string memory steps, string memory status, uint256 resumeAt)
    {
        _checkConfig(c);
        Run memory r = _begin(c, mnemonic, holder);
        _preflight(r);

        if (_holderEnroll(r) || _holderToAlice(r) || _aliceEnroll(r) || _aliceToClare(r) || _clareEnroll(r)
            || _clareSpendsAll(r) || _recoveryPropose(r) || _recoveryVeto(r) || _recoveryRepropose(r)) {
            return (r.steps, "stopped", 0);
        }
        resumeAt = _waitUntil(r);
        if (resumeAt != 0) return (r.steps, "waiting", resumeAt);
        if (_recoveryExecute(r) || _aliceSpendsNewDevice(r)) return (r.steps, "stopped", 0);
        return (r.steps, "complete", 0);
    }

    // ---------- checks before anything is sent ----------

    function _stepIds() private pure returns (string[11] memory) {
        return [
            "holder-enroll", "holder-to-alice", "alice-enroll", "alice-to-clare", "clare-enroll",
            "clare-spends-all", "recovery-propose", "recovery-veto", "recovery-repropose",
            "recovery-execute", "alice-spends-new-device"
        ];
    }

    /// The first failure wins: chain, top-up, stopAfter.
    function _checkConfig(Config memory c) private view {
        Guards.checkChain(c.chainId, block.chainid);
        if (c.topUp > MAX_TOPUP) revert TopUpTooLarge(c.topUp, MAX_TOPUP);
        if (bytes(c.stopAfter).length == 0) return;
        string[11] memory ids = _stepIds();
        for (uint256 i = 0; i < ids.length; i++) {
            if (_same(ids[i], c.stopAfter)) return;
        }
        revert UnknownStep(c.stopAfter);
    }

    /// Derives the actors and checks that the seven and the holder are pairwise distinct.
    function _begin(Config memory c, string memory mnemonic, address holder) private view returns (Run memory r) {
        r.token = c.token;
        r.holder = holder;
        r.topUp = c.topUp;
        r.stopAfter = c.stopAfter;
        for (uint256 i = 0; i < ACTORS; i++) {
            r.keys[i] = VM.deriveKey(mnemonic, uint32(i));
            r.who[i] = VM.addr(r.keys[i]);
            if (r.who[i] == holder) revert ActorCollision(i);
            for (uint256 j = 0; j < i; j++) {
                if (r.who[i] == r.who[j]) revert ActorCollision(i);
            }
        }
        (, string memory name, string memory version, uint256 chainId, address verifying,,) = c.token.eip712Domain();
        r.domain = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes(name)), keccak256(bytes(version)), chainId, verifying
        ));
    }

    /// Reverts, before anything is sent, on a state this script did not make and cannot continue from.
    function _preflight(Run memory r) private view {
        TwoFactorToken t = r.token;
        address alice = r.who[ALICE];
        address holderAuth = t.authenticatorOf(r.holder);
        if (holderAuth != address(0) && holderAuth != r.who[HOLDER_DEVICE]) revert UnexpectedState("holder-device");
        if (holderAuth == address(0) && t.nonces(r.holder) > 0) revert UnexpectedState("holder-disabled");

        if (t.nonces(r.holder) < 2) {
            // step 2 is due: Alice must be Locked and the holder must be able to pay her
            if (t.authenticatorOf(alice) != address(0)) revert UnexpectedState("alice-not-locked");
            uint256 have = t.balanceOf(r.holder);
            if (have < TO_ALICE) revert HolderBalanceTooLow(TO_ALICE, have);
        }
        if (t.nonces(alice) < 2 && t.authenticatorOf(r.who[CLARE]) != address(0)) {
            revert UnexpectedState("clare-not-locked"); // step 4 is due: Clare must be Locked
        }
        address aliceAuth = t.authenticatorOf(alice);
        if (aliceAuth != address(0)) {
            if (t.guardianOf(alice) != r.who[GUARDIAN]) revert UnexpectedState("alice-guardian");
            if (aliceAuth != r.who[ALICE_DEVICE] && aliceAuth != r.who[NEW_DEVICE]) revert UnexpectedState("alice-device");
        }
        (address target,) = t.pendingRecovery(alice);
        if (target != address(0) && target != r.who[NEW_DEVICE]) revert UnexpectedState("recovery-target");
        if (aliceAuth != r.who[NEW_DEVICE] && t.vetoCount(alice) > 1) revert UnexpectedState("recovery-state");
    }

    // ---------- the steps: each is "done when ..." (skip) or one transaction, then true if it was stopAfter ----------

    function _holderEnroll(Run memory r) private returns (bool) {
        if (r.token.authenticatorOf(r.holder) == r.who[HOLDER_DEVICE]) return false;
        uint256 n = r.token.nonces(r.holder);
        uint256 deadline = block.timestamp + SIG_TTL;
        bytes memory sig = _enrollSig(r, r.holder, HOLDER_DEVICE, address(0), n, deadline);
        VM.startBroadcast(r.holder);
        r.token.enroll(r.who[HOLDER_DEVICE], address(0), address(0), n, deadline, sig);
        VM.stopBroadcast();
        return _sent(r, "holder-enroll");
    }

    function _holderToAlice(Run memory r) private returns (bool) {
        if (r.token.nonces(r.holder) >= 2) return false;
        _relayTransfer(r, r.holder, HOLDER_DEVICE, r.who[ALICE], TO_ALICE);
        return _sent(r, "holder-to-alice");
    }

    function _aliceEnroll(Run memory r) private returns (bool) {
        if (r.token.authenticatorOf(r.who[ALICE]) != address(0)) return false;
        _fund(r, r.who[ALICE], "fund-alice");
        uint256 deadline = block.timestamp + SIG_TTL;
        bytes memory sig = _enrollSig(r, r.who[ALICE], ALICE_DEVICE, r.who[GUARDIAN], 0, deadline);
        VM.startBroadcast(r.keys[ALICE]);
        r.token.enroll(r.who[ALICE_DEVICE], r.who[GUARDIAN], address(0), 0, deadline, sig);
        VM.stopBroadcast();
        return _sent(r, "alice-enroll");
    }

    function _aliceToClare(Run memory r) private returns (bool) {
        if (r.token.nonces(r.who[ALICE]) >= 2) return false;
        _relayTransfer(r, r.who[ALICE], ALICE_DEVICE, r.who[CLARE], TO_CLARE);
        return _sent(r, "alice-to-clare");
    }

    function _clareEnroll(Run memory r) private returns (bool) {
        if (r.token.authenticatorOf(r.who[CLARE]) != address(0)) return false;
        _fund(r, r.who[CLARE], "fund-clare");
        uint256 deadline = block.timestamp + SIG_TTL;
        bytes memory sig = _enrollSig(r, r.who[CLARE], CLARE_DEVICE, address(0), 0, deadline);
        VM.startBroadcast(r.keys[CLARE]);
        r.token.enroll(r.who[CLARE_DEVICE], address(0), address(0), 0, deadline, sig);
        VM.stopBroadcast();
        return _sent(r, "clare-enroll");
    }

    function _clareSpendsAll(Run memory r) private returns (bool) {
        if (r.token.nonces(r.who[CLARE]) >= 2) return false;
        _relayTransfer(r, r.who[CLARE], CLARE_DEVICE, r.who[ALICE], r.token.balanceOf(r.who[CLARE]));
        return _sent(r, "clare-spends-all");
    }

    /// Alice's recovery state: "on the new device" is read first, because execution resets vetoCount to 0.
    function _onNewDevice(Run memory r) private view returns (bool) {
        return r.token.authenticatorOf(r.who[ALICE]) == r.who[NEW_DEVICE];
    }

    function _pending(Run memory r) private view returns (bool) {
        (address target,) = r.token.pendingRecovery(r.who[ALICE]);
        return target != address(0);
    }

    function _guardianProposes(Run memory r) private {
        _fund(r, r.who[GUARDIAN], "fund-guardian");
        VM.startBroadcast(r.keys[GUARDIAN]);
        r.token.proposeRecovery(r.who[ALICE], r.who[NEW_DEVICE]);
        VM.stopBroadcast();
    }

    /// Runs only with no recovery pending, vetoCount 0 and Alice on her first device.
    function _recoveryPropose(Run memory r) private returns (bool) {
        if (_onNewDevice(r) || _pending(r) || r.token.vetoCount(r.who[ALICE]) != 0) return false;
        _guardianProposes(r);
        return _sent(r, "recovery-propose");
    }

    /// Runs only with a recovery pending and vetoCount 0: Alice's wallet key deletes it.
    function _recoveryVeto(Run memory r) private returns (bool) {
        if (_onNewDevice(r) || !_pending(r) || r.token.vetoCount(r.who[ALICE]) != 0) return false;
        _fund(r, r.who[ALICE], "fund-alice");
        VM.startBroadcast(r.keys[ALICE]);
        r.token.cancelRecovery(r.who[ALICE]);
        VM.stopBroadcast();
        return _sent(r, "recovery-veto");
    }

    /// Runs only after the veto, with nothing pending: the wait is now 2 x recoveryDelay. (vetoCount is
    /// 1 here: with 0 the propose step ran first, and 2 or more is refused by the preflight.)
    function _recoveryRepropose(Run memory r) private returns (bool) {
        if (_onNewDevice(r) || _pending(r) || r.token.vetoCount(r.who[ALICE]) != 1) return false;
        _guardianProposes(r);
        return _sent(r, "recovery-repropose");
    }

    /// The pending executeAfter while it is still in the future, else 0 (nothing pending reads as 0).
    function _waitUntil(Run memory r) private view returns (uint256 resumeAt) {
        (, uint64 executeAfter) = r.token.pendingRecovery(r.who[ALICE]);
        if (block.timestamp >= executeAfter) return 0;
        resumeAt = executeAfter;
        ScriptLog.log(string.concat(
            "resume after ", _dec(resumeAt), " (", _dec(resumeAt - block.timestamp), " s from now)"));
    }

    function _recoveryExecute(Run memory r) private returns (bool) {
        if (_onNewDevice(r)) return false;
        VM.startBroadcast(r.holder);
        r.token.executeRecovery(r.who[ALICE]);
        VM.stopBroadcast();
        return _sent(r, "recovery-execute");
    }

    function _aliceSpendsNewDevice(Run memory r) private returns (bool) {
        if (r.token.nonces(r.who[ALICE]) >= 3) return false;
        _relayTransfer(r, r.who[ALICE], NEW_DEVICE, r.holder, AFTER_RECOVERY);
        return _sent(r, "alice-spends-new-device");
    }

    // ---------- transactions and signatures ----------

    /// Records the step; true when it is the one to stop after.
    function _sent(Run memory r, string memory id) private pure returns (bool) {
        r.steps = bytes(r.steps).length == 0 ? id : string.concat(r.steps, " ", id);
        return _same(id, r.stopAfter);
    }

    /// If `who`'s balance is below topUp / 2, the holder sends the difference to topUp. Never stops the run.
    function _fund(Run memory r, address who, string memory id) private {
        uint256 balance = who.balance;
        if (balance >= r.topUp / 2) return;
        VM.startBroadcast(r.holder);
        (bool ok,) = who.call{value: r.topUp - balance}("");
        VM.stopBroadcast();
        if (!ok) revert UnexpectedState("fund-failed");
        _sent(r, id);
    }

    /// The holder relays a secureTransfer signed by `from`'s device (the device keys never pay gas).
    function _relayTransfer(Run memory r, address from, uint32 deviceIndex, address to, uint256 amount) private {
        uint256 n = r.token.nonces(from);
        uint256 deadline = block.timestamp + SIG_TTL;
        bytes32 structHash = keccak256(abi.encode(r.token.TRANSFER_TYPEHASH(), from, to, amount, n, deadline));
        bytes memory sig = _sign(r, r.keys[deviceIndex], structHash);
        VM.startBroadcast(r.holder);
        r.token.secureTransfer(from, to, amount, n, deadline, sig);
        VM.stopBroadcast();
    }

    function _enrollSig(Run memory r, address account, uint32 deviceIndex, address guardian, uint256 n, uint256 deadline)
        private
        view
        returns (bytes memory)
    {
        bytes32 structHash = keccak256(abi.encode(
            r.token.ENROLL_TYPEHASH(), account, r.who[deviceIndex], guardian, address(0), n, deadline));
        return _sign(r, r.keys[deviceIndex], structHash);
    }

    /// An EIP-712 signature over the token's domain, encoded r, s, v.
    function _sign(Run memory r, uint256 key, bytes32 structHash) private pure returns (bytes memory) {
        (uint8 v, bytes32 rr, bytes32 s) = VM.sign(key, keccak256(abi.encodePacked("\x19\x01", r.domain, structHash)));
        return abi.encodePacked(rr, s, v);
    }

    // ---------- small helpers ----------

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
}
