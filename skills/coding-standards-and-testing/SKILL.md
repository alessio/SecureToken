---
name: coding-standards-and-testing
description: Coding standards and test design for the TwoFactorToken repo (Solidity 0.8.24 contract, Foundry tests and invariants, Echidna, Node tests and model fuzzer). Use when writing, reviewing or running contract or JS code or tests here, adding a test, property or mutant, or judging whether a test is strong enough.
---

# Coding standards and testing

Use this skill for any change to `contracts/`, `foundry/` or `js/` in the TwoFactorToken repo.

Read `tasks.md` in this folder first. Its open rules apply to the current task.

## Standards for the Solidity contract

- Pragma `^0.8.24`. OpenZeppelin is pinned to 5.0.2. Do not bump either without running every suite.
- Use custom errors, as the contract does now. Do not add revert strings.
- Use `_msgSender()` for the caller, as the contract does, not `msg.sender`.
- EIP-712 typehash constants are named `*_TYPEHASH`. The struct string must match the encoding order exactly. A mismatch fails at the signature check, so test each one.
- Order checks the same way every time: existence or state, then deadline, then nonce, then signature, then effects. `_authorize` is the model. The nonce is consumed before any token movement.
- Every role change emits an event and clears any pending recovery.
- Public functions get `///` NatSpec that states the rule (who may call, and what it needs), not the mechanics.
- Keep one source of truth. Edit `contracts/TwoFactorToken.sol`, then copy it to `foundry/src/TwoFactorToken.sol` and confirm with `diff`. The two copies were identical at packaging.

## Standards for the JS tooling

- Node 18 or later, CommonJS `require`, ethers v6 API.
- The fuzzer's reference model is written from the spec, not copied from the contract. A model that mirrors the code cannot catch a code bug.
- Add a dependency only with a reason, written in the PR or in `tasks.md`.
- Seeds are explicit. Print the seed on failure so the run can be replayed.

## Test rules

1. A test must be able to fail. Assert the effect (balance, role, nonce, state), not only that a call reverted.
2. Rejection tests should name the error, for example `vm.expectRevert(TwoFactorToken.BadSignature.selector)`. Some enrollment tests only check that a call reverts. Do not copy that pattern. See T-001 in `tasks.md`.
3. Every new rule gets a happy-path test, a test for each rejection branch, and an invariant or fuzz property if it is a global safety claim.
4. Model-based checks predict each outcome before the transaction is sent, then compare the on-chain state after each step.
5. Name properties by kind: `invariant_` for Foundry, `echidna_` for Echidna. The `echidna_reach_*` properties are expected to fail. A failure there proves the state was reached. Say so in any report.
6. Every safety check needs a mutant in `foundry/run_mutants.py`. A surviving mutant is either killed by a new test or recorded in `tasks.md` with the reason.
7. The mutant runner currently skips a mutant silently when its pattern does not match exactly once. Do not report a mutant as killed or survived unless it actually ran. See T-006.
8. Never weaken a test to make it pass. If a test fails, decide whether the contract or the spec is wrong, and say which.
9. An invariant that is never reached is vacuous. Use the reach tests and `test_coverageReport` to show that the states occur.
10. Each claim in the README rules should map to at least one test. If one does not, add an entry to `tasks.md`.

## Commands

```bash
cd js && npm install && npm test                     # Node end-to-end tests
cd js && node fuzz.js run <seed> 300                 # one model-fuzzer seed
cd foundry && forge build
cd foundry && forge test --match-contract EnrollmentTest
cd foundry && forge test                             # full suite, about 3 minutes
cd foundry && python3 run_mutants.py E1 E2           # about a minute per mutant
cd foundry && echidna test/echidna/EchidnaTwoFactor.sol --contract EchidnaTwoFactor --config echidna.yaml --test-limit 50000
```

## Definition of done

- The Node tests, the Foundry suite and the affected mutants have all run. Each result is either a pass or a recorded exception.
- New or changed rules have the tests from rule 3.
- `foundry/src/` and `contracts/` match.
- The README results table is updated, or the change is logged as making it stale.
- Open items in `tasks.md` that this change closes are moved to Closed.

## Keeping tasks.md current

- When the user gives a new rule, lesson, decision or question, add an entry to `tasks.md` in the same turn.
- Use the entry format at the top of `tasks.md`.
- Never delete an entry. Move it to Closed and set its status.
