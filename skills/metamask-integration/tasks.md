# Tasks: metamask integration

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (MM-001, MM-002, ...).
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
### MM-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### MM-003 [rule] Keep ?testwallet=1 local-only and retain paste fallback for headless E2E
- Source: `apps/console/README.md`, `docs/plans/0003-poc-bundle.md` §2 A3/A4 (2026-12-16)
- Detail: Headless Chromium CI cannot run the real MetaMask browser extension or a physical camera. Keep `?testwallet=1` restricted to local anvil and keep textarea paste fallback alongside camera QR scanning.
- Status: open

### MM-002 [decision] Static EIP-6963 web console instead of a MetaMask Snap
- Source: `docs/metamask_integration_design.md` §10 Q1, #75 approval (2026-12-16)
- Detail: PoC targets a static web console (`apps/console/`) pinned to a deployment JSON rather than a MetaMask Snap so the bundle ships quickly without Snap review.
- Status: open

### MM-001 [gap] Console currently hardcodes local chain 1337 and lacks recovery/rotation UI
- Source: `apps/console/scripts/site.mjs`, `apps/console/web/app.mjs` (2026-12-16)
- Detail: `P3.A1` adds deployment JSON loading (Sepolia + anvil) and live account/recovery state reading; `P3.A2` adds rotation, `cancelRecovery`, `executeRecovery`, wallet event listeners, and response QR camera scanning.
- Status: open

## Closed
