# Plan 0003: Bare-minimum PoC bundle (MetaMask, mobile authenticator, scenario fuzzing)

**Issue:** #75. **Status:** assumptions approved (2026-12-16, `#75`); started on 2026-12-27 by owner decision on `#75`, without waiting for Plan 0002 / `#60` to finish. `#61` is still needed for the release bundle (P3.D2).
**Skills:** `poc-bundle` (coordinator), `metamask-integration` (Track A), `mobile-poc` (Track B), `scenario-fuzzing` (Track C).
**Goal:** Ship a bare-minimum, checksummed proof-of-concept bundle (`releases/v0.2.0-poc/`) as quickly as possible after Plan 0002 completes, delivering:
1. Proof-of-concept MetaMask integration (`apps/console/`)
2. Proof-of-concept Mobile authenticator (`apps/mobile-poc/`)
3. Bad-input scenario fuzzing (`packages/fuzz-scenarios/`)

Work is organized into file-disjoint specs across waves so Claude and other LLMs/agents can execute in parallel with zero merge conflicts.

---

## 1. Starting point vs. gaps

| Deliverable | Already in repo | Missing for a releasable PoC bundle |
|---|---|---|
| MetaMask integration | `apps/console/`: EIP-6963 `io.metamask` discovery (`discovery.mjs`), `enroll` / `secureTransfer` / `disable` (`flows.mjs`), QR text codec (`transport.mjs`), local chain + headless `?testwallet=1` E2E (`e2e.mjs`) | Deployment config loader from `deployments/<network>/` (Sepolia or local anvil), live on-chain state & recovery UI (`Locked`/`Enrolled`/`Recovering`, `cancelRecovery`, `executeRecovery`, rotate), MetaMask `accountsChanged`/`chainChanged` handling, camera QR scan of `twofa:sig:1:` |
| Mobile authenticator | `packages/authenticator-core/`: EIP-712 core + cross-platform `vectors.json`; `apps/console/web/phone.html` (paste-only stand-in); uncompiled `KeyVault.kt` / `KeyVault.swift` stubs | Standalone installable mobile web/PWA PoC runnable on any phone browser alongside desktop MetaMask, camera QR scanner (`twofa:req:1:`) + scannable QR output (`twofa:sig:1:`), local PoC key storage + pairing address QR, pinned Sepolia allowlist |
| Scenario fuzzing (bad inputs) | `packages/e2e-js/fuzz.js` (on-chain contract state fuzzer); 17 unit tests in `packages/authenticator-core/test/core.test.mjs` | Deterministic seeded fuzzing of off-chain parsers (`transport.mjs`), policy/summary/XSS boundaries (`core.mjs`, `device-app.mjs`), and fault-injected MetaMask/console flows (`flows.mjs` + faulty EIP-1193 provider + anvil) |

---

## 2. Documented assumptions

1. **Plan 0002 exit state (and fast-path option):**
   - Assumes Plan 0002 (`#60`) has completed: Stage 1 (`#61`) has a verified Sepolia deployment record in `deployments/sepolia/`, Stage 3 (`#63`) feedback changes (if any) have settled, and Stage 4 (`#64`) EIP-712 schemas/domain are frozen.
   - *Fast-path note:* Technically only Stage 1 (`#61`, Sepolia deployment record + verified ABI) and `#50` (`S1.5c`, anvil in `apps/console` and `packages/authenticator-core`) are hard technical prerequisites. The owner may choose to start Plan 0003 right after Stage 1 if a PoC is needed before Stages 2–4 finish.
2. **Bare-minimum mobile authenticator = standalone Mobile PWA (`apps/mobile-poc/`), not native App Store/Play Store builds:**
   - Native Android/iOS builds, Xcode, physical biometrics (`KeyVault.kt`/`KeyVault.swift`), and store submissions are out-of-environment (`#15`) and add weeks of toolchain/review lead time.
   - A self-contained static PWA built on `packages/authenticator-core` runs immediately on any iOS or Android browser over HTTPS (or `localhost`), pairs with desktop MetaMask over QR, and uses the exact contract EIP-712 types.
   - **Key-storage trade-off:** The PoC stores the secp256k1 device key in browser-local storage (optionally passphrase-wrapped with WebCrypto AES-GCM; using BIP-39 24-word derivation if `#11` has landed, otherwise a generated secp256k1 key) and displays a persistent **"PoC ONLY — NOT hardware Keystore/Secure Enclave; testnet tokens only"** banner. Hardware-backed biometrics remain Plan 0002 Stage 2 scope (`#62`).
3. **QR transport & HTTPS/paste fallback:**
   - Reuses `twofa:req:1:` and `twofa:sig:1:` (`apps/console/src/transport.mjs`).
   - Browser camera access requires HTTPS (or `localhost`), so every QR flow retains copy/paste text fallback for HTTP/headless E2E.
   - Any browser QR dependency added must be exact-pinned (`tools/deps/check_pins.py`) via the Lockfiles workflow (or use native `BarcodeDetector` + minimal vendored/zero-dep decoder).
4. **MetaMask integration = pinned static dapp (not a MetaMask Snap):**
   - Per `docs/metamask_integration_design.md` §10, a static EIP-6963 web console is faster to ship and avoids Snap approval overhead.
   - Real MetaMask browser extension signing and real phone camera verification are owner-only smoke checks (`#15`, `development-flow` DF-002).
5. **Bad-input fuzzing targets off-chain & integration boundaries:**
   - Because on-chain invariants are already covered by Foundry, Echidna, and `packages/e2e-js/fuzz.js`, Plan 0003 fuzzes malformed QR/JSON encodings, prototype pollution, type confusion, domain/deadline/amount tampering, HTML/XSS injection in approval summaries, and faulty EIP-1193 provider/wallet responses using deterministic seeded PRNG (`mulberry32`) for exact replay.
   - Pure deterministic test helpers may use `tools/memo`, **never** passing private keys, seeds, or mnemonics as memo inputs or outputs (`CLAUDE.md` §4).
6. **Research-only status & owner-only gates:**
   - Every UI page, README, and `releases/v0.2.0-poc/RELEASE.md` displays **research code, not audited, testnet only**.
   - Public deployments, hosting, and release tagging remain owner-only actions (`CLAUDE.md` §6).

---

## 3. Parallel execution waves & disjoint file ownership

Specs are split into **Waves 0 → 1 → 2**. Every spec inside a wave owns a **strictly disjoint set of files** so multiple LLMs (Claude, Gemini, Codex, etc.) can work concurrently in separate git worktrees without merge conflicts.

The ownership tables below point to the spec issues: P3.0 is `#122`, then P3.A1 `#123`, P3.A2 `#124`, P3.B1 `#125`, P3.B2 `#126`, P3.C1 `#127` and P3.C2 `#128`. **Where a table and its spec issue differ, the spec issue wins.**

```
Wave 0:  [P3.0 Interfaces, workspace skeletons & lockfiles]
            │
            ├─── Wave 1 (up to 6 parallel agents/LLMs, zero shared files) ───┐
            │                                                                │
            ├─ Track A (MetaMask):     P3.A1 (Network/state) ──┐             │
            │                          P3.A2 (UI/QR/recovery) ─┼─┐           │
            ├─ Track B (Mobile PoC):   P3.B1 (PWA/vault/UI)  ──┤ │           │
            │                          P3.B2 (QR scan/gen)   ──┼─┼─► Wave 2  │
            └─ Track C (Bad-Input Fuzz): P3.C1 (Core/QR fuzz) ─┤ │   [P3.D1 E2E + CI]
                                         P3.C2 (Flow/RPC fuzz)─┘ │       │
                                                                 │   [P3.D2 Bundle v0.2.0-poc]
                                                                 │       │
                                                                 └─► [P3.D3 Owner smoke test]
```

### Wave 0: Interface & Workspace Freeze (1 PR, prerequisite)

| Spec | Owns | Delivers |
|---|---|---|
| **P3.0** | `package.json`, `package-lock.json` (via Lockfiles), `packages/authenticator-core/package.json`, `apps/mobile-poc/package.json`, `packages/fuzz-scenarios/package.json` | Register `apps/mobile-poc` and `packages/fuzz-scenarios` npm workspaces; export `transport.mjs` (or shared `twofa:req:1:` / `twofa:sig:1:` codec) from `packages/authenticator-core` so both `apps/console` and `apps/mobile-poc` share one codec; freeze `deployments/<network>/*.json` consumer contract and `tools/ci/baselines.json` job IDs. |

### Wave 1: Six Parallel Specs (Zero Overlapping Files)

#### Track A — MetaMask Console PoC
| Spec | Owns (exclusive write) | Read-only deps | Acceptance / Tests first |
|---|---|---|---|
| **P3.A1** | `apps/console/scripts/site.mjs`, `apps/console/src/contract.mjs`, `apps/console/test/contract.test.mjs` | `deployments/`, `packages/authenticator-core` | Read `deployments/<network>/*.json` to generate `config.js` (Sepolia or local anvil); read `accountState` (`authenticatorOf`, `guardianOf`, `backupOf`, `nonces`, `pendingRecovery`, `vetoCount`); test missing/malformed deployment JSON rejection. |
| **P3.A2** | `apps/console/web/index.html`, `apps/console/web/app.mjs`, `apps/console/src/flows.mjs`, `apps/console/test/flows.e2e.test.mjs` | `apps/console/src/contract.mjs`, `apps/console/src/discovery.mjs` | Handle MetaMask `accountsChanged` / `chainChanged` / `4902` / `4001`; add `rotate` (`setAuthenticator`), `cancelRecovery` (wallet veto), `executeRecovery` flows; add camera QR scan for `twofa:sig:1:` with paste fallback; escape all rendered fields. |

#### Track B — Mobile Authenticator PoC
| Spec | Owns (exclusive write) | Read-only deps | Acceptance / Tests first |
|---|---|---|---|
| **P3.B1** | `apps/mobile-poc/index.html`, `apps/mobile-poc/app.mjs`, `apps/mobile-poc/vault.mjs`, `apps/mobile-poc/manifest.webmanifest`, `apps/mobile-poc/test/vault.test.mjs` | `packages/authenticator-core` | Local PoC key generation/storage (optional WebCrypto passphrase wrap; no key export/logging); pairing address display + QR; full approval summary for all 5 EIP-712 types + recovery status notice; strict pinned allowlist check. |
| **P3.B2** | `apps/mobile-poc/qr.mjs`, `apps/mobile-poc/test/qr.test.mjs` | `packages/authenticator-core` (`transport.mjs`, `vectors/vectors.json`) | Camera QR scanner (`BarcodeDetector` + fallback) decoding `twofa:req:1:`, QR generator rendering `twofa:sig:1:`, paste/copy fallback; round-trip tests against `vectors.json` + bad QR strings. |

#### Track C — Scenario Fuzzing (Bad Inputs)
| Spec | Owns (exclusive write) | Read-only deps | Acceptance / Tests first |
|---|---|---|---|
| **P3.C1** | `packages/fuzz-scenarios/src/fuzz-core.mjs`, `packages/fuzz-scenarios/test/fuzz-core.test.mjs` | `packages/authenticator-core` | Deterministic seeded fuzzer (`mulberry32`, CLI `run <seed> <iters>`) firing malformed prefixes, truncated/invalid base64url, non-UTF8, oversized payloads, `__proto__`/`constructor` keys, type confusion, float/negative/overflow amounts, domain/chain spoofing, expired & `> MAX_VALIDITY` deadlines, XSS payloads. Asserts zero unhandled crashes, clean rejections, and printable replay seeds. |
| **P3.C2** | `packages/fuzz-scenarios/src/fuzz-flows.mjs`, `packages/fuzz-scenarios/test/fuzz-flows.test.mjs` | `apps/console/src/flows.mjs`, `tools/test-chain` | Deterministic seeded scenario fuzzer driving `enroll`, `secureTransfer`, `disable`, and recovery flows against a fault-injecting EIP-1193 provider + anvil: `4001` reject, wrong chainId, `accountsChanged` mid-sign, RPC timeout, garbage `twofa:sig:1:`, forged digest, wrong signer, high-s sig, stale nonce. Asserts **zero unrequested `eth_sendTransaction` calls** on any failure. |

### Wave 2: Integration, CI & Release Bundle (Sequential after Wave 1)

| Spec | Depends on | Owns | Delivers |
|---|---|---|---|
| **P3.D1** | Wave 1 (`P3.A1`–`P3.C2`) | `apps/console/scripts/e2e.mjs`, `.github/workflows/ci.yml`, `tools/ci/baselines.json` | Headless Chromium E2E driving Console PoC ↔ Mobile Authenticator PoC on anvil; add `mobile-poc` and `fuzz-scenarios` CI jobs with exact baselines. |
| **P3.D2** | `P3.D1` | `releases/v0.2.0-poc/` (`RELEASE.md`, `artefacts/`, `SHA256SUMS`), `scripts/build-poc-bundle.mjs` | Reproducible static PoC bundle (`console/` + `mobile-poc/` configured for Sepolia + local anvil) with `SHA256SUMS`, research-only notice, and owner smoke-test runbook. |
| **P3.D3** | `P3.D2` | Owner action (no repo code changes) | Owner serves bundle over HTTPS/localhost, connects real MetaMask on Sepolia, pairs & signs via phone camera QR, and tags `v0.2.0-poc`. |

---

## 4. Multi-LLM & multi-agent operating protocol

1. **Repo rules apply across every LLM:** All LLMs read `CLAUDE.md` / `GEMINI.md` / `AGENTS.md`, load `skills/implementer/SKILL.md` + `skills/coding-standards-and-testing/SKILL.md` + `skills/business-logic/SKILL.md`, and query `graphify-out/graph.json` (`graphify update .` after edits; never commit `graphify-out/`).
2. **One worktree & branch per spec:** e.g. `git worktree add ../wt-P3-C1 -b poc/P3-C1`. Agents must modify **only** files listed in their spec's **Owns** column.
3. **LLM assignment heuristic:**
   - **High-reasoning models** (e.g. Claude Opus, Gemini Neon): Wave 0 (`P3.0`), Track C adversarial fuzzers (`P3.C1`, `P3.C2`), and **all PR reviews** (must be an independent thread from the author).
   - **Fast implementation models** (e.g. Claude Sonnet, Gemini Carbon/Hydrogen, Codex): Wave 1 UI/wiring specs (`P3.A1`, `P3.A2`, `P3.B1`, `P3.B2`) and Wave 2 packaging (`P3.D1`, `P3.D2`).
4. **Strict TDD & CI gate:** Each PR closes one `type:spec` issue (`Closes #N`), commits failing tests before implementation, and passes `verify_import.py`, `check_pins.py`, and all `tools/ci/run_suite.py` baselines.
5. **Escalation:** Any interface ambiguity between parallel tracks is escalated on GitHub with `` `@adviser` `` + `role:adviser` rather than solved ad hoc inside one track.
