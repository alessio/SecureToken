---
name: development-flow
description: The four-stage path that takes TwoFactorToken from research code to an Ethereum standard - testnet contract, mobile authenticator app, community feedback, EIP - with the gate between each stage, the iterate loop, the risks carried through every stage, and where each stage's outputs live (contracts/script, deployments/, releases/, artefacts/, docs/feedback, docs/eip). Use when planning or sequencing stage work, deciding whether a stage's exit criteria are met, or asking which stage a task belongs to.
---

# Development flow

The source is `docs/guide/twofactortoken-flow.md`. The plan that tracks it is `docs/plans/0002-development-flow.md` (issue #60; stage issues #61 to #64). Read `tasks.md` in this folder first.

```
research design → 1 testnet contract → 2 mobile app → 3 community feedback → feedback supports the design?
                        ↑                                                     no ┘        yes ↓
                        └──────────────────────── iterate ─────────────────────┘    4 EIP proposal → standards track
```

## Stages, skills and outputs

| Stage | Skill | Outputs (committed) | Exit criteria (summary) |
|---|---|---|---|
| 1. Contract on testnet | `testnet-deployment` | `contracts/script/`, `deployments/<network>/`, `releases/<version>/` | Locked, Enrolled and Recovering covered by tests on testnet. Replay, deadline and collision cases revert. Research-only notice in the repo. |
| 2. Mobile authenticator | `mobile-authenticator` | `apps/mobile/`, `packages/authenticator-core/`, `ports/` | Enroll, spend, disable and recover without exporting the device key. App and contract agree on every signed layout. |
| 3. Community feedback | `community-feedback` | `docs/feedback/` | Written summary. Accepted changes applied. Rejected points documented with reasons. |
| 4. EIP proposal | `eip-proposal` | `docs/eip/` | Reference implementation, security considerations (enrollment theft window, lock-in limits), moving through EIP review. |

Generated build output goes to `artefacts/` (gitignored). Only the files chosen for a release are copied into `releases/<version>/artefacts/` with checksums.

## Gates

- A stage starts only when the previous stage's exit criteria are met and recorded on its stage issue. The Reviewer checks the evidence, the Adviser records the gate decision.
- Stage 3's outcome decides the branch. If feedback does not support the design, the Adviser opens a proposal with the accepted changes, and the flow restarts at Stage 1 with a new release version.
- Work inside a stage still follows CLAUDE.md: proposal → plan → specs → PR → review → merge, one spec per PR, TDD.

## Actions only the owner takes

These are outward-facing or need the owner's keys or accounts. Threads prepare them, then stop and ask:

- Broadcasting any transaction to a public network (deploy, walkthrough), and verifying source on a block explorer.
- Editing `deploy.env.example` beyond placeholder names, and anything in `.env` (Claude is denied reading `.env` files).
- Funding the deployer, and holding its key, RPC URL and explorer API key.
- Publishing to the App Store or Google Play (test builds included).
- Posting on Ethereum Magicians, contacting other teams, and opening the pull request on ethereum/ERCs (EP-001).

## Risks carried through every stage

Keep these visible in every stage's docs and in every release note:

1. The code is unaudited. Nothing holds real value without an independent audit (#15). Testnet only.
2. A wallet-key thief who acts before the owner enrolls can enroll their own device. The app pushes enrollment right after first receipt (Stage 2). The pending-enrollment research (#13) is the contract-side answer.
3. A device lost before enrollment leaves the tokens Locked for ever under the current design (Stage 3 question).
4. Authenticator kinds: see `tasks.md` DF-001. The canonical contract already accepts ERC-1271 authenticators.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for the flow, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
