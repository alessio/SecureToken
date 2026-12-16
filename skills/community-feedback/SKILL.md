---
name: community-feedback
description: Stage 3 of the TwoFactorToken flow - stress-testing the design in public before standardising it - preparing the Ethereum Magicians post, testnet demo and targeted reviews, the open design questions (recovery delay default, custodial exchanges, device lost before enrollment, ERC-1271 authenticators), and recording feedback, decisions and rejections in docs/feedback. Use when drafting outreach material, logging or triaging feedback, or deciding whether feedback supports the design.
---

# Community feedback (Stage 3)

Read `tasks.md` in this folder first. Stage 3 starts when Stage 2's exit criteria are met (the `development-flow` gate). Starting earlier on a console demo needs an owner decision recorded on #63 (DF-003).

## Channels

- An Ethereum Magicians thread with the flow guide and the testnet addresses from `deployments/`.
- A testnet demo for wallet and security researchers.
- Targeted review from multisig and recovery-focused teams.

Threads draft the posts in `docs/feedback/`. **Posting and contacting people is the owner's action**: draft, then stop and ask.

## Questions to answer

1. Is a 2-day minimum recovery delay with doubling vetoes the right default?
2. How should custodial exchange addresses be handled, given they stay Locked until operators enroll?
3. Is there a safe rescue path for a device lost before enrollment, or is permanent lock accepted?
4. Authenticators that are contracts: the canonical token already has an ERC-1271 path (with the EIP-7702 question in #7). Ask whether it should stay in the core or become optional.

## Recording feedback

- One file per round: `docs/feedback/<yyyy-mm>-round-<n>.md`, with source links, the point, the response and the outcome (accepted / rejected / open).
- Each accepted point becomes a `type:proposal` issue for the Adviser. Each rejected point keeps its reason in the summary.
- Never paste private messages without the sender's consent. Link public posts instead.

## Exit criteria

A written summary of feedback, accepted changes applied to the contract and app (which restarts the flow at Stage 1), and rejected points documented with reasons. The Adviser records the "feedback supports the design?" decision on the stage issue.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for this stage, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
