# Tasks: mobile poc

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (MP-001, MP-002, ...).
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
### MP-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### MP-003 [rule] Keep PoC-only storage warning visible and never log/memoize keys
- Source: `docs/plans/0003-poc-bundle.md` §2 A2, `CLAUDE.md` §4 (2026-12-16)
- Detail: Browser storage cannot match hardware Keystore/Secure Enclave or guarantee memory zeroisation. Every screen must display the PoC-only testnet warning, and no key/seed/passphrase may ever be logged or memoized.
- Status: open

### MP-002 [rule] Reuse packages/authenticator-core without duplicating core.mjs
- Source: `docs/plans/0001-secure-erc20-import.md` §1.5, `docs/plans/0003-poc-bundle.md` (2026-12-16)
- Detail: `apps/mobile-poc/` must import EIP-712 validation, summary rendering, signing, and the shared transport codec from `packages/authenticator-core` rather than copying `core.mjs`.
- Status: open

### MP-001 [decision] Camera QR needs HTTPS and a paste fallback for CI/HTTP
- Source: `docs/plans/0003-poc-bundle.md` §2 A3, #75 approval (2026-12-16)
- Detail: Browsers restrict `getUserMedia` camera access to HTTPS or `localhost`. Keep copy/paste fallback in `apps/mobile-poc/` so headless E2E and local HTTP tests always work.
- Status: open

## Closed
