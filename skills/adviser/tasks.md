# Tasks: adviser

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (AD-001, AD-002, ...).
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
### AD-000 [kind] Short title
- Source: issue, PR or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### AD-005 [decision] Role models: Opus for Adviser and Researcher, Sonnet for Helper and Implementer
- Source: owner request in the session chat (2026-12-10)
- Detail: Adviser and Researcher run on Opus, Helper and Implementer on Sonnet, all at default effort. The Reviewer stays on Opus at max. Supersedes AD-001. The authoritative setting is the role table in CLAUDE.md §2.
- Status: open

### AD-004 [rule] Phase 2 entry conditions for #7
- Source: #22 decision, #37 decision, #7 comments (2026-11)
- Detail: #7 (the EIP-7702 fix) starts only when S1.4 (#6) is done, no `forge` or `echidna` known gap is on `main`, and `mutants` meets its baseline on `main`. While a contract gap exists, no Solidity PR may merge except that gap's fix.
- Status: open

### AD-003 [decision] Imported test tooling may change before the baseline
- Source: owner decision 9 on #1 (2026-11-20)
- Detail: "No changes before the baseline" covers the token and its tests, not imported test tooling such as `contracts/run_mutants.py`.
- Status: open

### AD-002 [rule] Known gaps follow tools/ci/README.md
- Source: #22 decision, owner decision 5 on #1 (2026-11-18)
- Detail: A missed baseline is green only as a registered gap tied to an open `type:bug`. Every gap on a JS job or `mutants` needs an Adviser decision. Lowering a `forge` or `echidna` baseline needs the owner.
- Status: open

## Closed

### AD-001 [decision] The Adviser runs on Opus at xhigh
- Source: owner decision 8 on #1 (2026-11-19)
- Detail: Replaces Fable at max. The authoritative setting is the role table in CLAUDE.md §2.
- Status: superseded by AD-005
