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

### IM-007 [rule] Spin up independent Reviewer threads once PRs are ready for review
- Source: owner request in session chat (2026-12-30), PR #172
- Detail: As soon as a PR is opened and ready for review, spawn a separate, independent Reviewer thread (`CLAUDE.md` §2, `RV-022`) to review it, verify primary-source CI logs, post a `COMMENT` review (`RV-001`), and either request changes or squash-merge once all gates (including `RV-002` / `RV-014` for `skills/` edits) are met.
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

### IM-003 [rule] Never invent a SHA, version or hash
- Source: #17, #21, #25 (2026-11)
- Detail: Read action SHAs, tool versions and file hashes from a CI run log. If a value must exist before CI can print it, commit a placeholder that the checkers reject, and replace it from the log.
- Status: open

### IM-002 [lesson] CI runs only on pull requests and pushes to main
- Source: #17 (2026-11-18)
- Detail: A branch push starts no CI run. Open the PR as a draft early to get runs, and mark it ready once CI is green.
- Status: open

### IM-001 [rule] No network access to package registries from the container
- Source: #4, #21 (2026-11)
- Detail: The npm registry, crates.io and Maven Central are unreachable here. Prove what you can with unit tests, and let CI run the real suites.
- Status: open

## Closed

(none yet)
