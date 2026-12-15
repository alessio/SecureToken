# Tasks: mobile authenticator

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (MA-001, MA-002, ...).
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
### MA-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### MA-002 [gap] Device-key backup: no BIP-39 derivation yet
- Source: `apps/mobile/README.md` "Gap found while doing this", #11
- Detail: The design derives the device key from a BIP-39 seed; no core implements it. Stage 2 cannot meet its recovery story until #11 lands or the design changes.
- Status: open

### MA-001 [gap] Native builds, devices and stores are out of environment
- Source: #15, `apps/mobile/README.md`
- Detail: Android and iOS builds, biometric tests, hardware keys and store test builds need the owner's machines and accounts. Cloud threads work on the core, ports and vectors.
- Status: open


## Closed
