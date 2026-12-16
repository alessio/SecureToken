---
name: poc-bundle
description: "Coordination and parallel multi-LLM execution runbook for Plan 0003 (issue #75) - delivering the bare-minimum PoC bundle (MetaMask integration, mobile authenticator PWA, bad-input scenario fuzzing) in releases/v0.2.0-poc/ once Plan 0002 (#60) finishes. Covers Wave 0-2 sequencing, disjoint file ownership across concurrent Claude/Gemini/Codex worktrees, TDD/CI gates, and release packaging. Use when planning, executing, coordinating, or reviewing any Plan 0003 spec or building the PoC bundle."
---

# PoC bundle (Plan 0003)

Read `tasks.md` in this folder first, plus `docs/plans/0003-poc-bundle.md` and `CLAUDE.md`. Load the track skill for the work you own: `metamask-integration`, `mobile-poc`, or `scenario-fuzzing`, along with `business-logic`, `coding-standards-and-testing`, and `best-practice`.

## Entry gate and assumptions

- **Gate:** Starts once Plan 0002 (`#60`) finishes (or earlier only if the owner triggers the Stage 1 `#61` + `#50` fast-path on `#75`).
- **Scope:** Bare-minimum PoC only — static EIP-6963 MetaMask console (`apps/console/`), standalone mobile web/PWA authenticator (`apps/mobile-poc/`), and off-chain/integration bad-input fuzzing (`packages/fuzz-scenarios/`). Native app builds, hardware wallets, and audits remain out of scope (`#15`).
- **Mandatory notice:** Every UI, README, and `releases/v0.2.0-poc/RELEASE.md` carries: **research code, not audited, testnet only**.

## Parallel multi-LLM execution (Waves 0 -> 1 -> 2)

Never let two concurrent threads edit the same file. Every agent works in its own `git worktree` and branch (`poc/<spec-id>`) and edits **only** its spec's owned paths:

| Wave | Spec | Exclusive owned paths | Read-only dependencies |
|---|---|---|---|
| **0** | `P3.0` | `package.json`, `package-lock.json` (Lockfiles workflow), `packages/authenticator-core/package.json`, `apps/mobile-poc/package.json`, `packages/fuzz-scenarios/package.json` | `apps/console/src/transport.mjs`, `deployments/` |
| **1** | `P3.A1` | `apps/console/scripts/site.mjs`, `apps/console/src/contract.mjs`, `apps/console/test/contract.test.mjs` | `deployments/`, `packages/authenticator-core` |
| **1** | `P3.A2` | `apps/console/web/index.html`, `apps/console/web/app.mjs`, `apps/console/src/flows.mjs`, `apps/console/test/flows.e2e.test.mjs` | `apps/console/src/contract.mjs`, `apps/console/src/discovery.mjs` |
| **1** | `P3.B1` | `apps/mobile-poc/{index.html,app.mjs,vault.mjs,manifest.webmanifest}`, `apps/mobile-poc/test/vault.test.mjs` | `packages/authenticator-core` |
| **1** | `P3.B2` | `apps/mobile-poc/qr.mjs`, `apps/mobile-poc/test/qr.test.mjs` | `packages/authenticator-core` (`transport.mjs`, `vectors/vectors.json`) |
| **1** | `P3.C1` | `packages/fuzz-scenarios/src/fuzz-core.mjs`, `packages/fuzz-scenarios/test/fuzz-core.test.mjs` | `packages/authenticator-core` |
| **1** | `P3.C2` | `packages/fuzz-scenarios/src/fuzz-flows.mjs`, `packages/fuzz-scenarios/test/fuzz-flows.test.mjs` | `apps/console/src/flows.mjs`, `tools/test-chain` |
| **2** | `P3.D1` | `apps/console/scripts/e2e.mjs`, `.github/workflows/ci.yml`, `tools/ci/baselines.json` | Wave 1 outputs |
| **2** | `P3.D2` | `releases/v0.2.0-poc/`, `scripts/build-poc-bundle.mjs` | `P3.D1`, `deployments/sepolia/` |
| **2** | `P3.D3` | Owner action (no repo code changes) | `releases/v0.2.0-poc/` |

## Model routing & handoff rules

- **Wave 0 (`P3.0`), Track C (`P3.C1`, `P3.C2`), and all PR reviews:** high-reasoning models (e.g. Claude Opus, Gemini Neon). Reviewers must be a separate thread from the implementer.
- **Wave 1 (`P3.A1`, `P3.A2`, `P3.B1`, `P3.B2`) and Wave 2 (`P3.D1`, `P3.D2`):** fast implementation models (e.g. Claude Sonnet, Gemini Carbon/Hydrogen, Codex).
- **Strict TDD & CI:** Every spec issue defines tests up front, commits failing tests before implementation, and closes one `type:spec` issue (`Closes #N`).
- **Interface changes:** If a Wave 1 agent hits a missing or broken Wave 0 contract, stop and comment `` `@adviser` `` with `role:adviser` on the issue rather than editing another spec's files.
- **Dependency pins:** Any new JS dependency needs an explicit reason in the PR and exact pinning (`save-exact=true`), checked by `python3 tools/deps/check_pins.py`. Lockfiles regenerate only via the Lockfiles workflow.

## Release bundle layout (`releases/v0.2.0-poc/`)

- `releases/v0.2.0-poc/RELEASE.md`: research-only notice, checklist (`skills/best-practice/SKILL.md`), linked Sepolia deployment record, known PoC limits, and owner smoke-test runbook.
- `releases/v0.2.0-poc/artefacts/`: static `console/` and `mobile-poc/` build outputs plus `SHA256SUMS` covering every released file.
- Owner-only actions (`P3.D3`): serving over HTTPS/localhost, running real MetaMask + phone camera QR against Sepolia, and tagging `v0.2.0-poc`.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for Plan 0003, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
