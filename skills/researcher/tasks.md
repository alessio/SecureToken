# Tasks: researcher

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (RE-001, RE-002, ...).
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
### RE-000 [kind] Short title
- Source: issue, PR or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### RE-005 [rule] Versions, SHAs and hashes come from a primary source
- Source: #17, #21, #25, #181 (2027-01-02), replaces RE-002
- Detail: A spec never invents one. It says where to read each: an action's SHA with `git ls-remote` (`tools/ci/README.md`), and a version or a file hash from the registry, the official release or a CI run log.
- Status: open

### RE-004 [lesson] Check the advisory database for the exact pinned version
- Source: PR #53 review and Dependabot alert 18 on tmp 0.2.6 (2026-12-11), owner approval (2026-12-14)
- Detail: When a spec pins a dependency version, check that exact version against the advisory database (for example GitHub's global advisories, GHSA, for the package) before setting the spec ready, not only the repo's open Dependabot alerts. Dependabot scans only `main`, so an advisory against the new version shows up only after the merge. The override in #52 moved tmp to 0.2.6, which already had a published high advisory (GHSA-7c78-jf6q-g5cm, fixed in 0.2.7).
- Status: open

### RE-003 [lesson] Check stated counts against the sources
- Source: #6, #32 (2026-11)
- Detail: Counting tests from prose has been wrong (authenticator-core 35 against 36, console-e2e 6 against 7). Count from the test sources and the real CI output, and cite both.
- Status: open

### RE-001 [rule] One spec, one PR
- Source: CLAUDE.md §1
- Detail: Split anything larger into sub-issues of #1. Each PR closes exactly one `type:spec`.
- Status: open

## Closed

### RE-002 [rule] Versions and SHAs come from real logs
- Source: #17, #21, #25 (2026-11)
- Detail: The cloud container cannot reach the npm registry, crates.io or Maven Central. A spec must say to read any action SHA, tool version or file hash from a CI run log, never to invent one.
- Resolution: The registries can be reached now, and an action's SHA comes from `git ls-remote` (#209, 2027-01-02). RE-005 replaces this entry.
- Status: superseded
