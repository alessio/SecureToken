# Tasks: implementer

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (IM-001, IM-002, ...).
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
### IM-000 [kind] Short title
- Source: issue, PR or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### IM-009 [lesson] The records that change with a signing core
- Source: #191, #202, #207 (PRs #204, #206, #208, 2027-01-02)
- Detail: `packages/authenticator-core/src/core.mjs` is the reference, and the ports follow it. After a change to it, run `npm run abi` in `apps/console`, which writes the console's copies. When a test count changes, change the count in the suite's README, `tools/ci/baselines.json`, `EXPECTED` in `tools/ci/tests/test_baselines.py`, and the fixtures and counts of `test_parsers.py`. Update the rows on those fixtures in `tools/ci/README.md` too: no test checks them. List the new baseline in the PR body. Each imported file needs its hash and a reason in the manifest (IM-004), and `tools/import/tests/test_cross_paths.py` lists every reason of the core's README. `releases/<version>/bundle/` is a frozen release: a core change does not rebuild it.
- Status: open

### IM-008 [rule] Never invent a SHA, version or hash
- Source: #17, #21, #25, #181 (2027-01-02), replaces IM-003
- Detail: Look up an action's SHA with `git ls-remote`, as `tools/ci/README.md` says. Read a version or a file hash from the registry, the official release or a CI run log. If a value must exist before CI can print it, commit a placeholder that the checkers reject, and replace it from the log.
- Status: open

### IM-007 [rule] Try the package registries, and keep the lockfile to its workflow
- Source: #209 (2027-01-02), replaces IM-001
- Detail: The npm registry, crates.io and Maven Central answered from a cloud session on 2027-01-02. The environment's network settings decide this, so try before you say that a suite cannot run here. Run every suite that the container can run, and leave the others to CI, such as Swift. Only the Lockfiles workflow writes `package-lock.json`, so install with `npm ci`.
- Status: open

### IM-006 [lesson] Use --json for gh issue view and explicit --base/--head for gh pr create
- Source: #80 / PR #100, #88 / PR #101 (2026-12-23)
- Detail: In non-TTY shells, `gh issue view <N> --comments` can return empty output; pass `--json number,title,state,labels,body,comments` instead. `gh pr create` can also abort even after `git push -u` unless `--base main --head <branch>` is passed explicitly.
- Status: open

### IM-005 [rule] A missed baseline follows the first-run procedure
- Source: #5, `tools/ci/README.md` (2026-11)
- Detail: Re-run on the same commit. If flaky, file a `type:bug` and register nothing. If stable, file a `type:bug`, register the gap and list it in the PR body. Never lower a `forge` or `echidna` baseline, never add `continue-on-error`, and never change a test or toolchain to pass.
- Status: open

### IM-004 [rule] Imported files are pinned by the manifest
- Source: #3, #19 (2026-11)
- Detail: Any change to an imported file updates its entry in `tools/import/manifest.json` with a spec-tagged reason (`S1.2 (#4): ...`), or `verify_import.py` fails CI.
- Status: open

### IM-002 [lesson] CI runs only on pull requests and pushes to main
- Source: #17 (2026-11-18)
- Detail: A branch push starts no CI run. Open the PR as a draft early to get runs, and mark it ready once CI is green.
- Status: open

## Closed

### IM-003 [rule] Never invent a SHA, version or hash
- Source: #17, #21, #25 (2026-11)
- Detail: Read action SHAs, tool versions and file hashes from a CI run log. If a value must exist before CI can print it, commit a placeholder that the checkers reject, and replace it from the log.
- Resolution: `tools/ci/README.md` looks an action's SHA up with `git ls-remote` (#209, 2027-01-02). IM-008 replaces this entry.
- Status: superseded

### IM-001 [rule] No network access to package registries from the container
- Source: #4, #21 (2026-11)
- Detail: The npm registry, crates.io and Maven Central are unreachable here. Prove what you can with unit tests, and let CI run the real suites.
- Resolution: The registries can be reached now (#209, 2027-01-02). IM-007 replaces this entry.
- Status: superseded
