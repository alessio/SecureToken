---
name: coding-standards-and-testing
description: Coding standards and test design for the TwoFactorToken repo (Solidity 0.8.24 contract, Foundry tests and invariants, Echidna, Node tests and model fuzzer). Use when writing, reviewing or running contract or JS code or tests here, adding a test, property or mutant, or judging whether a test is strong enough.
---

# Coding standards and testing

Use this skill for any change to the contract and its tests (`contracts/`, plus the token copies in `enterprise/` and `migration/`), the JS tooling (`packages/`, `apps/console/`), the ports (`ports/`) or the CI tools (`tools/`) in the TwoFactorToken repo.

Read `tasks.md` in this folder first. Its open rules apply to the current task.

## Standards for the Solidity contract

- Pragma `^0.8.24`. OpenZeppelin is pinned to 5.0.2. Do not bump either without running every suite.
- Use custom errors, as the contract does now. Do not add revert strings.
- Use `_msgSender()` for the caller, as the contract does, not `msg.sender`.
- EIP-712 typehash constants are named `*_TYPEHASH`. The struct string must match the encoding order exactly. A mismatch fails at the signature check, so test each one.
- Order checks the same way every time: existence or state, then deadline, then nonce, then signature, then effects. `_authorize` is the model. The nonce is consumed before any token movement.
- Every role change emits an event and clears any pending recovery.
- Public functions get `///` NatSpec that states the rule (who may call, and what it needs), not the mechanics.
- Keep one source of truth. The canonical token is `contracts/src/TwoFactorToken.sol` (v5 with the ERC-1271 path). `enterprise/src/` and `migration/src/` still hold their own copies until S5.1 (#14) removes them. Every change to an imported file must update its entry in `tools/import/manifest.json`, or `verify_import.py` fails CI.

## Standards for the JS tooling

- Node 22.23.4 (`.nvmrc`), CommonJS `require`, ethers 6.17.0. The JS packages are npm workspaces with one root `package-lock.json`. Install with `npm ci` at the repository root.
- The fuzzer's reference model is written from the spec, not copied from the contract. A model that mirrors the code cannot catch a code bug.
- Add a dependency only with a reason, written in the PR or in `tasks.md`.
- Seeds are explicit. Print the seed on failure so the run can be replayed.

## Test rules

1. A test must be able to fail. Assert the effect (balance, role, nonce, state), not only that a call reverted.
2. Rejection tests should name the error, for example `vm.expectRevert(TwoFactorToken.BadSignature.selector)`. Some enrollment tests only check that a call reverts. Do not copy that pattern. See T-001 in `tasks.md`.
3. Every new rule gets a happy-path test, a test for each rejection branch, and an invariant or fuzz property if it is a global safety claim.
4. Model-based checks predict each outcome before the transaction is sent, then compare the on-chain state after each step.
5. Name properties by kind: `invariant_` for Foundry, `echidna_` for Echidna. The `echidna_reach_*` properties are expected to fail. A failure there proves the state was reached. Say so in any report.
6. Every safety check needs a mutant in `contracts/run_mutants.py`. A surviving mutant is either killed by a new test or recorded in `tasks.md` with the reason.
7. The mutant runner skips a mutant without failing when its pattern does not match exactly once. Two checks now catch this: the PR-gate check `tools/ci/cicheck/mutant_patterns.py` (each pattern occurs once, inside its named function), and the nightly `mutants` baseline. Still, do not report a mutant as killed or survived unless it actually ran. See T-006.
8. Never weaken a test to make it pass. If a test fails, decide whether the contract or the spec is wrong, and say which.
9. An invariant that is never reached is vacuous. Use the reach tests and `test_coverageReport` to show that the states occur.
10. Each claim in the README rules (`docs/secure-erc20-README.md`) should map to at least one test. If one does not, add an entry to `tasks.md`.
11. Every suite's stated result is pinned in `tools/ci/baselines.json` and checked in CI by `tools/ci/run_suite.py`. A miss counts as green only as a registered known gap (CLAUDE.md §3 and `tools/ci/README.md`).

## Commands

Run from the repository root unless a `cd` is shown. CI runs the same suites through `tools/ci/run_suite.py`.

```bash
npm ci                                               # install every JS package (root lockfile)
cd packages/e2e-js && npm test                       # Node end-to-end tests
cd packages/e2e-js && node fuzz.js run <seed> 300    # one model-fuzzer seed
cd contracts && forge build
cd contracts && forge test --match-contract EnrollmentTest
cd contracts && forge test                           # full suite, about 3 minutes
cd contracts && python3 run_mutants.py E1 E2         # about a minute per mutant
cd contracts && echidna test/echidna/EchidnaTwoFactor.sol --contract EchidnaTwoFactor --config echidna.yaml --test-limit 50000
python3 tools/ci/run_suite.py <job-id> -- <command>  # run a suite against its stated baseline
```

Toolchain: solc 0.8.24, Foundry v1.9.0, Echidna 2.4.0, Node 22.23.4. Pins are checked by `python3 tools/deps/check_pins.py`.

## Definition of done

- The Node tests, the Foundry suite and the affected mutants have all run. Each result is either a pass or a recorded exception.
- New or changed rules have the tests from rule 3.
- `verify_import.py` passes: every changed imported file has its manifest entry.
- CI is green: each suite meets its baseline in `tools/ci/baselines.json`, or matches a registered known gap.
- Open items in `tasks.md` that this change closes are moved to Closed.

## Keeping tasks.md current

- When the user gives a new rule, lesson, decision or question, add an entry to `tasks.md` in the same turn.
- Use the entry format at the top of `tasks.md`.
- Never delete an entry. Move it to Closed and set its status.
