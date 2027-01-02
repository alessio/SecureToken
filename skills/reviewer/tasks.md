# Tasks: reviewer

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (RV-001, RV-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing rule to follow on every task
  - `gap`: a known weakness in the process or tooling
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### RV-000 [kind] Short title
- Source: issue, PR or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### RV-024 [lesson] The Kotlin jobs take json-lib from the Actions cache
- Source: #44, PR #171 and PR #174 reviews (2027-01-02), replaces RV-023
- Detail: `ports-deps` and `ports-kotlin` ask Maven Central only when the cache has no entry (`tools/deps/README.md`). Central limits each caller's IP, and a runner keeps one IP, so curl's retries rarely get past a 429. If the download fails, re-run the failed job once: it gets a new runner. If that passes, note it on #44, and reopen #44 if it keeps happening. If a jar that was just downloaded fails a hash check, find out why before any re-run: Central sent something other than the pinned file. If a cached jar fails one (the log then says that the jar is in the cache), re-run once, because a restore can break halfway. If it fails again, the entry is bad and every run that uses it will fail: find out why, then have the `maven2-…` entry deleted under Actions → Caches. Never merge on red, and never loosen the download or hash checks.
- Status: open

### RV-022 [rule] Delegate review to a separate subagent when invoked from the implementer's thread
- Source: PR #100, PR #101 (2026-12-23)
- Detail: If `/reviewer` is invoked in the same conversation that authored the PR, do not review or merge the PR in that thread (`CLAUDE.md` §2). Spawn an independent subagent thread with no implementer context to perform the sceptical review, verify primary-source CI logs, post the COMMENT review, and squash-merge once green (reusing that Reviewer subagent for follow-up merge checks on the same PR).
- Status: open

### RV-021 [lesson] Read the squash message from the commits, not the PR body
- Source: PR #89 round-2 review (2026-12-18)
- Detail: This repository squash-merges with the commit messages as the message. Check the commit messages for accuracy; a stale PR body does not reach `main`. When a job was re-run, list check runs with `filter=all`: the default `filter=latest` hides the failed attempt and its log. The ports-deps Maven flake (RV-005) can also be an HTTP 429, not only a 404.
- Status: open

### RV-020 [lesson] Get the toolchain from GitHub release downloads
- Source: PR #93 review (2026-12-18)
- Detail: In this sandbox `gh api` to foundry-rs and ethereum/solidity is refused and binaries.soliditylang.org is blocked. Download the assets from `github.com/<owner>/<repo>/releases/download/...`, check their hashes against `tools/deploy/README.md`, and put solc at `$HOME/.svm/0.8.24/solc-0.8.24` in a scratch `HOME`. Re-run every suite the implementer did not re-run after a review round (tools/ci and tools/deps included).
- Status: open

### RV-019 [lesson] Never run two chain-31337 broadcasts at once in one checkout
- Source: PR #93 round-2 review, #97 (2026-12-23)
- Detail: Forge keeps its recovery state in the shared `contracts/cache/<Script>.s.sol/31337/`, whatever the broadcast folder. Two dry-run suites (or any two `forge script` broadcasts to chain 31337) running at once in one checkout fail with "another process is already modifying recovery state". A one-off dry-run failure that coincided with another forge job is most likely this. Run dry-run tests with `TMPDIR` in the scratchpad, and remove worktrees with `git worktree remove`, not `rm` in nested scripts.
- Status: open

### RV-018 [lesson] Mutation-test a rule before proposing it
- Source: PR #93 round-2 review (2026-12-23)
- Detail: A rule suggested in a review is code the implementer will copy. The round-1 rule "no `;`, `&&` or `|` on a `cast receipt` line" still let `&` and `$(...)` through. Run mutants against a proposed rule before posting it, and for doc tests prefer allowing one exact line over a pattern. Flag self-tests that check a copy of a predicate instead of the shared one.
- Status: open

### RV-017 [lesson] Pin workflow wiring with verbatim, contiguous assertions
- Source: PR #93 review (2026-12-18)
- Detail: A workflow test built only from `assertIn` substrings survives an inverted `if`, an added `|| true`, a commented-out command, a removed line and a hard-coded value. Mutate the YAML itself and ask for the guarded block to be asserted verbatim as one contiguous block.
- Status: open

### RV-016 [lesson] A runbook that sources a dotenv file must say to quote values
- Source: PR #93 review (2026-12-18)
- Detail: `set -a; . ./.env; set +a` reads the file as shell. An unquoted value with spaces is left unset and its second word runs as a command: 55 BIP-39 words are shell builtins or commands (`echo`, `cat`, `exit`), so an unquoted mnemonic can print itself. The runbook must say to single-quote every value. Reproduce with a demo file under another name and made-up values; never create or read a real `.env`.
- Status: open

### RV-015 [lesson] Run a runbook's commands, on both paths
- Source: PR #89 and PR #93 reviews (2026-12-17, 2026-12-23)
- Detail: Check every runbook and doc step against each flow the fixtures model (in #89 the prescribed "fetch every receipt" advice was refused in the dropped-and-resent flow). Run the checking commands on a local anvil with real run files, receipts and logs, on the pass path and the fail-safe path. A step that produces evidence needs its exact command: "run step N again" invites a `tee` that truncates earlier evidence.
- Status: open

### RV-014 [rule] Verify the owner's approval of the exact head
- Source: PR #92 (2026-12-18), extends RV-002
- Detail: For a PR that edits `skills/`, `.claude/`, `.agents/`, `.gemini/` or CLAUDE.md, look at the PR's reviews, the PR's comments and the spec's comments made after the head commit by the owner (alessio) with `performed_via_github_app` null and no Claude footer. An approval covers only the commit it was given on. Before asking the owner to approve `skills/` text, check it against the spec's facts and the file's conventions (finished items in Closed, standing decisions `Status: open`).
- Status: open

### RV-013 [lesson] Test repository-wide checks against the next specs' files
- Source: PR #92 review (2026-12-18)
- Detail: A repository-wide content check (for example the licence scan) must be tried against the files the next specs will commit, not only today's tree. The CC0 scan would have flagged every source embedded in D1.4's standard-JSON input. Also run each acceptance-criterion command from the spec literally: documentation that mentions the searched token pollutes it.
- Status: open

### RV-012 [lesson] Mutate every guard, even when the spec's test list was followed
- Source: PR #92 review (2026-12-18)
- Detail: The spec's own test list can share a blind spot with the code. A size-and-hash check survived the removal of the hash comparison because every failing case also changed the size. Add a same-length, different-content case for any size-and-hash check.
- Status: open

### RV-011 [lesson] Diff the red commit's tests against the green commit's
- Source: PR #89, PR #92 and PR #93 reviews (2026-12-17 to 2026-12-23)
- Detail: A green commit that edits a red test must say so in the PR body. Check the red tests against each other first: two red tests that contradict each other make a correction unavoidable. Check red-first per numbered test, since helpers in test files can land already fixed in the red commit; run the probes against the old code to show they bite.
- Status: open

### RV-010 [lesson] Pin order-dependent rules with out-of-order inputs
- Source: PR #89 review (2026-12-17)
- Detail: Rules such as "earliest by timestamp" or "run numbers are input positions" are only pinned by tests that feed inputs out of order; distrust a test whose name claims a property its inputs cannot exercise. A claim that a value is "checked before anything is read" needs a test that pairs the bad value with a missing or unreadable file. A claim like "prints nothing, not even X" needs a test where X is non-empty. When a new function claims the same checks as an old one, mutate each separately, since a caller that runs the other function first hides the gap.
- Status: open

### RV-009 [lesson] Mutate in a full worktree, after a clean baseline
- Source: PR #89 review (2026-12-17)
- Detail: Run the unmutated tree first in any mutation harness. A copy of `tools/deploy` alone fails tests that read repository files, and that broken baseline makes every mutant look killed. Mutate in a full worktree and restore with `git checkout` after each mutant.
- Status: open

### RV-008 [lesson] Foundry 1.9.0 prints only scheme, host and port of an RPC URL
- Source: PR #93 review (2026-12-18)
- Detail: In transport errors, `cast` and `forge` print only `scheme://host:port`; a key in the path, query or userinfo is not printed. `cast ... --json` writes an error as a JSON envelope on stdout, so a failed fetch lands in the output file. `--json` on `cast receipt` is a cast flag, not one of TD-003's forbidden forge flags.
- Status: open

### RV-007 [rule] Never merge a fix you wrote without an owner decision on their prose
- Source: PR #95 (2026-12-19)
- Detail: When a fix rewrites text the owner has just written (for example their README rewrite in b327c96), review it but leave the merge to the owner, and list every change to their prose in the PR body.
- Status: open

### RV-006 [lesson] Check the advisory database for the exact pinned version
- Source: PR #53 review and Dependabot alert 18 on tmp 0.2.6 (2026-12-11), owner approval (2026-12-14)
- Detail: When a PR pins or bumps a dependency, check the exact new version against the advisory database (for example GitHub's global advisories, GHSA) before approving. Dependabot scans only `main`, so it cannot flag the PR's version before the merge. The override in #52 moved tmp to 0.2.6, which already had a published high advisory (GHSA-7c78-jf6q-g5cm, fixed in 0.2.7).
- Status: open

### RV-004 [rule] Close a gap's bug only after its fix merges
- Source: `tools/ci/README.md` rule 3 (2026-11)
- Detail: A PR that removes a gap closes its spec, not the bug. After the merge, close the bug as completed, citing the merge commit.
- Status: open

### RV-003 [rule] Verify claims from primary sources
- Source: reviews of #29 to #43 (2026-11)
- Detail: Fetch CI job logs yourself, re-count baselines from the test sources, and run mutation spot-checks. Several real defects were found only this way.
- Status: open

### RV-002 [decision] Rule-file edits need exact pre-approval
- Source: owner decision 6 on #1 (2026-11-18)
- Detail: Merge a PR that edits CLAUDE.md or `skills/` (role skills included) only after confirming the diff is exactly an edit the owner pre-approved. Any other such change needs the owner's direct approval.
- Status: open

### RV-001 [rule] Post the verdict as a COMMENT review
- Source: PR #16 review (2026-11-17)
- Detail: All roles share one GitHub account, so APPROVE and REQUEST_CHANGES are refused on the PR author's own PRs. The first line of the COMMENT review is the verdict.
- Status: open

## Closed

### RV-023 [lesson] The Kotlin jobs take json-lib from the Actions cache
- Source: #44, PR #171 review (2026-12-30), replaces RV-005
- Detail: `ports-deps` and `ports-kotlin` ask Maven Central only when the cache has no entry (`tools/deps/README.md`). Central limits each caller's IP, and a runner keeps one IP, so curl's retries rarely get past a 429. If the download still fails, re-run the failed job once: it gets a new runner. If that passes, note it on #44, and reopen #44 if it keeps happening. If a cached jar fails a hash check, re-run once too, because a restore can break halfway. If it fails again, the entry is bad and every run will fail: find out why, then have the `maven2-…` entry deleted under Actions → Caches. Never merge on red, and never loosen the download or hash checks.
- Resolution: RV-024 replaces this entry (#209, 2027-01-02). It adds the case of a new download with a wrong hash.
- Status: superseded

### RV-005 [lesson] The Maven Central download in ports-deps is flaky
- Source: #44 (2026-11-19)
- Detail: The json-lib jar has returned intermittent 404s. Re-run that job once. If it passes, note it on #44. Never merge on red, and never loosen the download or hash checks.
- Resolution: #171 (2026-12-30) put the jar in the Actions cache, so CI rarely asks Maven Central. RV-023 says what to do now.
- Status: superseded
