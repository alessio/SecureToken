// SPDX-License-Identifier: CC0-1.0
pragma solidity ^0.8.24;

import {IERC1271} from "@openzeppelin/contracts/interfaces/IERC1271.sol";
import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";
import {TwoFactorToken} from "./TwoFactorToken.sol";

/// Enterprise verification policy: M-of-N approvals with amount tiers and cooling-off delays.
///
/// An enterprise account enrolls this contract as its authenticator. The token then asks this contract
/// (ERC-1271) whether a digest is approved. A digest is approved when:
///   - it was proposed (proposeTransfer computes the digest itself, so the amount is bound to it;
///     proposeDigest is for enroll and role changes, which are not amount-based),
///   - at least `threshold(amount)` distinct verifiers have approved it (each signs the digest),
///   - the tier's delay has passed since the proposal, and
///   - the proposal has not expired.
///
/// Verifiers are device keys (phone apps) or MPC wallets: each signs the digest, and this contract checks it.
/// Changing the verifier set is done by deploying a new policy and switching the account's authenticator
/// with a policy-approved SetAuthenticator. Nothing here can be changed by a single key.
contract MultiVerifier is IERC1271 {
    struct Tier {
        /// Applies to amounts strictly below this value. The last tier must use type(uint256).max.
        uint256 upTo;
        uint8 threshold;
        /// Seconds after proposal before the digest can be approved for use.
        uint32 delay;
    }

    struct Proposal {
        uint256 amount;
        uint64 proposedAt;
        uint64 expiresAt;
        uint8 threshold;
        uint32 delay;
        uint8 approvals;
        bool exists;
    }

    TwoFactorToken public immutable token;
    /// The token's EIP-712 domain separator, read from the token at deployment (never assumed).
    bytes32 public immutable domainSeparator;
    address[] public verifiers;
    mapping(address => bool) public isVerifier;
    Tier[] public tiers;

    mapping(bytes32 => Proposal) public proposals;
    mapping(bytes32 => mapping(address => bool)) public approvedBy;

    bytes4 private constant MAGIC = 0x1626ba7e;

    error BadVerifierSet();
    error BadTiers();
    error NotVerifier();
    error AlreadyApproved();
    error NoProposal();
    error ProposalExists();
    error ProposalExpired();
    error Expired();
    error BadSignature();

    event Proposed(bytes32 indexed digest, uint256 amount, uint64 expiresAt);
    event Approved(bytes32 indexed digest, address indexed verifier, uint8 approvals);

    constructor(TwoFactorToken token_, address[] memory verifiers_, Tier[] memory tiers_) {
        token = token_;
        domainSeparator = _readDomainSeparator(token_);
        if (verifiers_.length == 0 || verifiers_.length > 32) revert BadVerifierSet();
        for (uint256 i = 0; i < verifiers_.length; i++) {
            address v = verifiers_[i];
            if (v == address(0) || isVerifier[v]) revert BadVerifierSet();
            isVerifier[v] = true;
            verifiers.push(v);
        }
        if (tiers_.length == 0) revert BadTiers();
        uint256 prev = 0;
        for (uint256 i = 0; i < tiers_.length; i++) {
            Tier memory t = tiers_[i];
            if (t.threshold == 0 || t.threshold > verifiers_.length) revert BadTiers();
            if (i > 0 && t.upTo <= prev) revert BadTiers();
            prev = t.upTo;
            tiers.push(t);
        }
        if (prev != type(uint256).max) revert BadTiers();
    }

    function verifierCount() external view returns (uint256) {
        return verifiers.length;
    }

    /// The tier that applies to an amount. Non-transfer proposals use the last (highest) tier.
    function tierFor(uint256 amount) public view returns (Tier memory) {
        for (uint256 i = 0; i < tiers.length; i++) {
            if (amount < tiers[i].upTo) return tiers[i];
        }
        return tiers[tiers.length - 1];
    }

    /// Digest of a SecureTransfer, computed the same way as the token does.
    function transferDigest(address from, address to, uint256 amount, uint256 nonce, uint256 deadline)
        public
        view
        returns (bytes32)
    {
        bytes32 structHash = keccak256(abi.encode(token.TRANSFER_TYPEHASH(), from, to, amount, nonce, deadline));
        return _hashTypedData(structHash);
    }

    /// Propose a transfer. The digest is computed here, so the approved amount is the amount that executes.
    function proposeTransfer(address from, address to, uint256 amount, uint256 nonce, uint256 deadline) external returns (bytes32 digest) {
        if (deadline <= block.timestamp) revert Expired();
        digest = transferDigest(from, to, amount, nonce, deadline);
        _propose(digest, amount, deadline, tierFor(amount));
    }

    /// Propose any other digest (enroll, SetAuthenticator, SetGuardian, SetBackup). Uses the last tier.
    function proposeDigest(bytes32 digest, uint256 deadline) external {
        if (deadline <= block.timestamp) revert Expired();
        _propose(digest, 0, deadline, tiers[tiers.length - 1]);
    }

    function _propose(bytes32 digest, uint256 amount, uint256 deadline, Tier memory t) internal {
        if (proposals[digest].exists) revert ProposalExists();
        proposals[digest] = Proposal({
            amount: amount,
            proposedAt: uint64(block.timestamp),
            expiresAt: uint64(deadline),
            threshold: t.threshold,
            delay: t.delay,
            approvals: 0,
            exists: true
        });
        emit Proposed(digest, amount, uint64(deadline));
    }

    /// A verifier approves a proposal by signing its digest. Anyone may relay the signature.
    function approve(bytes32 digest, bytes calldata sig) external {
        Proposal storage p = proposals[digest];
        if (!p.exists) revert NoProposal();
        if (block.timestamp > p.expiresAt) revert ProposalExpired();
        address signer = ECDSA.recover(digest, sig);
        if (!isVerifier[signer]) revert NotVerifier();
        if (approvedBy[digest][signer]) revert AlreadyApproved();
        approvedBy[digest][signer] = true;
        p.approvals += 1;
        emit Approved(digest, signer, p.approvals);
    }

    /// ERC-1271. The signature argument is ignored: approvals are recorded on chain, so they cannot be
    /// replayed as signatures. Returns the magic value only when the digest is fully approved and usable.
    function isValidSignature(bytes32 digest, bytes memory) external view returns (bytes4) {
        Proposal storage p = proposals[digest];
        if (!p.exists) return 0xffffffff;
        if (block.timestamp > p.expiresAt) return 0xffffffff;
        if (p.approvals < p.threshold) return 0xffffffff;
        if (block.timestamp < uint256(p.proposedAt) + p.delay) return 0xffffffff;
        return MAGIC;
    }

    /// Builds the same domain separator the token uses, from the token's own eip712Domain().
    function _readDomainSeparator(TwoFactorToken t) internal view returns (bytes32) {
        (, string memory name, string memory version, uint256 chainId, address verifying, , ) = t.eip712Domain();
        require(verifying == address(t), "domain not bound to the token");
        return keccak256(abi.encode(
            keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
            keccak256(bytes(name)),
            keccak256(bytes(version)),
            chainId,
            verifying
        ));
    }

    function _hashTypedData(bytes32 structHash) internal view returns (bytes32) {
        return keccak256(abi.encodePacked("\x19\x01", domainSeparator, structHash));
    }

    /// Digest for any struct hash, for proposeDigest callers that build the struct off chain.
    function digestOf(bytes32 structHash) external view returns (bytes32) {
        return _hashTypedData(structHash);
    }
}
