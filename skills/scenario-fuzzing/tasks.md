# Tasks: scenario fuzzing

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (FZ-001, FZ-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing practice to follow on every task
  - `gap`: a known weakness in the code, tooling or docs
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### FZ-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### FZ-003 [rule] Never memoize keys or seeds in fuzz campaigns
- Source: `CLAUDE.md` §4, `docs/plans/0003-poc-bundle.md` §2 A5 (2026-12-16)
- Detail: Only memoize pure, secret-free inputs/outputs (e.g. deterministic bad-input structural checks using public vectors or non-secret schemas). Any test key or mnemonic must stay outside `@memoize` inputs/outputs.
- Status: open

### FZ-002 [rule] Every fuzz failure must print a deterministic replay seed and step
- Source: `skills/coding-standards-and-testing/SKILL.md`, `docs/plans/0003-poc-bundle.md` (2026-12-16)
- Detail: Use `mulberry32(seed)` and accept `run <seed> <iters>` on the CLI so any LLM or CI job can reproduce a crash or unexpected `eth_sendTransaction` deterministically.
- Status: open

### FZ-001 [gap] Off-chain QR/core parsers and EIP-1193 flows lack bad-input fuzzing
- Source: `docs/mobile_authenticator_design.md` §9.5, `packages/e2e-js/fuzz.js` (2026-12-16)
- Detail: Existing `packages/e2e-js/fuzz.js` fuzzes on-chain contract calls only. `P3.C1` and `P3.C2` fill this gap across `transport.mjs`, `core.mjs`, `device-app.mjs`, and `flows.mjs`.
- Status: open

## Closed
