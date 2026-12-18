// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {Guards} from "./Guards.sol";
import {VM, ScriptLog} from "./ScriptVm.sol";

/// The revert cases of the exit criteria, checked against a deployed token's real state as calls that
/// are only simulated (D1.3b, #71). Each check pranks a sender, makes a low-level call that must revert
/// with one exact error, and prints the call so that the owner can repeat it with `cast call`. The
/// script sends nothing and never starts a broadcast, so it needs no signer and writes no
/// run-latest.json.
///
/// The actors are D1.3a's (same mnemonic, same indices). This script never logs, returns, writes or
/// sends across an external call the mnemonic (`run` calls `checkAll` internally, never through
/// `this.`). Forge itself can: if every word is a BIP-39 word but the phrase is invalid (a word
/// missing, two swapped, or one mistyped into another listed word), `vm.deriveKey` fails and forge
/// prints the whole phrase at default verbosity, in plain text in both stdout (the failing call's trace)
/// and stderr, and hex-encoded in stderr. Such a log holds
/// the mnemonic: delete it, use a new throwaway mnemonic, and do not `tee` a run until the mnemonic
/// is known to be valid. The logged calldata holds only public values and signatures by
/// throwaway testnet keys over test transfers that cannot succeed. Never memoized (CLAUDE.md section
/// 4), and never run with --json (--format-json), --debug, --dump or --decode-internal: forge's JSON
/// trace holds the mnemonic and keys, and --decode-internal prints internal calls such as
/// checkAll(token, mnemonic, holder).
contract Checks {
    /// An address that never enrolls: the sender of every check that needs a Locked caller.
    address public constant LOCKED_PROBE = address(uint160(uint256(keccak256("TwoFactorToken.checks.locked"))));
    uint256 public constant SIG_TTL = 1 hours; // deadline = block.timestamp + SIG_TTL, unless stated

    struct Result {
        string passed; // the ids of the checks that held, space separated, in table order
        string skipped; // the ids whose condition did not hold
        uint256 blockNumber;
    }

    /// The call succeeded (`returned` is its return data) or reverted with other data than `expected`.
    error CheckFailed(string id, bytes4 expected, bytes returned);

    // Derivation indexes, the same as D1.3a (path m/44'/60'/0'/0/<index>).
    uint32 private constant HOLDER_DEVICE = 0;
    uint32 private constant ALICE = 1;
    uint32 private constant ALICE_DEVICE = 2;
    uint32 private constant NEW_DEVICE = 3;
    uint32 private constant GUARDIAN = 4;
    uint256 private constant ACTORS = 5;

    /// Everything one run needs. The two device keys never leave memory.
    struct Ctx {
        TwoFactorToken token;
        address holder;
        bytes32 domain; // the token's EIP-712 domain separator
        uint256 holderDeviceKey;
        uint256 aliceDeviceKey;
        address[5] who;
    }

    /// TOKEN_ADDRESS, TARGET_CHAIN_ID, WALKTHROUGH_MNEMONIC and HOLDER_ADDRESS (the deployer's address,
    /// not msg.sender: this script needs no signer) are required; each is named when missing or bad.
    function run() external returns (string memory passed, string memory skipped, uint256 blockNumber) {
        TwoFactorToken token = TwoFactorToken(VM.envAddress("TOKEN_ADDRESS"));
        Guards.checkChain(VM.envUint("TARGET_CHAIN_ID"), block.chainid);
        string memory mnemonic = VM.envString("WALKTHROUGH_MNEMONIC");
        address holder = VM.envAddress("HOLDER_ADDRESS");
        Result memory r = checkAll(token, mnemonic, holder);
        return (r.passed, r.skipped, r.blockNumber);
    }

    /// Runs every check whose condition holds against `token` as it stands now, logging one line for
    /// each that passes. Reverts with CheckFailed on the first that does not.
    function checkAll(TwoFactorToken token, string memory mnemonic, address holder) public returns (Result memory r) {
        Ctx memory x = _begin(token, mnemonic, holder);
        r.blockNumber = block.number;
        _lockedTransfer(x, r);
        _twoFactorRequired(x, r);
        _replay(x, r);
        _expired(x, r);
        _collisionEnroll(x, r);
        _collisionRecovery(x, r);
        _earlyExecute(x, r);
        _revokedDevice(x, r);
    }

    // ---------- the checks, in the order of the table in spec #71 ----------

    /// R2. Always: a Locked sender cannot use plain transfer.
    function _lockedTransfer(Ctx memory x, Result memory r) private {
        _attempt(
            x, r, "locked-transfer", "Locked", TwoFactorToken.Locked.selector, LOCKED_PROBE,
            abi.encodeCall(x.token.transfer, (x.holder, 1))
        );
    }

    /// R2. When the holder is enrolled: plain transfer reverts with TwoFactorRequired.
    function _twoFactorRequired(Ctx memory x, Result memory r) private {
        if (x.token.authenticatorOf(x.holder) == address(0)) return _skip(r, "two-factor-required");
        _attempt(
            x, r, "two-factor-required", "TwoFactorRequired", TwoFactorToken.TwoFactorRequired.selector, x.holder,
            abi.encodeCall(x.token.transfer, (x.who[ALICE], 1))
        );
    }

    /// R6. When the holder is on its device and has used a nonce: a correctly signed transfer over a
    /// consumed nonce reverts with BadNonce. (Repeating a mined transaction byte for byte would fail
    /// with Expired, which _authorize checks first.)
    function _replay(Ctx memory x, Result memory r) private {
        uint256 n = x.token.nonces(x.holder);
        if (!_holderOnItsDevice(x) || n == 0) return _skip(r, "replay");
        uint256 deadline = block.timestamp + SIG_TTL;
        _attempt(
            x, r, "replay", "BadNonce", TwoFactorToken.BadNonce.selector, LOCKED_PROBE,
            _transferCall(x, x.holderDeviceKey, x.holder, x.who[ALICE], n - 1, deadline)
        );
    }

    /// R6. When the holder is on its device: a transfer whose deadline has passed reverts with Expired.
    function _expired(Ctx memory x, Result memory r) private {
        if (!_holderOnItsDevice(x)) return _skip(r, "expired");
        _attempt(
            x, r, "expired", "Expired", TwoFactorToken.Expired.selector, LOCKED_PROBE,
            _transferCall(x, x.holderDeviceKey, x.holder, x.who[ALICE], x.token.nonces(x.holder), block.timestamp - 1)
        );
    }

    /// R4. Always: enrolling an account as its own device reverts with InvalidAuthenticator.
    function _collisionEnroll(Ctx memory x, Result memory r) private {
        _attempt(
            x, r, "collision-enroll", "InvalidAuthenticator", TwoFactorToken.InvalidAuthenticator.selector,
            LOCKED_PROBE,
            abi.encodeCall(x.token.enroll, (LOCKED_PROBE, address(0), address(0), 0, block.timestamp + SIG_TTL, ""))
        );
    }

    /// R10. When Alice is enrolled with the guardian: the guardian cannot propose itself as her device.
    function _collisionRecovery(Ctx memory x, Result memory r) private {
        address alice = x.who[ALICE];
        address guardian = x.who[GUARDIAN];
        if (x.token.authenticatorOf(alice) == address(0) || x.token.guardianOf(alice) != guardian) {
            return _skip(r, "collision-recovery");
        }
        _attempt(
            x, r, "collision-recovery", "InvalidAuthenticator", TwoFactorToken.InvalidAuthenticator.selector, guardian,
            abi.encodeCall(x.token.proposeRecovery, (alice, guardian))
        );
    }

    /// R12, R14. While a recovery is pending on Alice and its wait is not over: anyone's execute reverts
    /// with RecoveryNotReady.
    function _earlyExecute(Ctx memory x, Result memory r) private {
        (address target, uint64 executeAfter) = x.token.pendingRecovery(x.who[ALICE]);
        if (target == address(0) || block.timestamp >= executeAfter) return _skip(r, "early-execute");
        _attempt(
            x, r, "early-execute", "RecoveryNotReady", TwoFactorToken.RecoveryNotReady.selector, LOCKED_PROBE,
            abi.encodeCall(x.token.executeRecovery, (x.who[ALICE]))
        );
    }

    /// R7, R14. When Alice is on her new device: her first device's signature reverts with BadSignature.
    function _revokedDevice(Ctx memory x, Result memory r) private {
        address alice = x.who[ALICE];
        if (x.token.authenticatorOf(alice) != x.who[NEW_DEVICE]) return _skip(r, "revoked-device");
        _attempt(
            x, r, "revoked-device", "BadSignature", TwoFactorToken.BadSignature.selector, LOCKED_PROBE,
            _transferCall(x, x.aliceDeviceKey, alice, x.holder, x.token.nonces(alice), block.timestamp + SIG_TTL)
        );
    }

    // ---------- running a check ----------

    /// Calls the token from `from` (a prank, so nothing is sent) with `data`, which must revert with
    /// exactly `expected`. A pass is logged through `_pass`.
    function _attempt(
        Ctx memory x,
        Result memory r,
        string memory id,
        string memory errorName,
        bytes4 expected,
        address from,
        bytes memory data
    ) private {
        VM.prank(from);
        (bool ok, bytes memory returned) = address(x.token).call(data);
        if (ok || keccak256(returned) != keccak256(abi.encodeWithSelector(expected))) {
            revert CheckFailed(id, expected, returned);
        }
        _pass(id, errorName, from, address(x.token), data);
        r.passed = _append(r.passed, id);
    }

    function _skip(Result memory r, string memory id) private pure {
        r.skipped = _append(r.skipped, id);
    }

    /// One passed check: its line, at the block it ran at. Overridable so that a test can keep the
    /// arguments; the contract itself only logs.
    function _pass(string memory id, string memory errorName, address from, address to, bytes memory data)
        internal
        virtual
    {
        _log(formatLine(id, errorName, from, to, block.number, data));
    }

    function _log(string memory line) internal virtual {
        ScriptLog.log(line);
    }

    /// `CHECK <id> <ErrorName> block=<n> from=<EIP-55> to=<EIP-55> data=0x<calldata>`: the contract
    /// with D1.3c, and everything `cast call --from <from> <to> <data> --block <n>` needs.
    function formatLine(
        string memory id,
        string memory errorName,
        address from,
        address to,
        uint256 blockNumber,
        bytes memory data
    ) public pure returns (string memory) {
        return string.concat(
            "CHECK ", id, " ", errorName, " block=", _dec(blockNumber), " from=", _checksum(from), " to=",
            _checksum(to), " data=0x", _hex(data)
        );
    }

    // ---------- the actors and the signatures ----------

    /// Derives the actors and the token's domain. Only the two keys that sign are kept.
    function _begin(TwoFactorToken token, string memory mnemonic, address holder) private view returns (Ctx memory x) {
        x.token = token;
        x.holder = holder;
        for (uint256 i = 0; i < ACTORS; i++) {
            uint256 key = VM.deriveKey(mnemonic, uint32(i));
            x.who[i] = VM.addr(key);
            if (i == HOLDER_DEVICE) x.holderDeviceKey = key;
            if (i == ALICE_DEVICE) x.aliceDeviceKey = key;
        }
        (, string memory name, string memory version, uint256 chainId, address verifying,,) = token.eip712Domain();
        x.domain = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes(name)), keccak256(bytes(version)), chainId, verifying
        ));
    }

    function _holderOnItsDevice(Ctx memory x) private view returns (bool) {
        return x.token.authenticatorOf(x.holder) == x.who[HOLDER_DEVICE];
    }

    /// secureTransfer(from, to, 1, nonce, deadline, sig) with `from`'s device (`key`) signing.
    function _transferCall(Ctx memory x, uint256 key, address from, address to, uint256 nonce, uint256 deadline)
        private
        view
        returns (bytes memory)
    {
        bytes32 structHash = keccak256(abi.encode(x.token.TRANSFER_TYPEHASH(), from, to, uint256(1), nonce, deadline));
        (uint8 v, bytes32 rr, bytes32 s) = VM.sign(key, keccak256(abi.encodePacked("\x19\x01", x.domain, structHash)));
        return abi.encodeCall(x.token.secureTransfer, (from, to, 1, nonce, deadline, abi.encodePacked(rr, s, v)));
    }

    // ---------- small helpers ----------

    function _append(string memory list, string memory id) private pure returns (string memory) {
        return bytes(list).length == 0 ? id : string.concat(list, " ", id);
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

    /// Lowercase hex, two digits per byte, no prefix.
    function _hex(bytes memory data) private pure returns (string memory) {
        bytes16 digits = "0123456789abcdef";
        bytes memory out = new bytes(data.length * 2);
        for (uint256 i = 0; i < data.length; i++) {
            out[2 * i] = digits[uint8(data[i]) >> 4];
            out[2 * i + 1] = digits[uint8(data[i]) & 0x0f];
        }
        return string(out);
    }

    /// EIP-55: a hex digit letter is upper case when the matching nibble of keccak256(lowercase hex) is 8 or more.
    function _checksum(address a) private pure returns (string memory) {
        bytes memory lowerHex = bytes(_hex(abi.encodePacked(a)));
        bytes32 h = keccak256(lowerHex);
        bytes memory out = new bytes(42);
        out[0] = "0";
        out[1] = "x";
        for (uint256 i = 0; i < 40; i++) {
            uint8 c = uint8(lowerHex[i]);
            uint8 nibble = uint8(h[i / 2]);
            nibble = i % 2 == 0 ? nibble >> 4 : nibble & 0x0f;
            out[2 + i] = (c >= 0x61 && nibble >= 8) ? bytes1(c - 32) : bytes1(c);
        }
        return string(out);
    }
}
