---
name: testnet-deployment
description: Stage 1 of the TwoFactorToken flow - deploying the contract to a public testnet (Sepolia) and proving the flows end to end - Foundry deploy and walkthrough scripts in contracts/script, dry runs on a local anvil chain, deployment records in deployments/<network>/, release records and artefacts in releases/<version>/, explorer verification, and the testnet exit criteria. Use when writing or reviewing a deploy or walkthrough script, choosing deployment values, recording a deployment, or checking whether Stage 1 is done.
---

# Testnet deployment (Stage 1)

Read `tasks.md` in this folder first. Load `business-logic` for the rules and `best-practice` for the release checklist.

## What already exists

The contract `contracts/src/TwoFactorToken.sol` already implements the Stage 1 scope: reverting `transfer` and `transferFrom`, `secureTransfer`, `enroll`, `setAuthenticator` / `setGuardian` / `setBackup`, guardian recovery with a doubling delay and a 3-veto wallet budget, EIP-712 digests, nonces, deadlines and OpenZeppelin ECDSA (which rejects high-s signatures). Stage 1 is mostly deployment, scripting and evidence, not new contract logic. Any change to token logic needs the owner (`skills/adviser/SKILL.md`, "How to decide" step 4).

## Layout

| Path | Holds | Committed |
|---|---|---|
| `contracts/script/` | Foundry scripts: `Deploy.s.sol`, `Walkthrough.s.sol`, `Checks.s.sol`, and `DeployFast.s.sol` for test runs only | yes |
| `deployments/<network>/TwoFactorToken.json` | One record per deployment (format in `deployments/README.md`) | yes |
| `releases/<version>/RELEASE.md` | Release notes, checklist, deployment links | yes |
| `releases/<version>/artefacts/` | ABI, standard-JSON input, `SHA256SUMS` | yes |
| `artefacts/` | Raw build output before a release picks from it | no (gitignored) |
| `contracts/broadcast/` | Foundry broadcast logs | no (gitignored) |

## Rules

- **Dry run first.** Every script runs against a local anvil chain in CI (see `tools/test-chain`) before anyone broadcasts to a public network. A script that has not passed locally is not broadcast.
- **No secrets in the repo, the logs or the cache.** The deployer key, RPC URL and explorer API key come from the environment (`.env` is gitignored and Claude may not read it). Never pass a key on a command line that is logged. Never memoize anything that touches them.
- **Deployment values are chosen on purpose:** `recoveryDelay` is at least 2 days (the contract enforces this) and is stated in the record. Only the testnet-only fast token has a shorter one. The supply holder is named, and its enrollment is the first walkthrough step (R16).
- **Broadcasting is the owner's action.** A thread prepares the exact command and the expected record, then stops and asks.
- **Every public deployment gets a record** (except a fast token's, below) in `deployments/<network>/`, with the address, chain ID, tx hash, block, constructor arguments, compiler settings, commit and explorer link, and a release in `releases/`.
- **Receipts are polled.** Never read a receipt right after sending; wait for inclusion (anvil 1.9.0 can return before mining).
- **The repo says research code.** Every release note and the README carry the notice: research code, not audited, testnet only.

## Which run to use

| Run | When | Token | Record |
|---|---|---|---|
| **Fork rehearsal** | After a change to a script, or before a release run. Nothing is broadcast | The real one, on a local fork. Not in the release checkout from its step 6 until its evidence is committed: it would write over that run's files and `checks-waiting.log` | None |
| **Fast run** | Repeated runs on Sepolia: a wait of about 20 minutes | `FastRecoveryToken` | None |
| **Release run** | Once for each change of the contract's bytecode: a wait of at least 4 days | `TwoFactorToken` | `deployments/sepolia/` and `releases/` |

The commands are in `contracts/script/README.md`: "Sepolia: the owner's steps" and "Sepolia: a fast run". A fast run has its own checkout and its own phrase, and is never release evidence. Never shorten the delay of `TwoFactorToken` to save time.

## The walkthrough (from the flow guide)

1. Bob (the supply holder after enrolling) sends to Locked Alice.
2. Alice enrolls with a device signature.
3. Alice sends to unenrolled Clare with `secureTransfer`.
4. Clare enrolls later and her whole balance becomes spendable.

Add the recovery path as well: the guardian proposes, the owner's wallet key vetoes (this deletes the pending recovery and raises the veto count to 1), the guardian proposes again, and anyone executes after the new wait of `recoveryDelay * 2` (at least 4 days on a public testnet with a 2-day delay). A veto never extends a pending recovery; it cancels it. The script is split into steps that can be resumed across those days.

## Exit criteria

- Locked, Enrolled and Recovering are each reached on the testnet and recorded with tx hashes.
- Replay, expired deadline and role-collision cases revert as designed (local tests, plus at least one of each confirmed on testnet with `eth_call`).
- The research-only notice is in the repo and the release.

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for this stage, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
