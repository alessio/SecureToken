// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {TwoFactorToken} from "../src/TwoFactorToken.sol";
import {MultiVerifier} from "../src/MultiVerifier.sol";
import {Vm, VM_ADDR} from "./Vm.sol";

contract MultiVerifierTest {
    Vm internal constant vm = Vm(VM_ADDR);
    uint256 internal constant SUPPLY = 1_000_000e18;
    uint256 internal constant DAY = 1 days;

    TwoFactorToken internal token;
    MultiVerifier internal policy;
    uint256[5] internal keys;
    address[5] internal verifiers;
    address internal recipient;
    address internal owner;      // the enterprise account (this test contract)

    function setUp() public {
        for (uint256 i = 0; i < 5; i++) {
            keys[i] = 0x1000 + i;
            verifiers[i] = vm.addr(keys[i]);
        }
        recipient = vm.addr(0xBEEF);
        owner = address(this);
        token = new TwoFactorToken("TwoFactorToken", "ENT", SUPPLY, 2 * DAY);
        policy = _policy(verifiers);
        _enrollPolicy();
    }

    function _tiers() internal pure returns (MultiVerifier.Tier[] memory t) {
        t = new MultiVerifier.Tier[](3);
        t[0] = MultiVerifier.Tier({upTo: 10e18, threshold: 1, delay: 0});
        t[1] = MultiVerifier.Tier({upTo: 1000e18, threshold: 2, delay: 0});
        t[2] = MultiVerifier.Tier({upTo: type(uint256).max, threshold: 3, delay: uint32(DAY)});
    }

    function _policy(address[5] memory vs) internal returns (MultiVerifier) {
        address[] memory list = new address[](5);
        for (uint256 i = 0; i < 5; i++) list[i] = vs[i];
        return new MultiVerifier(token, list, _tiers());
    }

    function _approve(bytes32 digest, uint256 keyIndex) internal {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(keys[keyIndex], digest);
        policy.approve(digest, abi.encodePacked(r, s, v));
    }

    function _enrollPolicy() internal {
        // Account-control changes use the admin tier, which has a one-day cooling-off delay.
        uint256 dl = block.timestamp + 3 * DAY;
        bytes32 structHash = keccak256(abi.encode(token.ENROLL_TYPEHASH(), owner, address(policy), address(0), address(0), uint256(0), dl));
        bytes32 digest = policy.digestOf(structHash);
        policy.proposeDigest(digest, dl);
        _approve(digest, 0);
        _approve(digest, 1);
        _approve(digest, 2);
        vm.warp(block.timestamp + DAY + 1);
        token.enroll(address(policy), address(0), address(0), 0, dl, "");
    }

    function _nonce() internal view returns (uint256) {
        return token.nonces(owner);
    }

    function _proposeAndApprove(uint256 amount, uint256 approvals) internal returns (uint256 dl) {
        dl = block.timestamp + DAY;
        bytes32 digest = policy.proposeTransfer(owner, recipient, amount, _nonce(), dl);
        for (uint256 i = 0; i < approvals; i++) _approve(digest, i);
    }

    // ---------- thresholds ----------

    function test_enrollNeededThreeApprovals() public {
        // Enrollment already happened in setUp with three approvals. Check the admin threshold is three.
        require(token.authenticatorOf(owner) == address(policy), "not enrolled on the policy");
        require(policy.tierFor(type(uint256).max - 1).threshold == 3, "admin tier threshold");
    }

    function test_smallTransferNeedsOneApproval() public {
        uint256 dl = _proposeAndApprove(5e18, 1);
        token.secureTransfer(owner, recipient, 5e18, _nonce(), dl, "");
        require(token.balanceOf(recipient) == 5e18, "small transfer did not execute");
    }

    function test_mediumTransferNeedsTwoApprovals() public {
        uint256 dl = block.timestamp + DAY;
        bytes32 digest = policy.proposeTransfer(owner, recipient, 500e18, _nonce(), dl);
        _approve(digest, 0);
        try token.secureTransfer(owner, recipient, 500e18, _nonce(), dl, "") {
            revert("executed with one approval");
        } catch {}
        _approve(digest, 1);
        token.secureTransfer(owner, recipient, 500e18, _nonce(), dl, "");
        require(token.balanceOf(recipient) == 500e18, "not executed with two approvals");
    }

    function test_largeTransferNeedsThreeApprovalsAndTheDelay() public {
        uint256 dl = block.timestamp + 2 * DAY;
        bytes32 digest = policy.proposeTransfer(owner, recipient, 5000e18, _nonce(), dl);
        _approve(digest, 0);
        _approve(digest, 1);
        _approve(digest, 2);
        try token.secureTransfer(owner, recipient, 5000e18, _nonce(), dl, "") {
            revert("executed before the cooling-off delay");
        } catch {}
        vm.warp(block.timestamp + DAY + 1);
        token.secureTransfer(owner, recipient, 5000e18, _nonce(), dl, "");
        require(token.balanceOf(recipient) == 5000e18, "not executed after the delay");
    }

    // ---------- refusals ----------

    function test_unproposedTransferRefused() public {
        uint256 dl = block.timestamp + DAY;
        try token.secureTransfer(owner, recipient, 1e18, _nonce(), dl, "") {
            revert("unproposed transfer executed");
        } catch {}
    }

    function test_tamperedAmountRefused() public {
        uint256 dl = _proposeAndApprove(5e18, 1);
        try token.secureTransfer(owner, recipient, 50e18, _nonce(), dl, "") {
            revert("approved 5 but executed 50");
        } catch {}
        require(token.balanceOf(recipient) == 0, "balance moved");
    }

    function test_nonVerifierApprovalRefused() public {
        uint256 dl = block.timestamp + DAY;
        bytes32 digest = policy.proposeTransfer(owner, recipient, 5e18, _nonce(), dl);
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(0xDEAD, digest);
        try policy.approve(digest, abi.encodePacked(r, s, v)) {
            revert("a non-verifier approved");
        } catch {}
    }

    function test_duplicateApprovalRefused() public {
        uint256 dl = block.timestamp + DAY;
        bytes32 digest = policy.proposeTransfer(owner, recipient, 500e18, _nonce(), dl);
        _approve(digest, 0);
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(keys[0], digest);
        try policy.approve(digest, abi.encodePacked(r, s, v)) {
            revert("the same verifier counted twice");
        } catch {}
    }

    function test_expiredProposalRefused() public {
        uint256 dl = block.timestamp + 60;
        bytes32 digest = policy.proposeTransfer(owner, recipient, 5e18, _nonce(), dl);
        vm.warp(block.timestamp + 120);
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(keys[0], digest);
        try policy.approve(digest, abi.encodePacked(r, s, v)) {
            revert("approved after expiry");
        } catch {}
        try token.secureTransfer(owner, recipient, 5e18, _nonce(), dl, "") {
            revert("expired transfer executed");
        } catch {}
    }

    function test_replayRefused() public {
        uint256 nonce = _nonce();
        uint256 dl = _proposeAndApprove(5e18, 1);
        token.secureTransfer(owner, recipient, 5e18, nonce, dl, "");
        try token.secureTransfer(owner, recipient, 5e18, nonce, dl, "") {
            revert("replay executed");
        } catch {}
        require(token.balanceOf(recipient) == 5e18, "replay moved balance");
    }

    // ---------- verifier set change ----------

    function test_switchToNewPolicyNeedsTheCurrentPolicyApprovals() public {
        uint256[5] memory newKeys;
        address[5] memory newVerifiers;
        for (uint256 i = 0; i < 5; i++) {
            newKeys[i] = 0x2000 + i;
            newVerifiers[i] = vm.addr(newKeys[i]);
        }
        MultiVerifier newPolicy = _policy(newVerifiers);

        uint256 dl = block.timestamp + 3 * DAY;
        bytes32 structHash = keccak256(abi.encode(token.SET_AUTH_TYPEHASH(), owner, address(newPolicy), _nonce(), dl));
        bytes32 digest = policy.digestOf(structHash);
        policy.proposeDigest(digest, dl);
        _approve(digest, 0);
        _approve(digest, 1);
        vm.warp(block.timestamp + DAY + 1);
        try token.setAuthenticator(owner, address(newPolicy), _nonce(), dl, "") {
            revert("switched with two approvals");
        } catch {}
        _approve(digest, 2);
        token.setAuthenticator(owner, address(newPolicy), _nonce(), dl, "");
        require(token.authenticatorOf(owner) == address(newPolicy), "authenticator not switched");
    }
}

/// The single-key path must behave exactly as before the ERC-1271 change.
contract EoaRegressionTest {
    Vm internal constant vm = Vm(VM_ADDR);

    function test_eoaDeviceStillEnrollsAndSpends() public {
        TwoFactorToken t = new TwoFactorToken("TwoFactorToken", "S", 1_000e18, 2 days);
        uint256 devKey = 0xD0;
        address dev = vm.addr(devKey);
        address recipient = vm.addr(0xBEEF);
        uint256 dl = block.timestamp + 3600;
        bytes32 enrollStruct = keccak256(abi.encode(t.ENROLL_TYPEHASH(), address(this), dev, address(0), address(0), uint256(0), dl));
        bytes32 enrollDigest = _digest(t, enrollStruct);
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(devKey, enrollDigest);
        t.enroll(dev, address(0), address(0), 0, dl, abi.encodePacked(r, s, v));

        bytes32 tStruct = keccak256(abi.encode(t.TRANSFER_TYPEHASH(), address(this), recipient, uint256(7e18), uint256(1), dl));
        (v, r, s) = vm.sign(devKey, _digest(t, tStruct));
        t.secureTransfer(address(this), recipient, 7e18, 1, dl, abi.encodePacked(r, s, v));
        require(t.balanceOf(recipient) == 7e18, "EOA path broken");
    }

    function _digest(TwoFactorToken t, bytes32 structHash) internal view returns (bytes32) {
        bytes32 domainSep = keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes("TwoFactorToken")), keccak256(bytes("1")), block.chainid, address(t)));
        return keccak256(abi.encodePacked("\x19\x01", domainSep, structHash));
    }
}
