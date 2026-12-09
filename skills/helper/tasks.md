# Tasks: helper

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (HE-001, HE-002, ...).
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
### HE-000 [kind] Short title
- Source: issue, PR or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### HE-001 [rule] Labels follow the lifecycle in CLAUDE.md §1
- Source: CLAUDE.md §1
- Detail: Each issue carries one `type:`, one `status:` and the `role:` that owns the next step. Labels are defined in `.github/labels.json`.
- Status: open

## Closed

(none yet)
