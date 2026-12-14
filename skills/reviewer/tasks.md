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

### RV-006 [lesson] Check the advisory database for the exact pinned version
- Source: PR #53 review and Dependabot alert 18 on tmp 0.2.6 (2026-12-11), owner approval (2026-12-14)
- Detail: When a PR pins or bumps a dependency, check the exact new version against the advisory database (for example GitHub's global advisories, GHSA) before approving. Dependabot scans only `main`, so it cannot flag the PR's version before the merge. The override in #52 moved tmp to 0.2.6, which already had a published high advisory (GHSA-7c78-jf6q-g5cm, fixed in 0.2.7).
- Status: open

### RV-005 [lesson] The Maven Central download in ports-deps is flaky
- Source: #44 (2026-11-19)
- Detail: The json-lib jar has returned intermittent 404s. Re-run that job once. If it passes, note it on #44. Never merge on red, and never loosen the download or hash checks.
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

(none yet)
