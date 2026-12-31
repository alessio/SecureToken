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
- Source: review of #146, corrected in a comment on #147 (2026-12-28)
- Detail: the review proposed swapping two calls and reported that it worked. It had been tried only on a page the wallet had never connected to. On an already connected page, sends still failed, which came out after #146 had merged. Test a proposed fix in every state a user can be in, or say which states you did not test.
- Status: open

### DR-001 [lesson] Following the guide with real software finds what reading does not
- Source: review of #146 (2026-12-28)
- Detail: the build and `cast` commands, keys and addresses were correct and CI was green. Yet a newcomer was stuck at step 3, could not get step 7's result, and in section 4 connected as an account whose key is public. Menu names, waits, a platform note and a symptom were wrong too.
- Status: open

## Closed
