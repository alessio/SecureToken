---
name: eip-proposal
description: Stage 4 of the TwoFactorToken flow - formalising the signed-transfer and 2FA-enrollment pattern as a Standards Track ERC - drafting in docs/eip, separating the required core (disabled plain transfers, device-signed secureTransfer, enrollment state) from optional roles (backup key, guardian recovery), the required sections (security considerations, reference implementation, test cases), and the Draft, Review, Last Call process. Use when drafting or editing the EIP, or preparing its submission.
---

# EIP proposal (Stage 4)

Read `tasks.md` in this folder first. Stage 4 starts only after the Stage 3 gate says the feedback supports the design.

## Draft layout

The draft lives at `docs/eip/erc-draft-twofactor.md` and follows the current EIP template from ethereum/ERCs (check the template there before drafting; it changes). Sections: Abstract, Motivation, Specification, Rationale, Backwards Compatibility, Test Cases, Reference Implementation, Security Considerations, Copyright (CC0).

## Specification split

- **Required core:** plain `transfer` and `transferFrom` disabled, device-signed `secureTransfer`, enrollment state (Locked / Enrolled), the EIP-712 types, nonce and deadline rules.
- **Optional extensions:** backup key, guardian recovery with a doubling delay and bounded veto. Whether ERC-1271 authenticators are core or optional is open (DF-001); it is settled by the Stage 3 gate.
- Use RFC 2119 keywords only in the Specification. Every MUST has a test in the reference test suite.

## Security considerations must cover

- The window in which a wallet-key thief can enroll before the owner.
- Lock-in: a device lost before enrollment, and custodial addresses.
- Signature malleability (high-s rejection), replay across chains (the domain) and nonces.
- Contract authenticators and EIP-7702 delegation, if ERC-1271 stays in.
- The audit status of the reference implementation.

## Supporting material

EIP-1 discourages external links, so the reference implementation and test cases go into the proposal's own assets folder in ethereum/ERCs, copied from a tagged release in `releases/`. The testnet deployments (`deployments/`) and the feedback summary (`docs/feedback/`) are cited in the Ethereum Magicians discussion, not linked from the draft. Check EIP-1's current link rules before drafting.

## Process

1. Draft in this repo through the normal spec → PR → review flow.
2. **Owner actions:** opening the pull request on ethereum/ERCs, posting the Ethereum Magicians discussion link, and presenting at an editors' review. Threads prepare the text and stop.
3. Track the Draft → Review → Last Call status on the Stage 4 issue, and bring editor feedback back as specs.

## Exit criteria

The EIP has a reference implementation and a security considerations section covering the enrollment theft window and lock-in limits, and is moving through review.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for this stage, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
