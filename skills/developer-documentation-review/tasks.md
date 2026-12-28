# Tasks: reviewing developer documentation

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (DR-001, DR-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing practice to follow on every task
  - `gap`: a known weakness in the code, tooling or docs
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### DR-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### DR-002 [lesson] A suggested fix needs the states a real user is in
- Source: reviews of #146 and #148 (2026-12-28)
- Detail: swapping two calls fixed a new page but not one the wallet had already connected. That was found only by testing an already-connected page.
- Status: open

### DR-001 [lesson] Following the guide with real software finds what reading does not
- Source: review of #146 (2026-12-28)
- Detail: the commands, keys and addresses were all correct and CI was green, yet a newcomer was stuck at the third step, and menu names, waits, a platform note and a symptom were wrong.
- Status: open

## Closed
