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

### TD-007 [decision] Fast runs for testing, release runs for evidence
- Source: owner's approval of #159 parts A, B and C (2026-12-29); #160, #161. The rule on phrases is not in #159: the owner decides it with the approval of PR #164.
- Detail: Repeated Sepolia runs use the testnet-only `FastRecoveryToken` (`DeployFast.s.sol`, a wait of about 20 minutes). A release run is needed once for each change of the contract's bytecode. `TwoFactorToken` and its 2-day minimum do not change. A fast run has its own checkout, because forge keeps one recovery file per script and chain (TD-006), and its own phrase, which fast runs may share. A whole fast run uses about 32 million gas on Sepolia's rules, nearly all for the deployment: do not measure it with anvil's `--hardfork osaka`, which gives 5 million.
- Status: open

### TD-006 [lesson] Concurrent broadcasts and RPC URLs in errors
- Source: PR #93 reviews (2026-12-18, 2026-12-23), #97
- Detail: Forge's recovery state for a script and chain lives in `contracts/cache/<Script>.s.sol/<chainId>/`, shared by every broadcast folder, so two broadcasts of one script to one chain must never run at once from one checkout (#97). In transport errors, forge and cast 1.9.0 print only `scheme://host:port` of the RPC URL; `cast ... --json` writes the error as a JSON envelope on stdout, so check a fetched receipt file before using it.
- Status: open

### TD-005 [decision] CI rehearses the Sepolia signing path with public dev keys only
- Source: Adviser decision on #67 (https://github.com/alessio/SecureToken/issues/67#issuecomment-7810283338, 2026-12-17), implemented in D1.3d (#82, PR #86)
- Detail: The runbook's public commands must be ones CI has run. The dry-run helper rehearses the keystore path (`--account` plus `--sender`, no `--unlocked`, `--broadcast --slow --non-interactive`, actors starting at zero ether) under these bounds: it accepts only the public test mnemonic's anvil accounts and resolves the keystore's address before spawning forge; it takes no other signer flag (`--private-key`, `--mnemonic*`, `--password`, `--sig`, the TD-003 flags); and it runs only against a local chain whose `eth_chainId` is 31337, so a local fork of Sepolia is refused.
- Status: open

### TD-004 [lesson] Keystore signing and interrupted broadcasts (D1.3d findings 1, 2 and 5)
- Source: D1.3d findings on #82 (2026-12-17), Foundry v1.9.0
- Detail:
  - `--account` takes an absolute path: forge joins the name onto `~/.foundry/keystores`, and an absolute name replaces that folder, so CI passes `--account <absolute path>` without changing `HOME`, and the runbook passes a keystore name.
  - `--non-interactive` does not stop the keystore password prompt. Without `--password-file`, forge simulates, then waits at `Enter keystore password:` in a terminal; without a terminal it fails after the simulation with `os error 6` and sends nothing. The runbook keeps `--non-interactive` and the owner types the password; CI adds `--password-file`.
  - With a transaction that never mines, `--timeout` only prints a warning and forge waits for ever, so a kill is the only way to stop it. After the kill, every run of that script on that chain is refused with "unfinished operations" until `--start-fresh`, which archives the recovery state and carries on from the chain. The killed run's `run-latest.json` has hashes only for what was sent, and no receipts; `record walkthrough --receipt` and `walkthrough execute-after` handle such runs (D1.3e).
- Status: open

### TD-003 [rule] Foundry and solc modes that leak secrets or read config the caller did not choose
- Source: Researcher findings on #61 (2026-12-15), run on Foundry v1.9.0; extended 2026-12-16 with the review findings on PR #73 (D1.1, #65) and PR #74 (D1.2, #66), and on 2026-12-17 with the PR #79 (D1.3b, #71) reviews 6380603304 and 6380828904
- Detail: `forge script --json` prints the mnemonic (hex) and derived private keys in its trace; text output, broadcast files and cache files do not. Never run scripts with `--json`, `--debug` or `--dump`. Forge auto-loads `contracts/.env` (not the root `.env`): the dry-run helper (`tools/script-dry-run`) refuses to run if `contracts/.env` exists and passes forge only an allowlisted environment; the scripts themselves do not check. `vm.setEnv` is process-global and Foundry tests run in parallel, so no Foundry test sets env.
- Detail (added 2026-12-16):
  - `--format-json` is a hidden alias of `--json` and leaks the same way. `--decode-internal` prints the arguments of internal calls, private keys included, even in text output. The full deny list is `--json`, `--format-json`, `--debug`, `--dump` and `--decode-internal`; any tool that runs forge rejects them in caller-supplied arguments.
  - Forge reads every `FOUNDRY_*` and `DAPP_*` environment variable as config, matching the prefix in any letter case. `FOUNDRY_ETH_RPC_URL` overrides `--rpc-url` on the command line, so a stray variable can redirect a broadcast to another chain. Tools that run forge pass an allowlist of variable names and of extra arguments, never a denylist.
  - solc run with `cwd="/"` and standard-JSON input still reads any file named in `sources.*.urls` or reached through an import: running in `/` alone does not stop it. So every solc call that takes standard JSON passes `--no-import-callback`.
  - A mistyped mnemonic can be echoed in full (PR #79 review). If every word is a valid BIP-39 word but the phrase is invalid (a missing word, two words swapped, or a word mistyped into another listed word), forge prints the whole phrase at default verbosity, in plain text in both stdout (the failing call's trace) and stderr (`Error: script failed`), and hex-encoded in stderr (`Failed to decode return value`); `cast wallet address --mnemonic` echoes it too. A word outside the list echoes only that word. So no doc may claim the mnemonic is never logged without this exception; a log from such a run holds the mnemonic: delete it and move to a new throwaway mnemonic, since the logged phrase is one edit away from the real one; and runs are not `tee`d to a file until the mnemonic is known to be valid.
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
