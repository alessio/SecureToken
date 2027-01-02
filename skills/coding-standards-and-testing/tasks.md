# Tasks: coding standards and testing

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (T-001, T-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing rule to follow on every task
  - `gap`: a known weakness in the code, tests or tooling
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### T-000 [kind] Short title
- Source: file, test, README section or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### T-017 [lesson] Prove a timed test both ways
- Source: #207, PR #208 review (2027-01-02)
- Detail: A test that limits a time must fail without the fix in a debug and in a release build, and pass with a wide margin on a busy machine. The first Rust test used 1,000,000 digits: the old code took 13 s in a debug build but only 0.94 s in a release build, under the 2 s limit, so the test missed it there. With 2,000,000 digits it fails in both.
- Status: open

### T-016 [lesson] Vary one condition at a time, and put a wrong value in every place
- Source: #191, #202, #207 (reviews of PRs #204, #206, #208, 2027-01-02)
- Detail: Reviewers made deliberate mistakes that our new tests did not notice. The missing cases were: a wrong character anywhere but at the end of a private key; a token entry under another chain; a token's address in another case; two duplicates that are equal; a request type other than the usual one; and the valid neighbour, such as one entry on each of two chains. Before a pull request, break each condition of the new check in a separate worktree (RV-009), and see a test fail.
- Status: open

### T-015 [rule] Compare the signing cores on random inputs
- Source: #191, #202, #207 (PRs #204, #206, #208, 2027-01-02)
- Detail: The JavaScript core is the reference. After a change to a core or a port, send the same random requests and policies, valid and damaged, through it and every port that runs here. Compare the result, lines, digest, signature and errors, in order. Explain each difference as known (#130). If it is not, find out which core is wrong before you change one: it can be the JavaScript core. The seven positive and seven negative vectors did not show any of the faults in #191, #202 and #207. Swift does not run here: write what it needs on an issue.
- Status: open

### T-014 [rule] Copy and freeze caller inputs before validating them in JS helpers
- Source: #88, PR #101 (2026-12-23)
- Detail: Checking `options`, `extraArgs` or nested objects before copying lets a crafted property getter return a safe value on the check and a different value (or an object with a mutating `toString`) on the copy. Always copy once into a frozen plain object/array (`Object.freeze({ ...obj })`, `Object.freeze([...arr])`) before running type or allowlist checks, and test with getters that change on second read.
- Status: open

### T-013 [lesson] Unset NODE_TEST_CONTEXT when spawning a child node --test process
- Source: #80, PR #100 (2026-12-23)
- Detail: A child `node --test` spawned from inside a `node:test` test inherits `NODE_TEST_CONTEXT` and can exit 0 without executing the matched tests, making a regression test pass vacuously. Delete `NODE_TEST_CONTEXT` from the child's environment and assert the expected `# pass N` count in stdout.
- Status: open

### T-012 [decision] Repo layout and CI after Phase 1
- Source: plan #1, PRs #18 to #43 (2026-11), skills update 2026-12-09
- Detail: The ZIP layout (`foundry/`, `js/`, two contract copies) is gone. The canonical token is `contracts/src/`, the JS tooling lives in `packages/` and `apps/`, and every suite runs in CI against `tools/ci/baselines.json`. Mutant E1 was retargeted to the canonical token (#40). E6's survival is accepted (#37, decision 2); making a compile failure distinguishable from a survival is #8. T-001 and T-004 are tracked by #8.
- Status: open

### T-011 [rule] Exploit scenarios are regression tests
- Source: Attack vector analysis 2026-12-04, poc_attacks.js
- Detail: Keep poc_attacks.js (and its v6 port) in js/. Each fixed scenario must report NOT CONFIRMED (blocked). Run it with npm test.
- Status: open

### T-010 [gap] Invariants and Echidna cannot see the delay overflow or a dead-device rotation
- Source: Attack vector analysis 2026-12-04, L-6
- Detail: Fuzz recoveryDelay across its full range, add an invariant that executeAfter >= block.timestamp at proposal, track more than one owner, and test rotation to an address nobody controls.
- Status: open

### T-009 [gap] Signatures have no lifetime limit and no cancel path
- Source: Attack vector analysis 2026-12-04, H-2 and L-3, PoC AV-06
- Detail: A deadline of 2^256-1 is accepted, and a signature over a future nonce lies dormant until the nonce arrives. v6 proposal: reject deadlines more than MAX_SIGNATURE_VALIDITY ahead and add cancelNonces. Test the exact boundary.
- Status: open

### T-008 [gap] recoveryDelay has no upper bound and executeAfter is truncated to uint64
- Source: Attack vector analysis 2026-12-04, M-1, PoC AV-03a and AV-03b
- Detail: A delay of 2^64 executes recovery in the same block; 2^62 wraps after two owner vetoes. v6 proposal: bound the delay in the constructor and use SafeCast.toUint64. Add a mutant that removes the bound.
- Status: open

### T-007 [rule] Unchecked shifts and narrowing casts need a bound or SafeCast
- Source: Attack vector analysis 2026-12-04, M-1
- Detail: Shifts are never overflow-checked and explicit casts truncate silently, even in Solidity 0.8. Every shift or narrowing cast needs a proven bound or SafeCast, plus a test at the boundary.
- Status: open

### T-001 [gap] Enrollment tests assert only that a call reverts
- Source: `contracts/test/EnrollmentTest.t.sol` (for example `test_enrollRejectsOtherSubmitter`), README "Limits"
- Detail: The rejection tests check that a call reverts, not which custom error fires. Change them to expect the specific error selector, so a wrong rejection reason fails the test.
- Status: open

### T-002 [gap] Mutant E6 survives
- Source: README "Results", `contracts/run_mutants.py`
- Detail: Removing the `Locked` check in `secureTransfer` is not caught, because `_authorize` still rejects a Locked account. Decide one of two things: keep the explicit check and add a test that expects the `Locked` selector on that path, or remove the redundant check. Record the choice as a decision.
- Status: open

### T-003 [gap] Echidna harness does not exercise production enrollment
- Source: README "Echidna", `contracts/test/echidna/TokenUnderTest.sol`
- Detail: `TokenUnderTest` sets enrollment state directly because Echidna cannot produce EIP-712 signatures. Production enrollment is covered only by Foundry and the Node tests. Keep that stated wherever Echidna results are reported.
- Status: open

### T-004 [gap] Mutant list is small for the safety checks in the contract
- Source: `contracts/run_mutants.py`
- Detail: Only E1 to E6 exist. Add a mutant for each of these checks: `secureTransfer` deadline, nonce consume in `_authorize`, `cancelRecovery` veto cap, `executeRecovery` delay, and `setBackup` collision check.
- Status: open

### T-005 [rule] Every new safety check gets a mutant
- Source: this skill, test rule 6
- Detail: When a check is added to the contract, add a matching mutant in the same change.
- Status: open

### T-006 [gap] The mutant runner skips silently on pattern mismatch
- Source: `contracts/run_mutants.py`
- Detail: A mutant whose search text does not match exactly once is printed as skipped and does not fail the run. Make the runner exit non-zero when any mutant is skipped, so a stale pattern cannot hide a gap.
- Status: open

## Closed

(none yet)
