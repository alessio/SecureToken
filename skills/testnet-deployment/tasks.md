# Tasks: testnet deployment

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (TD-001, TD-002, ...).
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
### TD-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### TD-003 [rule] Foundry output modes that leak secrets, and the env file forge loads
- Source: Researcher findings on #61 (2026-12-15), run on Foundry v1.9.0
- Detail: `forge script --json` prints the mnemonic (hex) and derived private keys in its trace; text output, broadcast files and cache files do not. Never run scripts with `--json`, `--debug` or `--dump`. Forge auto-loads `contracts/.env` (not the root `.env`): scripts refuse to run if `contracts/.env` exists and pass forge only an allowlisted environment. `vm.setEnv` is process-global and Foundry tests run in parallel, so no Foundry test sets env.
- Status: open

### TD-002 [decision] Sepolia is the target testnet
- Source: flow guide Stage 1 ("Sepolia (or Holesky)"), 2026-12-15
- Detail: Holesky has been retired as a public testnet, so the deployment targets Sepolia. Confirm with the owner before choosing any other network (Hoodi is the validator-focused successor to Holesky). An Ethereum Magicians thread proposes retiring Sepolia too, reportedly in 2027: confirm Sepolia's support window before the D1.5 broadcast (#69).
- Status: open

### TD-001 [question] Deployment inputs from the owner
- Source: flow guide Stage 1, `best-practice` release checklist item 7
- Detail: Needed before broadcasting: token name and symbol, supply, `recoveryDelay` (at least 2 days), the supply holder, a funded deployer key, a Sepolia RPC URL and an Etherscan API key. Secrets stay in the owner's environment.
- Status: open


## Closed
