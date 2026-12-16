---
name: scenario-fuzzing
description: "Track C of Plan 0003 (specs P3.C1, P3.C2) - deterministic seeded fuzzing to simulate bad inputs across off-chain QR/JSON parsers, authenticator-core policy/summary/XSS checks, and MetaMask/EIP-1193 console flows in packages/fuzz-scenarios/. Use when designing, running, or reviewing bad-input fuzzers, fault-injection scenarios, or replayable fuzz seeds."
---

# Scenario fuzzing (Plan 0003 Track C)

Read `tasks.md` in this folder first, plus `docs/plans/0003-poc-bundle.md` and `docs/mobile_authenticator_design.md` §9.5. Load `coding-standards-and-testing` and `business-logic`.

## Owned scope (disjoint specs)

- **`P3.C1` (Transport & authenticator-core bad-input fuzzer):** `packages/fuzz-scenarios/src/fuzz-core.mjs`, `packages/fuzz-scenarios/test/fuzz-core.test.mjs`.
- **`P3.C2` (Console & EIP-1193 fault-injection fuzzer):** `packages/fuzz-scenarios/src/fuzz-flows.mjs`, `packages/fuzz-scenarios/test/fuzz-flows.test.mjs`.

Consume `packages/authenticator-core`, `apps/console/src/flows.mjs`, and `tools/test-chain` read-only. Never modify `contracts/` or `packages/e2e-js/fuzz.js` inside Track C PRs.

## Mandatory fuzzer engineering rules

1. **Deterministic & replayable.** Use an explicit integer seed with `mulberry32` (never unseeded `Math.random()`). Every failure and CLI run (`node ... run <seed> <iters>`) must print the exact seed and failing step/input so any LLM or CI job can replay it bit-for-bit.
2. **Emit CI-parseable verdicts.** Expose structured JSON / `node --test` output compatible with `tools/ci/run_suite.py` and `tools/ci/baselines.json` (wired in `P3.D1`).
3. **Never write tautological models.** Derive expected rejections from `skills/business-logic/SKILL.md` and `docs/mobile_authenticator_design.md` §5, not by mirroring implementation bugs.
4. **Never memoize secrets (`CLAUDE.md` §4).** If using `tools/memo` to cache deterministic fuzz-campaign summaries or bad-input corpora, never pass real or test private keys, seeds, mnemonics, or KDF outputs in memo inputs or outputs.

## Required bad-input coverage

### Track `P3.C1` — Off-chain parser, policy & rendering (`fuzz-core.mjs`)
- **Transport / QR decoding (`decodeRequest`, `decodeResponse`):** wrong/empty prefixes, truncated/corrupted base64url, invalid UTF-8 sequences, oversized payloads (>64 KB), trailing garbage, non-JSON strings, JSON arrays/primitives instead of objects.
- **Prototype pollution & object shape attacks:** `__proto__`, `constructor`, `prototype` keys, missing required fields, unexpected extra fields, nested objects where strings/addresses/uints are expected.
- **Numeric & address boundary attacks:** `NaN`, `Infinity`, `-1`, floating-point `"1.5"`, hex/scientific strings where decimal strings are required, `> uint256` overflow, zero addresses, malformed/short/non-hex addresses.
- **Policy & domain spoofing (`validateRequest`, `signRequest`, `handleRequest`):** wrong `chainId`, unlisted `verifyingContract`, domain `name`/`version` mismatch, unknown `primaryType`, expired deadlines (`deadline < now`), absurd future deadlines (`deadline > now + MAX_VALIDITY`), unlisted tokens.
- **UI/XSS safety (`summarize`):** HTML/script payloads (`<script>`, `<img onerror=...>`, control chars) injected into fields; verify outputs stay structured/escaped and never cause unhandled `TypeError`/`RangeError`.

### Track `P3.C2` — Console & MetaMask fault-injection (`fuzz-flows.mjs`)
- **Wallet / EIP-1193 faults:** `eth_requestAccounts` rejection (`4001`), missing chain (`4902`) + switch rejection, `accountsChanged` mid-flow, `chainChanged` mid-flow, malformed JSON-RPC responses, dropped/timed-out RPC calls.
- **Phone / QR response faults:** malformed `twofa:sig:1:`, forged `digest`, signature from wrong key, non-canonical high-s signature, user rejection on device, stale nonce race between build and submit.
- **Core safety invariant:** Assert **zero unrequested `eth_sendTransaction` calls** across every fault/bad-input scenario, and confirm on-chain state (on local anvil) matches the expected non-mutation on every refused flow.

## Keeping tasks.md current

- When a new fuzzing rule, corpus gap, or reproduced seed finding emerges, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
