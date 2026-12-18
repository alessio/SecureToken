// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../../src/TwoFactorToken.sol";
import {Checks} from "../Checks.s.sol";
import {Deploy} from "../Deploy.s.sol";
import {Walkthrough} from "../Walkthrough.s.sol";
import {LenientToken} from "./LenientToken.sol";
import {PaddedLockedToken} from "./PaddedLockedToken.sol";
import {WrongErrorToken} from "./WrongErrorToken.sol";
import {TestVm, TEST_VM_ADDR} from "./TestVm.sol";

/// Checks, with the line of every passed check kept, so that test 7 can decode it. `_pass` is the hook
/// the contract calls once per passed check; `_log` is where its line goes.
contract CapturingChecks is Checks {
    string[] public ids;
    string[] public errorNames;
    address[] public froms;
    address[] public tos;
    bytes[] public datas;
    string[] public lines;

    function count() external view returns (uint256) {
        return ids.length;
    }

    function _pass(string memory id, string memory errorName, address from, address to, bytes memory data)
        internal
        override
    {
        ids.push(id);
        errorNames.push(errorName);
        froms.push(from);
        tos.push(to);
        datas.push(data);
        super._pass(id, errorName, from, to, data);
    }

    function _log(string memory line) internal override {
        lines.push(line);
    }
}

/// Unit tests 1 to 7 of spec #71 (D1.3b), plus tests 8 to 11 for the conditions and the format the spec
/// states but does not number. Run with `FOUNDRY_TEST=script/test forge test` from contracts/. No test
/// calls vm.setEnv: `run()` and its environment are tested from Node, in tools/script-dry-run. The
/// mnemonic is the public BIP-39 test mnemonic, never a real one.
contract ChecksScriptTest {
    TestVm internal constant vm = TestVm(TEST_VM_ADDR);

    address internal constant HOLDER = address(0xB01D);
    uint256 internal constant SUPPLY = 1_000_000e18;
    uint256 internal constant DELAY = 2 days;
    string internal constant MNEMONIC =
        "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";

    string internal constant ALWAYS = "locked-transfer collision-enroll";
    string internal constant ALL_BUT_LAST =
        "locked-transfer two-factor-required replay expired collision-enroll collision-recovery early-execute";

    // Derived actor indexes, the same as D1.3a's table.
    uint32 internal constant HOLDER_DEVICE = 0;
    uint32 internal constant ALICE = 1;
    uint32 internal constant ALICE_DEVICE = 2;
    uint32 internal constant NEW_DEVICE = 3;
    uint32 internal constant GUARDIAN = 4;
    uint32 internal constant CLARE = 5;
    uint32 internal constant CLARE_DEVICE = 6;

    Walkthrough internal walk;
    Checks internal checks;
    CapturingChecks internal capture;
    TwoFactorToken internal token;

    function setUp() public {
        vm.warp(1_700_000_000);
        walk = new Walkthrough();
        checks = new Checks();
        capture = new CapturingChecks();
        token = _deployTo(HOLDER);
        vm.deal(HOLDER, 1 ether);
    }

    // ---------- helpers ----------

    function _deployTo(address deployer) internal returns (TwoFactorToken) {
        return new Deploy().deploy(
            Deploy.Config({
                name: "Two Factor Token",
                symbol: "TFT",
                supply: SUPPLY,
                recoveryDelay: DELAY,
                chainId: 31337
            }),
            deployer
        );
    }

    function _advance() internal returns (string memory status, uint256 resumeAt) {
        Walkthrough.Config memory c =
            Walkthrough.Config({token: token, chainId: 31337, topUp: 0.01 ether, stopAfter: ""});
        (, status, resumeAt) = walk.advance(c, MNEMONIC, HOLDER);
    }

    function _firstRun() internal {
        (string memory status,) = _advance();
        require(_eq(status, "waiting"), "the first run waits");
    }

    /// The first run, then the wait, then the second run.
    function _complete() internal {
        (, uint256 resumeAt) = _advance();
        vm.warp(resumeAt);
        (string memory status,) = _advance();
        require(_eq(status, "complete"), "the second run completes");
    }

    function _key(uint32 i) internal pure returns (uint256) {
        return vm.deriveKey(MNEMONIC, i);
    }

    function _who(uint32 i) internal pure returns (address) {
        return vm.addr(_key(i));
    }

    function _eq(string memory a, string memory b) internal pure returns (bool) {
        return keccak256(bytes(a)) == keccak256(bytes(b));
    }

    function _same(string memory got, string memory want, string memory what) internal pure {
        if (!_eq(got, want)) revert(string.concat(what, ": got \"", got, "\" want \"", want, "\""));
    }

    function _join(string memory a, string memory b) internal pure returns (string memory) {
        return string.concat(a, " ", b);
    }

    function _sig(TwoFactorToken t, uint256 key, bytes32 structHash) internal view returns (bytes memory) {
        (, string memory n, string memory v, uint256 cid, address vc,,) = t.eip712Domain();
        bytes32 domain = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes(n)), keccak256(bytes(v)), cid, vc
        ));
        (uint8 v_, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", domain, structHash)));
        return abi.encodePacked(r, s, v_);
    }

    function _transferSig(TwoFactorToken t, uint256 devKey, address from, address to, uint256 nonce, uint256 deadline)
        internal
        view
        returns (bytes memory)
    {
        return _sig(t, devKey, keccak256(abi.encode(t.TRANSFER_TYPEHASH(), from, to, 1, nonce, deadline)));
    }

    /// `account` enrolls `devKey`'s address as its device, with no guardian, on `t`.
    function _enrollOn(TwoFactorToken t, address account, uint256 devKey) internal {
        _enrollWith(t, account, devKey, address(0));
    }

    function _enrollWith(TwoFactorToken t, address account, uint256 devKey, address guardian) internal {
        address device = vm.addr(devKey);
        uint256 deadline = block.timestamp + 1 hours;
        bytes32 sh = keccak256(abi.encode(
            t.ENROLL_TYPEHASH(), account, device, guardian, address(0), uint256(0), deadline));
        bytes memory sig = _sig(t, devKey, sh);
        vm.prank(account);
        t.enroll(device, guardian, address(0), 0, deadline, sig);
    }

    /// Everything the checks could change, in one hash, for every actor, the probe and the holder.
    function _snapshot(TwoFactorToken t) internal view returns (bytes32 h) {
        address[9] memory who = [
            HOLDER, checks.LOCKED_PROBE(), _who(HOLDER_DEVICE), _who(ALICE), _who(ALICE_DEVICE), _who(NEW_DEVICE),
            _who(GUARDIAN), _who(CLARE), _who(CLARE_DEVICE)
        ];
        for (uint256 i = 0; i < who.length; i++) {
            address a = who[i];
            (address pending, uint64 after_) = t.pendingRecovery(a);
            h = keccak256(abi.encode(
                h, a, t.nonces(a), t.balanceOf(a), t.authenticatorOf(a), t.guardianOf(a), t.backupOf(a),
                t.vetoCount(a), pending, after_, a.balance, vm.getNonce(a)
            ));
        }
        h = keccak256(abi.encode(h, t.totalSupply(), vm.getNonce(address(checks)), vm.getNonce(address(t))));
    }

    // ---------- the numbered tests of spec #71 ----------

    // 1
    function test01_freshToken() public {
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, ALWAYS, "passed");
        _same(r.skipped, "two-factor-required replay expired collision-recovery early-execute revoked-device", "skipped");
        require(r.blockNumber == block.number, "blockNumber");
    }

    // 2
    function test02_afterTheFirstRun() public {
        _firstRun();
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, ALL_BUT_LAST, "passed");
        _same(r.skipped, "revoked-device", "skipped");
        require(r.blockNumber == block.number, "blockNumber");
    }

    // 3
    function test03_afterTheSecondRun() public {
        _complete();
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(
            r.passed,
            "locked-transfer two-factor-required replay expired collision-enroll collision-recovery revoked-device",
            "passed"
        );
        _same(r.skipped, "early-execute", "skipped");
    }

    // 4
    function test04_noStateChange() public {
        bytes32 fresh = _snapshot(token);
        checks.checkAll(token, MNEMONIC, HOLDER);
        require(_snapshot(token) == fresh, "fresh token unchanged");

        _firstRun();
        bytes32 waiting = _snapshot(token);
        checks.checkAll(token, MNEMONIC, HOLDER);
        require(_snapshot(token) == waiting, "waiting token unchanged");

        (, uint64 executeAfter) = token.pendingRecovery(_who(ALICE));
        vm.warp(executeAfter);
        _advance();
        bytes32 done = _snapshot(token);
        checks.checkAll(token, MNEMONIC, HOLDER);
        require(_snapshot(token) == done, "complete token unchanged");
    }

    // 5
    function test05_aWrongOutcomeFails() public {
        LenientToken lenient = new LenientToken(address(token));
        vm.expectRevert(abi.encodeWithSelector(
            Checks.CheckFailed.selector, "locked-transfer", TwoFactorToken.Locked.selector, abi.encode(true)));
        checks.checkAll(TwoFactorToken(address(lenient)), MNEMONIC, HOLDER);
    }

    // 6
    function test06_theWrongErrorFails() public {
        WrongErrorToken wrong = new WrongErrorToken(address(token));
        TwoFactorToken t = TwoFactorToken(address(wrong));
        _enrollOn(t, HOLDER, _key(HOLDER_DEVICE));
        vm.expectRevert(abi.encodeWithSelector(
            Checks.CheckFailed.selector, "replay", TwoFactorToken.BadNonce.selector,
            abi.encodeWithSelector(WrongErrorToken.Expired.selector)));
        checks.checkAll(t, MNEMONIC, HOLDER);
    }

    /// The call the table of spec #71 gives for check `i` of the waiting state, recomputed from scratch.
    function _expectedCall(uint256 i) internal view returns (address from, bytes memory data) {
        address l = capture.LOCKED_PROBE();
        address alice = _who(ALICE);
        address guardian = _who(GUARDIAN);
        uint256 deadline = block.timestamp + 1 hours;
        uint256 n = token.nonces(HOLDER); // 2: the holder has enrolled and paid Alice
        uint256 key = _key(HOLDER_DEVICE);
        if (i == 0) return (l, abi.encodeCall(token.transfer, (HOLDER, 1)));
        if (i == 1) return (HOLDER, abi.encodeCall(token.transfer, (alice, 1)));
        if (i == 2) {
            bytes memory sig = _transferSig(token, key, HOLDER, alice, n - 1, deadline);
            return (l, abi.encodeCall(token.secureTransfer, (HOLDER, alice, 1, n - 1, deadline, sig)));
        }
        if (i == 3) {
            bytes memory sig = _transferSig(token, key, HOLDER, alice, n, block.timestamp - 1);
            return (l, abi.encodeCall(token.secureTransfer, (HOLDER, alice, 1, n, block.timestamp - 1, sig)));
        }
        if (i == 4) return (l, abi.encodeCall(token.enroll, (l, address(0), address(0), 0, deadline, "")));
        if (i == 5) return (guardian, abi.encodeCall(token.proposeRecovery, (alice, guardian)));
        return (l, abi.encodeCall(token.executeRecovery, (alice)));
    }

    // 7
    function test07_everyLineDecodesToItsCall() public {
        _firstRun();
        capture.checkAll(token, MNEMONIC, HOLDER);
        require(token.nonces(HOLDER) == 2, "the holder has enrolled and paid Alice");
        string[7] memory ids = [
            "locked-transfer", "two-factor-required", "replay", "expired", "collision-enroll", "collision-recovery",
            "early-execute"
        ];
        string[7] memory names = [
            "Locked", "TwoFactorRequired", "BadNonce", "Expired", "InvalidAuthenticator", "InvalidAuthenticator",
            "RecoveryNotReady"
        ];
        require(capture.count() == 7, "seven passed checks");
        for (uint256 i = 0; i < 7; i++) {
            (address from, bytes memory data) = _expectedCall(i);
            _same(capture.ids(i), ids[i], "id");
            _same(capture.errorNames(i), names[i], ids[i]);
            require(capture.froms(i) == from, string.concat(ids[i], ": from is the pranked sender"));
            require(capture.tos(i) == address(token), string.concat(ids[i], ": to is the token"));
            require(keccak256(capture.datas(i)) == keccak256(data), string.concat(ids[i], ": data is the call"));
            _same(
                capture.lines(i),
                capture.formatLine(ids[i], names[i], from, address(token), block.number, data),
                "the line"
            );
        }
    }

    function test07b_theRevokedDeviceLine() public {
        _complete();
        capture.checkAll(token, MNEMONIC, HOLDER);
        uint256 last = capture.count() - 1;
        _same(capture.ids(last), "revoked-device", "the last passed check");
        _same(capture.errorNames(last), "BadSignature", "its error");
        address alice = _who(ALICE);
        uint256 deadline = block.timestamp + 1 hours;
        uint256 n = token.nonces(alice);
        bytes memory want = abi.encodeCall(
            token.secureTransfer,
            (alice, HOLDER, 1, n, deadline, _transferSig(token, _key(ALICE_DEVICE), alice, HOLDER, n, deadline))
        );
        require(capture.froms(last) == capture.LOCKED_PROBE(), "from");
        require(keccak256(capture.datas(last)) == keccak256(want), "signed by Alice's first device");
    }

    // ---------- the conditions and the format the spec states but does not number ----------

    function test08_aHolderOnAnotherDeviceSkipsTheSignedChecks() public {
        _enrollOn(token, HOLDER, 0xBEEF);
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, "locked-transfer two-factor-required collision-enroll", "passed");
        _same(r.skipped, "replay expired collision-recovery early-execute revoked-device", "skipped");
    }

    function test09_theLineFormatAndEip55() public view {
        address a = 0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed;
        address b = 0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359;
        _same(
            checks.formatLine("locked-transfer", "Locked", a, b, 7, hex"abcd0001"),
            "CHECK locked-transfer Locked block=7 from=0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed "
            "to=0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359 data=0xabcd0001",
            "line"
        );
        _same(
            checks.formatLine("x", "E", 0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB, 0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb, 0, ""),
            "CHECK x E block=0 from=0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB "
            "to=0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb data=0x",
            "line"
        );
    }

    function test10_theProbeIsAFixedAddressThatNeverEnrolls() public view {
        require(checks.LOCKED_PROBE() == address(uint160(uint256(keccak256("TwoFactorToken.checks.locked")))), "L");
        require(token.authenticatorOf(checks.LOCKED_PROBE()) == address(0), "L is Locked");
    }

    // ---------- review of PR #79: the skip conditions and "exactly" ----------

    string internal constant NO_ALICE_RECOVERY =
        "two-factor-required replay expired collision-recovery early-execute revoked-device";

    /// early-execute after the wait has ended is skipped, not failed: executeRecovery would succeed.
    function test12_earlyExecuteIsSkippedOnceTheWaitHasEnded() public {
        _firstRun();
        (, uint64 executeAfter) = token.pendingRecovery(_who(ALICE));
        vm.warp(executeAfter - 1);
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, ALL_BUT_LAST, "passed one second before the end of the wait");
        _same(r.skipped, "revoked-device", "skipped one second before the end of the wait");
        vm.warp(executeAfter);
        r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, "locked-transfer two-factor-required replay expired collision-enroll collision-recovery", "passed at executeAfter");
        _same(r.skipped, "early-execute revoked-device", "skipped at executeAfter");
        vm.warp(executeAfter + 1 days);
        r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.skipped, "early-execute revoked-device", "skipped after executeAfter");
    }

    /// collision-recovery needs Alice enrolled AND the guardian: an unenrolled Alice has no guardian, so
    /// each half is pinned by a state where only the other half holds.
    function test13_collisionRecoveryIsSkippedWithoutAGuardian() public {
        _enrollOn(token, _who(ALICE), _key(ALICE_DEVICE));
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, ALWAYS, "passed");
        _same(r.skipped, NO_ALICE_RECOVERY, "skipped");
    }

    function test14_collisionRecoveryIsSkippedWhenAliceIsLockedAgainButKeepsTheGuardian() public {
        address alice = _who(ALICE);
        _enrollWith(token, alice, _key(ALICE_DEVICE), _who(GUARDIAN));
        uint256 nonce = token.nonces(alice);
        uint256 deadline = block.timestamp + 1 hours;
        bytes memory sig = _sig(
            token, _key(ALICE_DEVICE),
            keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), alice, address(0), nonce, deadline)));
        token.setAuthenticator(alice, address(0), nonce, deadline, sig);
        require(token.authenticatorOf(alice) == address(0), "Alice is Locked again");
        require(token.guardianOf(alice) == _who(GUARDIAN), "the guardian stays (R8)");
        Checks.Result memory r = checks.checkAll(token, MNEMONIC, HOLDER);
        _same(r.passed, ALWAYS, "passed");
        _same(r.skipped, NO_ALICE_RECOVERY, "skipped");
    }

    /// The revert data must be exactly the selector: the right selector plus one more word fails.
    function test15_revertDataMustMatchExactly() public {
        PaddedLockedToken padded = new PaddedLockedToken(address(token));
        vm.expectRevert(abi.encodeWithSelector(
            Checks.CheckFailed.selector, "locked-transfer", TwoFactorToken.Locked.selector, padded.padded()));
        checks.checkAll(TwoFactorToken(address(padded)), MNEMONIC, HOLDER);
    }
}
