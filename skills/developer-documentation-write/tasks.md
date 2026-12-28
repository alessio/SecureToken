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
- Source: #146 and its review, #147 (2026-12-28)
- Detail: enroll, send, veto, disable and execute passed with the console's built-in test wallet. With real MetaMask, the first transaction failed with code 4100. The pull request had listed real MetaMask, steps 1 and 5 to 7, and Sepolia as not checked, and all three must-fix findings of the review were in those parts. Listing them is not enough: run as much as you can, and ask the reviewer to try the rest.
- Status: open

### DW-001 [lesson] Two tests on one address leak state into each other
- Source: review of #146 (2026-12-28)
- Detail: with the Sepolia pages on the local test's ports, the console connected as the imported account, whose key is public, although another account was selected in MetaMask. The browser could also keep the old `config.js`, which leaves the phone page on the local chain. Give each test its own ports.
- Status: open

## Closed
