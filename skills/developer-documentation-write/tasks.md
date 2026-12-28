# Tasks: writing developer documentation

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (DW-001, DW-002, ...).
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
### DW-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### DW-003 [lesson] A local chain's clock stops between transactions
- Source: `docs/smoke-testing.md` section 3.2, #146 (2026-12-28)
- Detail: anvil mines only on a transaction, so the console built request deadlines from an old block and the phone refused them. Found by reading how the deadline is made, not from any README. Look for hidden time and state like this before writing steps.
- Status: open

### DW-002 [lesson] A test double hid a first-run failure
- Source: review of #146, #147 (2026-12-28)
- Detail: the guide's steps passed with the console's built-in test wallet. With real MetaMask, the first transaction failed with code 4100. Verify with the reader's software, or say clearly that you did not.
- Status: open

### DW-001 [lesson] Two tests on one address leak state into each other
- Source: review of #146 (2026-12-28)
- Detail: serving the Sepolia pages on the local test's ports made the wallet offer the account with a public key, and the browser could keep the old `config.js`. Give each test its own ports.
- Status: open

## Closed
