# Tasks: poc bundle

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (PO-001, PO-002, ...).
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
### PO-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### PO-003 [rule] Disjoint file ownership is mandatory in Wave 1
- Source: `docs/plans/0003-poc-bundle.md` §3, owner multi-LLM parallel prompt (2026-12-16)
- Detail: Wave 0 (`P3.0`) freezes shared workspace `package.json`, `package-lock.json`, and shared `transport.mjs` exports before Wave 1 begins. Wave 1 agents must never edit files outside their spec's owned paths; escalate contract changes to `@adviser`.
- Status: open

### PO-002 [decision] Mobile PoC is a static PWA; MetaMask PoC is a static EIP-6963 web console
- Source: #75 comment "Key assumptions approved" (2026-12-16)
- Detail: To ship a runnable PoC bundle without #15 hardware/Xcode/store delays, `apps/mobile-poc/` ships as a static Mobile PWA with explicit PoC-only banners, and `apps/console/` stays a static dapp (not a MetaMask Snap).
- Status: open

### PO-001 [rule] Execute after Plan 0002 (#60) unless owner triggers Stage 1 fast-path
- Source: `docs/plans/0003-poc-bundle.md` §2, #75 (2026-12-16)
- Detail: Hard technical prerequisites are Stage 1 (`#61`, verified Sepolia deployment record in `deployments/sepolia/`) and `#50` (`S1.5c`, anvil in `apps/console` and `packages/authenticator-core`). By default Plan 0003 stays queued behind Plan 0002 (`#60`).
- Status: open

## Closed
