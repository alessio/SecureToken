// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../../src/TwoFactorToken.sol";
import {Deploy} from "../Deploy.s.sol";
import {Guards} from "../Guards.sol";
import {Walkthrough} from "../Walkthrough.s.sol";
import {TestVm, TEST_VM_ADDR} from "./TestVm.sol";

/// Unit tests 1 to 13 of spec #67 (D1.3a), plus one test for each check the spec lists but does not
/// number. Run with `FOUNDRY_TEST=script/test forge test` from contracts/. No test calls vm.setEnv
/// (process-global, and Foundry runs tests in parallel): the environment is tested from Node, in
/// tools/script-dry-run. The mnemonic is the public BIP-39 test mnemonic, never a real one.
contract WalkthroughScriptTest {
    TestVm internal constant vm = TestVm(TEST_VM_ADDR);

    address internal constant HOLDER = address(0xB01D);
    uint256 internal constant SUPPLY = 1_000_000e18;
    uint256 internal constant DELAY = 2 days;
    string internal constant MNEMONIC =
        "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";
    string internal constant FIRST =
        "holder-enroll holder-to-alice fund-alice alice-enroll alice-to-clare fund-clare clare-enroll "
        "clare-spends-all fund-guardian recovery-propose recovery-veto recovery-repropose";
    string internal constant FIRST_NO_FUNDING =
        "holder-enroll holder-to-alice alice-enroll alice-to-clare clare-enroll "
        "clare-spends-all recovery-propose recovery-veto recovery-repropose";
    string internal constant SECOND = "recovery-execute alice-spends-new-device";
    string internal ALL = string.concat(FIRST, " ", SECOND);

    // Derived actor indexes (spec #67, "Actors").
    uint32 internal constant HOLDER_DEVICE = 0;
    uint32 internal constant ALICE = 1;
    uint32 internal constant ALICE_DEVICE = 2;
    uint32 internal constant NEW_DEVICE = 3;
    uint32 internal constant GUARDIAN = 4;
    uint32 internal constant CLARE = 5;
    uint32 internal constant CLARE_DEVICE = 6;

    Walkthrough internal script;
    TwoFactorToken internal token;

    function setUp() public {
        script = new Walkthrough();
        token = _deployTo(HOLDER);
        vm.deal(HOLDER, 1 ether);
    }

    // ---------- helpers ----------

    function _good() internal pure returns (Deploy.Config memory) {
        return Deploy.Config({
            name: "Two Factor Token",
            symbol: "TFT",
            supply: SUPPLY,
            recoveryDelay: DELAY,
            chainId: 31337
        });
    }

    function _deployTo(address deployer) internal returns (TwoFactorToken) {
        return new Deploy().deploy(_good(), deployer);
    }

    function _cfg(string memory stopAfter) internal view returns (Walkthrough.Config memory) {
        return Walkthrough.Config({token: token, chainId: 31337, topUp: 0.01 ether, stopAfter: stopAfter});
    }

    function _key(uint32 i) internal pure returns (uint256) {
        return vm.deriveKey(MNEMONIC, i);
    }

    function _who(uint32 i) internal pure returns (address) {
        return vm.addr(_key(i));
    }

    function _advance(string memory stopAfter)
        internal
        returns (string memory steps, string memory status, uint256 resumeAt)
    {
        return script.advance(_cfg(stopAfter), MNEMONIC, HOLDER);
    }

    function _eq(string memory a, string memory b) internal pure returns (bool) {
        return keccak256(bytes(a)) == keccak256(bytes(b));
    }

    function _same(string memory a, string memory b, string memory what) internal pure {
        if (!_eq(a, b)) revert(string.concat(what, ": got \"", a, "\" want \"", b, "\""));
    }

    function _join(string memory a, string memory b) internal pure returns (string memory) {
        if (bytes(a).length == 0) return b;
        if (bytes(b).length == 0) return a;
        return string.concat(a, " ", b);
    }

    /// `s` ends with the whole word `id`.
    function _endsWith(string memory s, string memory id) internal pure returns (bool) {
        bytes memory b = bytes(s);
        bytes memory w = bytes(id);
        if (b.length < w.length) return false;
        uint256 off = b.length - w.length;
        if (off != 0 && b[off - 1] != 0x20) return false;
        for (uint256 i = 0; i < w.length; i++) {
            if (b[off + i] != w[i]) return false;
        }
        return true;
    }

    function _ids() internal pure returns (string[11] memory) {
        return [
            "holder-enroll", "holder-to-alice", "alice-enroll", "alice-to-clare", "clare-enroll",
            "clare-spends-all", "recovery-propose", "recovery-veto", "recovery-repropose",
            "recovery-execute", "alice-spends-new-device"
        ];
    }

    function _domainSeparator() internal view returns (bytes32) {
        (, string memory n, string memory v, uint256 cid, address vc,,) = token.eip712Domain();
        return keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes(n)), keccak256(bytes(v)), cid, vc
        ));
    }

    function _sig(uint256 key, bytes32 structHash) internal view returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, keccak256(abi.encodePacked("\x19\x01", _domainSeparator(), structHash)));
        return abi.encodePacked(r, s, v);
    }

    /// An independent enroll: `account` enrolls `devKey`'s address with the given roles.
    function _enroll(address account, uint256 devKey, address guardian_) internal {
        address device = vm.addr(devKey);
        uint256 nonce = token.nonces(account);
        uint256 deadline = block.timestamp + 1 hours;
        bytes32 sh = keccak256(abi.encode(
            token.ENROLL_TYPEHASH(), account, device, guardian_, address(0), nonce, deadline));
        bytes memory sig = _sig(devKey, sh);
        vm.prank(account);
        token.enroll(device, guardian_, address(0), nonce, deadline, sig);
    }

    function _setAuthenticator(address account, uint256 devKey, address newAuth) internal {
        uint256 nonce = token.nonces(account);
        uint256 deadline = block.timestamp + 1 hours;
        bytes32 sh = keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), account, newAuth, nonce, deadline));
        token.setAuthenticator(account, newAuth, nonce, deadline, _sig(devKey, sh));
    }

    function _setGuardian(address account, uint256 devKey, address newGuardian) internal {
        uint256 nonce = token.nonces(account);
        uint256 deadline = block.timestamp + 1 hours;
        bytes32 sh = keccak256(abi.encode(token.SET_GUARDIAN_TYPEHASH(), account, newGuardian, nonce, deadline));
        token.setGuardian(account, newGuardian, nonce, deadline, _sig(devKey, sh));
    }

    function _transferSig(uint256 devKey, address from, address to, uint256 amount, uint256 nonce, uint256 deadline)
        internal
        view
        returns (bytes memory)
    {
        return _sig(devKey, keccak256(abi.encode(token.TRANSFER_TYPEHASH(), from, to, amount, nonce, deadline)));
    }

    /// Everything the run can change, in one hash.
    function _snapshot() internal view returns (bytes32 h) {
        uint32[7] memory idx = [HOLDER_DEVICE, ALICE, ALICE_DEVICE, NEW_DEVICE, GUARDIAN, CLARE, CLARE_DEVICE];
        h = keccak256(abi.encode(
            token.nonces(HOLDER), token.balanceOf(HOLDER), token.authenticatorOf(HOLDER), HOLDER.balance
        ));
        for (uint256 i = 0; i < idx.length; i++) {
            address a = _who(idx[i]);
            (address pending, uint64 after_) = token.pendingRecovery(a);
            h = keccak256(abi.encode(
                h, a, token.nonces(a), token.balanceOf(a), token.authenticatorOf(a), token.guardianOf(a),
                token.vetoCount(a), pending, after_, a.balance
            ));
        }
    }

    function _assertFinal() internal view {
        address alice = _who(ALICE);
        address clare = _who(CLARE);
        require(token.authenticatorOf(alice) == _who(NEW_DEVICE), "alice is on the new device");
        require(token.vetoCount(alice) == 0, "vetoCount back to 0");
        (address pending,) = token.pendingRecovery(alice);
        require(pending == address(0), "no pending recovery");
        require(token.balanceOf(HOLDER) == SUPPLY - 99e18, "holder balance");
        require(token.balanceOf(alice) == 99e18, "alice balance");
        require(token.balanceOf(clare) == 0, "clare balance");
    }

    // ---------- the numbered tests of spec #67 ----------

    // 1
    function test01_firstRun() public {
        uint256 t0 = block.timestamp;
        (string memory steps, string memory status, uint256 resumeAt) = _advance("");
        _same(steps, FIRST, "steps");
        _same(status, "waiting", "status");
        require(resumeAt == t0 + 2 * DELAY, "resumeAt");

        address alice = _who(ALICE);
        require(token.authenticatorOf(HOLDER) == _who(HOLDER_DEVICE), "holder device");
        require(token.authenticatorOf(alice) == _who(ALICE_DEVICE), "alice device");
        require(token.authenticatorOf(_who(CLARE)) == _who(CLARE_DEVICE), "clare device");
        require(token.guardianOf(alice) == _who(GUARDIAN), "guardian");
        require(token.vetoCount(alice) == 1, "vetoCount");
        (address target, uint64 executeAfter) = token.pendingRecovery(alice);
        require(target == _who(NEW_DEVICE), "pending target");
        require(executeAfter == t0 + 2 * DELAY, "pending executeAfter");
        require(token.balanceOf(HOLDER) == SUPPLY - 100e18, "holder balance");
        require(token.balanceOf(alice) == 100e18, "alice balance");
        require(token.balanceOf(_who(CLARE)) == 0, "clare balance");
    }

    // 2
    function test02_idempotentWhileWaiting() public {
        (,, uint256 resumeAt) = _advance("");
        bytes32 before = _snapshot();
        (string memory steps, string memory status, uint256 again) = _advance("");
        _same(steps, "", "steps");
        _same(status, "waiting", "status");
        require(again == resumeAt, "same resumeAt");
        require(_snapshot() == before, "nothing changed");

        vm.warp(resumeAt - 1);
        (steps, status, again) = _advance("");
        _same(steps, "", "steps at resumeAt - 1");
        _same(status, "waiting", "status at resumeAt - 1");
        require(again == resumeAt, "same resumeAt at resumeAt - 1");
        require(_snapshot() == before, "nothing changed at resumeAt - 1");
    }

    // 3
    function test03_secondRun() public {
        (,, uint256 resumeAt) = _advance("");
        vm.warp(resumeAt);
        (string memory steps, string memory status, uint256 again) = _advance("");
        _same(steps, SECOND, "steps");
        _same(status, "complete", "status");
        require(again == 0, "resumeAt is 0 unless waiting");
        _assertFinal();
    }

    // 4
    function test04_completeIsFinal() public {
        (,, uint256 resumeAt) = _advance("");
        vm.warp(resumeAt);
        _advance("");
        bytes32 before = _snapshot();
        (string memory steps, string memory status, uint256 again) = _advance("");
        _same(steps, "", "steps");
        _same(status, "complete", "status");
        require(again == 0, "resumeAt");
        require(_snapshot() == before, "nothing changed");
    }

    // 5
    function test05_resumableFromAnyStep() public {
        string[11] memory ids = _ids();
        for (uint256 k = 0; k < ids.length; k++) {
            if (k != 0) {
                token = _deployTo(HOLDER); // a fresh token; the actors' ETH is reset below
                vm.deal(HOLDER, 1 ether);
                for (uint32 i = 1; i <= 6; i++) vm.deal(_who(i), 0);
            }
            string memory all = "";
            string memory steps;
            string memory status;
            uint256 resumeAt;
            if (k >= 9) {
                // the last two ids come after the wait: do the first part, then wait it out
                (all, status, resumeAt) = _advance("");
                _same(status, "waiting", "waiting before the second part");
                vm.warp(resumeAt);
            }
            (steps, status, resumeAt) = _advance(ids[k]);
            _same(status, "stopped", string.concat("stopped after ", ids[k]));
            require(_endsWith(steps, ids[k]), string.concat("steps end with ", ids[k]));
            all = _join(all, steps);
            for (uint256 guard = 0; !_eq(status, "complete"); guard++) {
                require(guard < 4, "does not complete");
                if (_eq(status, "waiting")) vm.warp(resumeAt);
                (steps, status, resumeAt) = _advance("");
                all = _join(all, steps);
            }
            _same(all, ALL, string.concat("all steps, stopping after ", ids[k]));
            _assertFinal();
        }
    }

    // 6
    function test06_unknownStep() public {
        string[2] memory bad = ["fund-alice", "nope"];
        for (uint256 i = 0; i < bad.length; i++) {
            uint64 nonceBefore = vm.getNonce(HOLDER);
            vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnknownStep.selector, bad[i]));
            script.advance(_cfg(bad[i]), MNEMONIC, HOLDER);
            require(vm.getNonce(HOLDER) == nonceBefore, "nothing sent");
            require(token.authenticatorOf(HOLDER) == address(0), "holder still Locked");
        }
    }

    // 7
    function test07_actorCollision() public {
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.ActorCollision.selector, uint256(1)));
        script.advance(_cfg(""), MNEMONIC, _who(ALICE));
        // the first derived actor that equals the holder: index 0 here, and index 6 for the last
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.ActorCollision.selector, uint256(0)));
        script.advance(_cfg(""), MNEMONIC, _who(HOLDER_DEVICE));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.ActorCollision.selector, uint256(6)));
        script.advance(_cfg(""), MNEMONIC, _who(CLARE_DEVICE));
    }

    // 8
    function test08_topUpTooLarge() public {
        Walkthrough.Config memory c = _cfg("");
        c.topUp = 0.1 ether + 1;
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.TopUpTooLarge.selector, 0.1 ether + 1, 0.1 ether));
        script.advance(c, MNEMONIC, HOLDER);
        c.topUp = 0.1 ether; // the limit itself is allowed
        script.advance(c, MNEMONIC, HOLDER);
    }

    // 9
    function test09_chainMismatch() public {
        Walkthrough.Config memory c = _cfg("");
        c.chainId = 11155111;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainMismatch.selector, 11155111, 31337));
        script.advance(c, MNEMONIC, HOLDER);
    }

    // 10
    function test10_holderHoldsNoTokens() public {
        token = _deployTo(address(0xDEAD)); // the supply is somewhere else
        uint64 nonceBefore = vm.getNonce(HOLDER);
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.HolderBalanceTooLow.selector, 100e18, uint256(0)));
        script.advance(_cfg(""), MNEMONIC, HOLDER);
        require(vm.getNonce(HOLDER) == nonceBefore, "nothing sent");
        require(token.authenticatorOf(HOLDER) == address(0), "no step after holder-enroll");
    }

    // 11
    function test11_unexpectedStates() public {
        // the holder enrolled beforehand with another device
        _enroll(HOLDER, 0xD00D, address(0));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "holder-device"));
        script.advance(_cfg(""), MNEMONIC, HOLDER);

        // Alice enrolled beforehand: her own wallet and a device that is not from the mnemonic
        token = _deployTo(HOLDER);
        _enroll(_who(ALICE), 0xD00D, address(0));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "alice-not-locked"));
        script.advance(_cfg(""), MNEMONIC, HOLDER);
        require(token.authenticatorOf(HOLDER) == address(0), "nothing was sent");
    }

    // 12
    function test12_theWaitDoublesAfterTheVeto() public {
        (,, uint256 resumeAt) = _advance("");
        require(resumeAt - block.timestamp == 2 * DELAY, "2 x delay after the veto");
        require(resumeAt - block.timestamp != DELAY, "not 1 x delay");

        token = _deployTo(HOLDER);
        vm.deal(HOLDER, 1 ether);
        (string memory steps, string memory status, uint256 waiting) = _advance("recovery-propose");
        _same(status, "stopped", "stopped after recovery-propose");
        require(_endsWith(steps, "recovery-propose"), "ends with recovery-propose");
        (, uint64 executeAfter) = token.pendingRecovery(_who(ALICE));
        require(executeAfter - block.timestamp == DELAY, "1 x delay before the veto");
        require(waiting == 0, "resumeAt is 0 unless waiting");
    }

    // 13
    function test13_theOldDeviceIsRevoked() public {
        (,, uint256 resumeAt) = _advance("");
        vm.warp(resumeAt);
        _advance("");
        address alice = _who(ALICE);
        uint256 nonce = token.nonces(alice);
        require(nonce == 3, "alice's nonce");
        uint256 deadline = block.timestamp + 1 hours;
        bytes memory stale = _transferSig(_key(ALICE_DEVICE), alice, HOLDER, 1, nonce, deadline);
        vm.expectRevert(abi.encodeWithSelector(TwoFactorToken.BadSignature.selector));
        token.secureTransfer(alice, HOLDER, 1, nonce, deadline, stale);
        bytes memory fresh = _transferSig(_key(NEW_DEVICE), alice, HOLDER, 1, nonce, deadline);
        token.secureTransfer(alice, HOLDER, 1, nonce, deadline, fresh); // the new device is the one that works
    }

    // ---------- the checks the spec lists without a number ----------

    function test14_checkOrder() public {
        // chain, then top-up, then stopAfter, then collision: the first failure wins
        Walkthrough.Config memory c = _cfg("nope");
        c.chainId = 11155111;
        c.topUp = 1 ether;
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainMismatch.selector, 11155111, 31337));
        script.advance(c, MNEMONIC, _who(ALICE));
        c.chainId = 31337;
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.TopUpTooLarge.selector, 1 ether, 0.1 ether));
        script.advance(c, MNEMONIC, _who(ALICE));
        c.topUp = 0.01 ether;
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnknownStep.selector, "nope"));
        script.advance(c, MNEMONIC, _who(ALICE));
        c.stopAfter = "";
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.ActorCollision.selector, uint256(1)));
        script.advance(c, MNEMONIC, _who(ALICE));
    }

    function test15_chainNotAllowed() public {
        Walkthrough.Config memory c = _cfg("");
        c.chainId = 1;
        vm.chainId(1);
        vm.expectRevert(abi.encodeWithSelector(Guards.ChainNotAllowed.selector, uint256(1)));
        script.advance(c, MNEMONIC, HOLDER);
    }

    function test16_everyStopAfterIdIsAccepted() public {
        string[11] memory ids = _ids();
        for (uint256 k = 0; k < ids.length; k++) {
            Walkthrough.Config memory c = _cfg(ids[k]);
            // accepted at validation: it does not revert with UnknownStep (it may stop or wait)
            script.advance(c, MNEMONIC, HOLDER);
            token = _deployTo(HOLDER);
            vm.deal(HOLDER, 1 ether);
            for (uint32 i = 1; i <= 6; i++) vm.deal(_who(i), 0);
        }
    }

    function test17_holderDisabled() public {
        _enroll(HOLDER, _key(HOLDER_DEVICE), address(0));
        _setAuthenticator(HOLDER, _key(HOLDER_DEVICE), address(0)); // back to Locked, nonce 2
        require(token.authenticatorOf(HOLDER) == address(0) && token.nonces(HOLDER) == 2, "disabled");
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "holder-disabled"));
        script.advance(_cfg(""), MNEMONIC, HOLDER);
    }

    function test18_clareNotLocked() public {
        _enroll(_who(CLARE), 0xD00D, address(0));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "clare-not-locked"));
        script.advance(_cfg(""), MNEMONIC, HOLDER);
        require(token.authenticatorOf(HOLDER) == address(0), "nothing was sent");
    }

    function test19_aliceGuardian() public {
        _advance("alice-enroll");
        _setGuardian(_who(ALICE), _key(ALICE_DEVICE), address(0xBEEF));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "alice-guardian"));
        _advance("");
    }

    function test20_recoveryTarget() public {
        _advance("alice-enroll");
        vm.prank(_who(GUARDIAN));
        token.proposeRecovery(_who(ALICE), address(0xBEEF)); // a recovery to somebody else's device
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "recovery-target"));
        _advance("");
    }

    function test21_aliceOnAnotherDevice() public {
        _advance("alice-enroll");
        _setAuthenticator(_who(ALICE), _key(ALICE_DEVICE), vm.addr(0xD00D));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "alice-device"));
        _advance("");
    }

    function test22_tooManyVetoes() public {
        _advance("recovery-propose");
        address alice = _who(ALICE);
        vm.prank(alice);
        token.cancelRecovery(alice); // the script's veto, by hand
        vm.prank(_who(GUARDIAN));
        token.proposeRecovery(alice, _who(NEW_DEVICE));
        vm.prank(alice);
        token.cancelRecovery(alice); // a second veto: vetoCount 2, nothing pending
        require(token.vetoCount(alice) == 2, "vetoCount 2");
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "recovery-state"));
        _advance("");
    }

    function test23_noTopUpSendsNoEther() public {
        Walkthrough.Config memory c = _cfg("");
        c.topUp = 0;
        (string memory steps, string memory status,) = script.advance(c, MNEMONIC, HOLDER);
        _same(steps, FIRST_NO_FUNDING, "steps");
        _same(status, "waiting", "status");
        require(_who(ALICE).balance == 0 && _who(CLARE).balance == 0 && _who(GUARDIAN).balance == 0, "no ether sent");
        require(HOLDER.balance == 1 ether, "holder kept its ether");
    }

    function test24_topUpAmountAndThreshold() public {
        // Alice is just below topUp / 2: she is topped up to topUp. Clare is exactly at topUp / 2: she is not.
        vm.deal(_who(ALICE), 0.005 ether - 1);
        vm.deal(_who(CLARE), 0.005 ether);
        (string memory steps,,) = _advance("");
        _same(steps, "holder-enroll holder-to-alice fund-alice alice-enroll alice-to-clare clare-enroll "
            "clare-spends-all fund-guardian recovery-propose recovery-veto recovery-repropose", "steps");
        require(_who(ALICE).balance == 0.01 ether, "alice topped up to topUp");
        require(_who(CLARE).balance == 0.005 ether, "clare untouched");
        require(_who(GUARDIAN).balance == 0.01 ether, "guardian topped up to topUp");
        require(HOLDER.balance == 1 ether - (0.005 ether + 1) - 0.01 ether, "holder paid the top-ups");
    }

    function test25_topUpFailureIsNamed() public {
        vm.deal(HOLDER, 0); // no ether to fund anybody
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "fund-failed"));
        _advance("");
    }

    function test28_topUpsBeforeTheVetoAndTheSecondProposal() public {
        _advance("recovery-propose");
        vm.deal(_who(ALICE), 0);
        vm.deal(_who(GUARDIAN), 0);
        (string memory steps, string memory status,) = _advance("");
        _same(steps, "fund-alice recovery-veto fund-guardian recovery-repropose", "steps");
        _same(status, "waiting", "status");
        require(_who(ALICE).balance == 0.01 ether && _who(GUARDIAN).balance == 0.01 ether, "topped up to topUp");
    }

    /// Step 1 is done and step 2 is due: Alice enrolled on her own, so the run is refused by name.
    function test29_aliceNotLockedWhenTheHolderIsAlreadyEnrolled() public {
        _advance("holder-enroll");
        require(token.nonces(HOLDER) == 1, "step 1 done, step 2 due");
        _enroll(_who(ALICE), 0xD00D, address(0));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "alice-not-locked"));
        _advance("");
    }

    /// Alice is enrolled by the script, so step 4 is due; Clare enrolled on her own.
    function test30_clareNotLockedWhenStepFourIsDue() public {
        _advance("alice-enroll");
        require(token.nonces(_who(ALICE)) == 1, "step 4 due");
        _enroll(_who(CLARE), 0xD00D, address(0));
        vm.expectRevert(abi.encodeWithSelector(Walkthrough.UnexpectedState.selector, "clare-not-locked"));
        _advance("");
    }

    /// A holder holding exactly TO_ALICE passes the balance check and sends it.
    function test31_holderHoldingExactlyToAliceIsEnough() public {
        Deploy.Config memory c = _good();
        c.supply = 100e18;
        token = new Deploy().deploy(c, HOLDER);
        (string memory steps,,) = _advance("holder-to-alice");
        _same(steps, "holder-enroll holder-to-alice", "steps");
        require(token.balanceOf(HOLDER) == 0 && token.balanceOf(_who(ALICE)) == 100e18, "exactly TO_ALICE moved");
    }

    function test26_runRefusesTheDefaultSender() public {
        vm.expectRevert(abi.encodeWithSelector(Guards.DefaultSender.selector));
        vm.prank(Guards.FOUNDRY_DEFAULT_SENDER);
        script.run();
    }

    function test27_constants() public view {
        require(script.TO_ALICE() == 100e18 && script.TO_CLARE() == 40e18 && script.AFTER_RECOVERY() == 1e18, "amounts");
        require(script.SIG_TTL() == 1 hours && script.MAX_TOPUP() == 0.1 ether, "ttl and top-up limit");
    }
}
