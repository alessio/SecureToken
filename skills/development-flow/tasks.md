# Tasks: development flow

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (DF-001, DF-002, ...).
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
### DF-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### DF-003 [question] May Stage 3 start on a console demo before Stage 2 is done?
- Source: PR #70 review, 2026-12-15
- Detail: The gate rule says no. Real-device app builds are out of environment (#15), so the owner may choose to start feedback on the console demo against Sepolia. Record the decision on #63.
- Status: open

### DF-002 [rule] Owner-only actions stop the thread
- Source: owner prompt 2026-12-15 ("Execute the workflow"), CLAUDE.md
- Detail: Public transactions, explorer verification, store submissions, forum posts and the ethereum/ERCs pull request are the owner's. Threads prepare the exact command or text, record it on the stage issue, and ask.
- Status: open

### DF-001 [question] The flow guide and the canonical contract disagree on authenticator kinds
- Source: `docs/guide/twofactortoken-flow.md` (Stage 3 question 4, risk 4) against `contracts/src/TwoFactorToken.sol` `_checkAuthenticatorSignature`, plan #1 decision 2
- Detail: The guide says the authenticator must be an ordinary key unless an ERC-1271 path is added. The canonical token already accepts ERC-1271 authenticators (decision 2), with the EIP-7702 fix tracked in #7. The Adviser decides whether the guide is updated or the question is reframed for Stage 3. Do not change the contract or the guide silently.
- Status: open


## Closed
