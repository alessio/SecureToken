# Foundry scripts (Stage 1)

Deploy and walkthrough scripts for the testnet stage. See `skills/testnet-deployment`.

- Each script runs against a local anvil chain first (`tools/test-chain`), in CI, before any public broadcast.
- Keys, RPC URLs and explorer keys come from the environment, never from files in the repo.
- Broadcasting to a public network is the owner's action.

Scripts are added by the Stage 1 specs on plan 0002: `Deploy.s.sol` (D1.1), `Walkthrough.s.sol` (D1.3a) and `Checks.s.sol` (D1.3b). `DeployFast.s.sol` (#160) is for test runs only.

## Deploy (`Deploy.s.sol`, D1.1)

`script/Deploy.s.sol:Deploy` deploys `TwoFactorToken`. The deployer (`msg.sender`) is the supply holder and the token starts Locked. The script reads no key, RPC URL or explorer key: the signer comes from forge's own flags (`--account` on Sepolia, `--unlocked --sender` on anvil).

| Variable | Meaning |
|---|---|
| `TOKEN_NAME` | ERC-20 name; also the EIP-712 domain name. Not empty. |
| `TOKEN_SYMBOL` | ERC-20 symbol. Not empty. |
| `TOKEN_SUPPLY` | Total supply in base units (`1e24` is accepted). Not zero. |
| `RECOVERY_DELAY` | Seconds, from 2 days (172800, the contract's minimum) to 30 days (2592000, a script guard that catches a delay typed in milliseconds). |
| `TARGET_CHAIN_ID` | The chain you mean to deploy to. Must equal the connected chain, which must be 31337 (anvil) or 11155111 (Sepolia). |

All five are required, with no defaults. A missing or unparsable one fails with forge's message naming the variable.

Guards, checked before anything is sent, in this order (the first failure wins): `EmptyName`, `EmptySymbol`, `ZeroSupply`, `DelayTooShort(given, min)`, `DelayTooLong(given, max)`, `ChainNotAllowed(chainId)`, `ChainMismatch(expected, actual)`. `run()` first refuses the Foundry default sender with `DefaultSender` (no `--sender` or `--account` was given). After deploying, the script checks the name, symbol, supply, delay, the deployer's balance and that the deployer is Locked (`PostCondition(what)`), then logs one line with the address and the values.

Never run these scripts with `--json` (or its alias `--format-json`), `--debug`, `--dump` or `--decode-internal`: `--json` prints the mnemonic and derived private keys in forge's trace, and `--decode-internal` prints internal-function arguments, keys included, in text traces. **An invalid mnemonic is echoed.** If every word of `WALKTHROUGH_MNEMONIC` is a BIP-39 word but the phrase is invalid (a word missing, two words swapped, a word mistyped into another listed word), forge rejects it in `vm.deriveKey` and prints the whole phrase at default verbosity, in plain text in both stdout (forge's failing-call trace) and stderr (`Error: script failed: ...`), and hex-encoded in stderr (`Failed to decode return value: 0x...`); `cast wallet address --mnemonic` echoes it too. A word outside the list echoes only that word. A log of such a run contains the mnemonic: delete it and use a new throwaway mnemonic, and do not `tee` a run to a file until the mnemonic is known to be valid (for example with `cast wallet address --mnemonic <file>`, where the file holds only the phrase and is deleted afterwards: unlike the phrase as an argument, it stays off the process's command line, but a rejected phrase is still echoed to the terminal). Keep `.env` at the repository root (forge loads `contracts/.env` into every run; the dry-run helper refuses to run beside one). The template is `deploy.env.example`.

### Local dry run

Start `anvil` in one terminal, set the five variables (`TARGET_CHAIN_ID=31337`), then from `contracts/`:

```sh
forge script script/Deploy.s.sol:Deploy --rpc-url http://127.0.0.1:8545 --broadcast --slow --non-interactive --unlocked --sender <anvil account 0>
```

The public command is the runbook's (D1.4), not this README's. CI runs the same script against a real anvil chain through `tools/script-dry-run`, and also rehearses the keystore signing path (`--account`, `--password-file`, `--sender`, no `--unlocked`) there (`signer.dryrun.test.cjs`).

### Tests

```sh
FOUNDRY_TEST=script/test forge test # 67 tests
```

Run from `contracts/`. The tests under `script/test/` run only with `FOUNDRY_TEST=script/test`, and plain `forge test` does not run them, so the `contracts` suite stays at 42. They are 13 for Deploy (`DeployScript.t.sol`), 8 for DeployFast (`DeployFastScript.t.sol`), 31 for the walkthrough (`WalkthroughScript.t.sol`) and 15 for Checks (`ChecksScript.t.sol`, with the test-only `LenientToken`, `WrongErrorToken`, `PaddedLockedToken` and their `ForwardingToken` base). The dry-run tests (48) are in `tools/script-dry-run`.

## Fast token (`DeployFast.s.sol`, #160)

`script/DeployFast.s.sol:DeployFast` deploys `FastRecoveryToken`, a **testnet-only** copy of `TwoFactorToken` whose recovery delay is minutes. With `RECOVERY_DELAY=600` (10 minutes) the walkthrough waits about 20 minutes instead of 4 days. Use it for repeated test runs, never as release evidence: it gets no deployment record. The commands are in "Sepolia: a fast run" below.

It takes the same five variables as Deploy, with two different rules: `RECOVERY_DELAY` is from 300 (5 minutes) to 3600 (1 hour), and `TOKEN_NAME` starts with `TEST `. Each script refuses the other's values. `Walkthrough.s.sol` and `Checks.s.sol` work on it unchanged. Run Checks before the wait after the walkthrough's first run is over: later, `early-execute` is skipped.

`script/fast/FastRecoveryToken.sol` is made from `src/TwoFactorToken.sol` and differs only in its name, a notice, `MIN_RECOVERY_DELAY` and a constructor check that refuses every chain except Sepolia and anvil (31337). Never edit it. After a change to the contract, run this from the repository root (a test fails until you do):

```sh
python3 tools/deploy/deploy_tool.py fast-token write
```

## Walkthrough (`Walkthrough.s.sol`, D1.3a)

`script/Walkthrough.s.sol:Walkthrough` plays the flow guide's walkthrough on a deployed token: Locked, Enrolled and Recovering, then a recovery to a new device. On Sepolia the recovery wait is real time (2 x `recoveryDelay` after one veto, at least 4 days), so the script stops at the wait and carries on later.

**The resume rule: run it again; it does what is due.** Each run reads the chain and sends, in order, every step that is due and possible now, one transaction per step. A step already done is skipped, so a run never repeats one, whatever interrupted the last. Logs show `resume after <unix seconds> (<n> s from now)` at the wait. That time is the simulation's: on a live chain the transaction is mined a little later, so it can be early: by about 12 s on anvil, and by up to several minutes on Sepolia, where `recovery-repropose` is the 12th transaction of the first run and `--slow` waits for each one to be mined (about one 12 s slot each). A run that is too early only reports `waiting` again. The authority is the chain: `pendingRecovery(alice).executeAfter`, or the `executeAfter` of the `RecoveryProposed` event in the receipt.

The script prints its result in `== Return ==`: `steps` (the step ids sent in this run, space separated, in broadcast order), `status` (`complete`; `waiting`, stopped at the recovery wait, with `resumeAt` the pending `executeAfter`; `stopped`, which means the run just sent `WALKTHROUGH_STOP_AFTER`) and `resumeAt` (0 unless waiting). A run that sends nothing writes no `run-latest.json`; its result is only in stdout. `WALKTHROUGH_STOP_AFTER` stops a run only after it sends that step (an id that was done earlier is ignored). The ids that can be stopped after are the eleven in the table below, not the `fund-*` ones.

| Variable | Meaning |
|---|---|
| `TOKEN_ADDRESS` | The deployed `TwoFactorToken` (required) |
| `TARGET_CHAIN_ID` | The chain you mean to use, 31337 or 11155111; must equal the connected chain (required) |
| `WALKTHROUGH_MNEMONIC` | A fresh throwaway mnemonic from `cast wallet new-mnemonic`, testnet only (required). A release run gets a new one. Fast runs share one of their own. The script never logs, returns or writes it, but forge can: see "An invalid mnemonic is echoed" in the warning under Deploy (an invalid phrase is echoed). |
| `WALKTHROUGH_GAS_TOPUP` | Wei the holder tops each of Alice, Clare and the guardian up to (default `0.01 ether`, at most `0.1 ether`) |
| `WALKTHROUGH_STOP_AFTER` | A step id to stop after (default: none) |

Leave the two optional variables unset (commented out in `deploy.env.example`) rather than empty.

### Actors

The holder is the deployer: the broadcast sender (`--account` on Sepolia, `--unlocked --sender` on anvil), who holds the supply (R16). It enrolls itself and relays every `secureTransfer` and `executeRecovery`, so the device keys never pay gas. The others are derived from the mnemonic (path `m/44'/60'/0'/0/<index>`), and the holder must not be one of them (`ActorCollision(index)`).

| Index | Actor | Sends |
|---|---|---|
| none | holder wallet | `enroll` for itself; relays every `secureTransfer` and `executeRecovery`; sends the gas top-ups |
| 0 | holder device | signs only |
| 1 | Alice wallet | `enroll`, `cancelRecovery` |
| 2 | Alice device | signs only |
| 3 | Alice's new device (the recovery target) | signs only |
| 4 | Alice's guardian | `proposeRecovery` twice |
| 5 | Clare wallet | `enroll` |
| 6 | Clare device | signs only |

### Steps

| # | Id | Done when | State shown |
|---|---|---|---|
| 1 | `holder-enroll` | the holder's authenticator is its device | holder Enrolled |
| 2 | `holder-to-alice` | `nonces(holder) >= 2` | Alice **Locked** receives 100 |
| 3 | `alice-enroll` | Alice has an authenticator | Alice **Enrolled** (guardian set) |
| 4 | `alice-to-clare` | `nonces(alice) >= 2` | Clare Locked receives 40 |
| 5 | `clare-enroll` | Clare has an authenticator | Clare Enrolled |
| 6 | `clare-spends-all` | `nonces(clare) >= 2` | Clare's whole balance is spendable |
| 7 | `recovery-propose` | `vetoCount(alice) >= 1`, a recovery is pending, or Alice is on the new device | Alice **Recovering** |
| 8 | `recovery-veto` | `vetoCount(alice) >= 1` or Alice is on the new device | the pending recovery is deleted, `vetoCount` is 1 |
| 9 | `recovery-repropose` | a recovery is pending with `vetoCount` 1, or Alice is on the new device | Recovering again, wait = 2 x delay |
| | (wait) | `block.timestamp >= executeAfter` | the run returns `waiting` |
| 10 | `recovery-execute` | Alice's authenticator is the new device | Alice on the new device, `vetoCount` 0 |
| 11 | `alice-spends-new-device` | `nonces(alice) >= 3` | recovery works: the new device signs, the old one is revoked |

A veto deletes the pending recovery (it does not extend a wait); the guardian proposes again and the wait is `recoveryDelay x 2^vetoCount`. Right before a transaction from Alice, Clare or the guardian, if that actor holds less than `topUp / 2`, the holder sends the difference up to `topUp` as step `fund-alice`, `fund-clare` or `fund-guardian`.

Checked before anything is sent, in this order: the chain (`ChainNotAllowed`, `ChainMismatch`), `TopUpTooLarge`, `UnknownStep`, `ActorCollision`; then the chain's state, as `UnexpectedState(what)`: `holder-device` (enrolled with another device), `holder-disabled`, `alice-not-locked` (when step 2 is due), `HolderBalanceTooLow(needed, have)` (step 2), `clare-not-locked` (step 4 due), `alice-guardian`, `alice-device` (neither her first device nor the new one), `recovery-target` (pending to another device) and `recovery-state` (`vetoCount` 2 or more with nothing to continue). A top-up that fails reverts as `UnexpectedState("fund-failed")`.

**Never run these scripts with `--json`, `--debug` or `--dump`** (or `--format-json`, `--decode-internal`): with `--json`, forge's trace holds the mnemonic (hex-encoded) and the derived private keys. At default verbosity and with `-vvvv`, with a valid mnemonic, neither the mnemonic nor a key appears in stdout, stderr, the broadcast files or forge's `cache/` (test 18 in `tools/script-dry-run`). The throwaway keys are testnet keys held in the environment only.

Use `--broadcast --slow` (each step's sender depends on the one before). If a broadcast stops part-way, whether forge is killed or an RPC call fails (for example `No Signer available`), forge keeps a recovery file, `contracts/cache/Walkthrough.s.sol/<chain id>/run-latest.json.recovery.json`, and refuses the next run with "previous broadcast has unfinished operations". The file is per script and chain id, not per node, so a fresh anvil with the same chain id is refused too (delete the file, or use `--start-fresh`). Before `--start-fresh`, wait until every transaction already sent is mined: the new run re-simulates from the chain, and a step whose transaction is still pending would be sent again. Then run it again with `--start-fresh`, and the script carries on from the chain. Keep the archived `run-latest.<ms>.json` of the interrupted run (a killed run writes no `run-<ms>.json`; `--start-fresh` renames that folder's `run-latest.json` to `run-latest.<ms>.json`), then run `record walkthrough` (`tools/deploy`) with every run file; for each transaction it names as having no receipt, pass `cast receipt <hash> --json` with `--receipt` (its error prints that command). A transaction that never mined is left out when a later run sends the same step again, so one that was dropped and sent again needs no receipt, and a receipt for it is refused ("already has a receipt"). On anvil, `--unlocked` makes forge send every transaction through the RPC, so anvil must hold the derived keys: start it with `--mnemonic` and the public test mnemonic (`abandon abandon ... about`), never the real `WALKTHROUGH_MNEMONIC` (anvil prints every account's private key at startup, and `--mnemonic` puts the phrase on the process's command line), and run from one of its later accounts (index 7 or more). On Sepolia the holder signs with `--account` and the derived keys sign locally.

### Local dry run (anvil, with `evm_increaseTime`)

Start `anvil --mnemonic "<the public test mnemonic>" --accounts 8` (never the real `WALKTHROUGH_MNEMONIC`), deploy with `Deploy.s.sol` from account 7, then from `contracts/`:

```sh
forge script script/Walkthrough.s.sol:Walkthrough --rpc-url http://127.0.0.1:8545 --broadcast --slow --non-interactive --unlocked --sender <anvil account 7>
# the script stops at "waiting"; move the chain past the wait, then run the same command again
cast rpc evm_increaseTime <resumeAt minus the latest block time> --rpc-url http://127.0.0.1:8545
cast rpc evm_mine --rpc-url http://127.0.0.1:8545
```

CI runs the same flow through `tools/script-dry-run` (`walkthrough.dryrun.test.cjs`). The public command is the runbook's (D1.4), not this README's.

## Checks (`Checks.s.sol`, D1.3b)

`script/Checks.s.sol:Checks` checks the revert cases of the Stage 1 exit criteria against a deployed token's real state, as `eth_call`s: it sends nothing. Each check pranks a sender (`vm.prank`) and makes a low-level call that must revert with exactly one error; it passes only if the call reverted with that selector and no other data, and otherwise the script fails with `CheckFailed(id, expected, returned)` (`returned` is the call's return data when it succeeded). A check whose condition does not hold is skipped, not failed. The script never starts a broadcast (a test asserts it), so it needs no signer and writes no `run-latest.json`; and `--json` would leak the mnemonic, so its result is the log lines below, at default verbosity, which carry no secret.

| Variable | Meaning |
|---|---|
| `TOKEN_ADDRESS` | The deployed `TwoFactorToken` (required) |
| `TARGET_CHAIN_ID` | The chain you mean to use, 31337 or 11155111; must equal the connected chain (required) |
| `WALKTHROUGH_MNEMONIC` | The walkthrough's mnemonic, for the same actors (required). The script never logs, returns or writes it, but forge can: if every word is a BIP-39 word and the phrase is invalid (a word missing, swapped, or mistyped into another listed word), prints the whole phrase at default verbosity, in plain text in both stdout (forge's failing-call trace) and stderr (`Error: script failed: ...`), and hex-encoded in stderr (`Failed to decode return value: 0x...`). Such a log holds the mnemonic: delete it, use a new throwaway mnemonic, and do not `tee` a run to a file until the mnemonic is known to be valid. |
| `HOLDER_ADDRESS` | The deployer's address (required). Not `msg.sender`: this script has no signer. |

The actors are the walkthrough's (same mnemonic, same indices; table above). `L` is `address(uint160(uint256(keccak256("TwoFactorToken.checks.locked"))))`, an address that never enrolls (`LOCKED_PROBE`). Deadlines are `block.timestamp + 1 hours` unless stated.

| Id | Runs when | Call (from, function) | Must revert with | Rule |
|---|---|---|---|---|
| `locked-transfer` | always | `L`: `transfer(holder, 1)` | `Locked()` | R2 |
| `two-factor-required` | the holder is enrolled | holder: `transfer(alice, 1)` | `TwoFactorRequired()` | R2 |
| `replay` | the holder is on its device and `nonces(holder) >= 1` | `L`: `secureTransfer(holder, alice, 1, nonces(holder) - 1, deadline, sig by the holder's device)`: a valid signature over a consumed nonce | `BadNonce()` | R6 |
| `expired` | the holder is on its device | `L`: `secureTransfer(holder, alice, 1, nonces(holder), block.timestamp - 1, sig)` | `Expired()` | R6 |
| `collision-enroll` | always | `L`: `enroll(L, 0, 0, 0, deadline, "")` (the device is the account) | `InvalidAuthenticator()` | R4 |
| `collision-recovery` | Alice is enrolled with the guardian | the guardian: `proposeRecovery(alice, guardian)` | `InvalidAuthenticator()` | R10 |
| `early-execute` | a recovery is pending on Alice and `block.timestamp < executeAfter` | `L`: `executeRecovery(alice)` | `RecoveryNotReady()` | R12, R14 |
| `revoked-device` | Alice is on her new device | `L`: `secureTransfer(alice, holder, 1, nonces(alice), deadline, sig by Alice's first device)` | `BadSignature()` | R7, R14 |

Replay is the contract's exact-nonce rule: the check presents a correctly signed message whose nonce is already consumed. Repeating a mined transaction byte for byte is not used, because its 1-hour deadline has passed by then and it would fail with `Expired`, which the contract checks first.

Each check that passes logs one line, the contract with D1.3c, and `passed` and `skipped` (in `== Return ==`, with `blockNumber`) are the space-separated ids:

```
CHECK <id> <ErrorName> block=<block.number> from=<EIP-55 address> to=<token> data=0x<calldata>
```

The calldata holds only public values and signatures by throwaway testnet keys over test transfers that cannot succeed. To repeat a line: `cast call --from <from> <to> <data> --block <block> --rpc-url <rpc>` must fail with the selector of `<ErrorName>` (`cast sig "<ErrorName>()"`); the dry-run tests do exactly that for every line.

### Local dry run

After the walkthrough's local dry run (above), from `contracts/`, with `TOKEN_ADDRESS`, `TARGET_CHAIN_ID=31337`, `WALKTHROUGH_MNEMONIC` (the public test mnemonic) and `HOLDER_ADDRESS` (anvil account 7) set:

```sh
forge script script/Checks.s.sol:Checks --rpc-url http://127.0.0.1:8545 --non-interactive
```

There is no `--broadcast`, `--unlocked` or `--sender`. Never add `--json`, `--debug`, `--dump` or `--decode-internal` (see the warning under the walkthrough). The Sepolia commands (run `Checks` once while waiting and once after completion, `tee` the log, then repeat each line with `cast call`) are the D1.4 runbook's, not this README's. CI runs the same flow through `tools/script-dry-run` (`checks.dryrun.test.cjs`).

## Sepolia: the owner's steps

D1.5 (#69) broadcasts the token to Sepolia and records it. **Every step below is the owner's: a thread never runs one** (no tag, no broadcast, no verification; `skills/development-flow`, owner-only actions). Each step says the command, what to expect and what to paste back to #69. Run commands from `contracts/` unless a step says the repository root. The four `forge script` commands are, flag for flag, the ones `tools/script-dry-run` runs in CI on the keystore path (`signer.dryrun.test.cjs`, test 1), apart from the differences recorded there: `--rpc-url`, the `--account` value (a keystore name here, a file there) and `--password-file` (CI only: here you type the keystore password at forge's prompt, and never pass it as an argument). `tools/deploy/tests/test_runbook.py` checks this section. This is the release run. For a repeated test run, use "Sepolia: a fast run" below.

1. **Before you start.**
   - Install Foundry v1.9.0 (`foundryup --install v1.9.0`; `forge --version` shows commit 6056c58), Node from `.nvmrc` with `npm ci` at the repository root, and Python 3.
   - Confirm on #69 that Sepolia is still supported for the planned window (TD-002), and that at least 0.1 Sepolia ETH is on the deployer.
2. **Secrets stay local.**
   - `cp deploy.env.example .env` at the repository root. Never use `contracts/.env`: forge loads that file into every run, and `tools/script-dry-run` refuses to run beside it.
   - Import the deployer key into a Foundry keystore: `cast wallet import deployer --interactive`. The key is typed at a prompt, never on a command line or in a file in the repository. Set `DEPLOYER_ACCOUNT=deployer`, and set `HOLDER_ADDRESS` to the output of `cast wallet address --account deployer` (it asks for the keystore password).
   - Make the walkthrough mnemonic with `cast wallet new-mnemonic` **in a terminal that is not recorded**: it prints the phrase and the derived private keys. Put the phrase only in `.env`, then clear the scrollback.
   - **`.env` is read by the shell** (`. ./.env` below), so put every value in single quotes (not only those with spaces; an unquoted URL containing `&` fails, though safely): `WALKTHROUGH_MNEMONIC='word1 word2 ... word12'` and `TOKEN_NAME='My Token'`. Unquoted, the shell runs the second word as a command, leaves the variable unset, and can print words of the phrase (some BIP-39 words are shell commands).
   - Load the file from the repository root, then go to `contracts/`:
     ```sh
     set -a; . ./.env; set +a
     cd contracts
     ```
   - Check the phrase straight away, on the value the shell loaded (not a second copy), as "An invalid mnemonic is echoed" under Deploy says. The phrase goes through a temporary file, never a command line. A valid phrase prints its address:
     ```sh
     f=$(mktemp) && printf '%s\n' "$WALKTHROUGH_MNEMONIC" > "$f" && cast wallet address --mnemonic "$f"; rm -f "$f"
     ```
     **No later step `tee`s output to a file until this check passes.** If any run ever echoes the phrase (TD-003: every word is a BIP-39 word but the phrase is invalid), delete that log and the scrollback and make a new mnemonic: the logged phrase is one edit away from the real one.
   - Check that no forge config variable is set, in the shell or in `.env`, in any letter case, printing names only. Both commands must print nothing, because `FOUNDRY_ETH_RPC_URL` silently overrides `--rpc-url` (TD-003):
     ```sh
     env | cut -d= -f1 | grep -i -E '^(foundry|dapp)_'
     cut -d= -f1 ../.env | grep -i -E '^[[:space:]]*(export[[:space:]]+)?(foundry|dapp)_'
     ```
3. **Never do this.**
   - Never add `--json`, `--format-json`, `--debug`, `--dump` or `--decode-internal` to a `forge script` command (TD-003: the JSON trace prints the mnemonic and the derived keys, and `--decode-internal` prints internal-call arguments, keys included).
   - Never use `--sig`: raw calldata can call `Walkthrough.advance`, which takes the mnemonic, and the trace would print it.
   - Never pass `--private-key`, `--mnemonic`, `--etherscan-api-key` or `--password` on a command line: it ends up in your shell history.
   - The dry-run helper refuses all of these, and the commands in this section are the only ones to run.
   - Never paste `.env`, anything under `contracts/cache/` (it holds the RPC URL) or terminal output from step 2 anywhere. `contracts/broadcast/` holds only public data, but it is gitignored: copy the files D1.5 needs into its PR.
4. **Check out the release.**
   - Tag the merge commit of the release PR with a plain annotated tag (your answer to Q1 on #69), then push it:
     ```sh
     git tag -a v0.1.0-testnet <sha> -m "v0.1.0-testnet"
     git push origin v0.1.0-testnet
     ```
   - Deploy only from `git checkout v0.1.0-testnet`, with `git status --porcelain` empty.
   - An untracked file makes that output non-empty, so until step 6 has deployed keep any log of your own, such as a build log, outside the repository. The logs of steps 9 and 11 stay in `contracts/`, where step 12 reads them.
   - Then install the packages, build and export, so the bytecode you deploy is the released one. `diff -r` must print nothing. `forge build` reads OpenZeppelin from the repository-root `node_modules` and fails with `Source ... not found` without it. `--ignore-scripts` stops packages' install scripts, which could read the values this shell loaded from `.env`. `--no-audit` drops npm's advice to run `npm audit fix`, which would rewrite the lockfile:
     ```sh
     (cd .. && npm ci --ignore-scripts --no-audit)
     forge build
     out=$(mktemp -d)
     python3 ../tools/deploy/deploy_tool.py artefacts export --artifact out/TwoFactorToken.sol/TwoFactorToken.json --project . --out "$out"
     diff -r "$out" ../releases/v0.1.0-testnet/artefacts
     ```
5. **Rehearse on a local fork** (optional, recommended).
   - In another terminal: `anvil --fork-url "$SEPOLIA_RPC_URL" --port 8545`. This puts the URL, with any API key in it, on that process's command line.
   - Then run the `forge script` commands of steps 6, 8 and 9 exactly as written, changing only the RPC option to `--rpc-url http://127.0.0.1:8545`.
   - The keystore signs and the derived keys sign locally. There is no impersonation and no unlocked account, and never start anvil with the real mnemonic.
   - For the wait, use `cast rpc evm_increaseTime <seconds> --rpc-url http://127.0.0.1:8545` and `cast rpc evm_mine --rpc-url http://127.0.0.1:8545`.
   - A fork keeps chain id 11155111, so its run files and forge's recovery files go to the same `broadcast/<script>/11155111/` and `cache/<script>/11155111/` folders as the real run. **After the rehearsal and before step 6, move both folders out of the checkout**, together with the rehearsal's `checks-waiting.log` and `checks-waiting-cast.txt`, and never pass a fork run file to `record` or `walkthrough execute-after`.
   - The fork-signed deploy transaction is a valid Sepolia transaction at the same nonce. It is the same transaction step 6 sends, and a fork never forwards it.
6. **Deploy** (public broadcast), with `TOKEN_NAME`, `TOKEN_SYMBOL`, `TOKEN_SUPPLY`, `RECOVERY_DELAY`, `TARGET_CHAIN_ID=11155111`, `DEPLOYER_ACCOUNT` and `HOLDER_ADDRESS` set:
   ```sh
   forge script script/Deploy.s.sol:Deploy --rpc-url "$SEPOLIA_RPC_URL" --non-interactive --broadcast --slow --account "$DEPLOYER_ACCOUNT" --sender "$HOLDER_ADDRESS"
   ```
   Type the keystore password at `Enter keystore password:`. Expect the `TwoFactorToken <address> chain 11155111 ...` line and `ONCHAIN EXECUTION COMPLETE & SUCCESSFUL`. Keep `broadcast/Deploy.s.sol/11155111/run-latest.json`.
7. **Verify on Etherscan** (`ETHERSCAN_API_KEY` comes from the environment, never from a flag):
   ```sh
   forge verify-contract <address> src/TwoFactorToken.sol:TwoFactorToken --chain sepolia --constructor-args "$(cast abi-encode 'constructor(string,string,uint256,uint256)' "$TOKEN_NAME" "$TOKEN_SYMBOL" "$TOKEN_SUPPLY" "$RECOVERY_DELAY")" --watch
   ```
   Expect `Pass - Verified`. The explorer link is `https://sepolia.etherscan.io/address/<address>#code`.
8. **Walkthrough, run 1**, with `TOKEN_ADDRESS=<address>` and `WALKTHROUGH_MNEMONIC` set:
   ```sh
   forge script script/Walkthrough.s.sol:Walkthrough --rpc-url "$SEPOLIA_RPC_URL" --non-interactive --broadcast --slow --account "$DEPLOYER_ACCOUNT" --sender "$HOLDER_ADDRESS"
   ```
   - Expect `status: string "waiting"`. Copy `broadcast/Walkthrough.s.sol/11155111/run-<ms>.json` aside.
   - Then read the end of the wait from the receipts, from the repository root and with no mnemonic. Pass every run file that sent transactions (and, as below, a `--receipt` for each receipt the tool asks for):
     ```sh
     python3 tools/deploy/deploy_tool.py walkthrough execute-after --token "$TOKEN_ADDRESS" --chain-id 11155111 --broadcast <run file> [--broadcast <run file> ...] [--receipt <file> ...]
     ```
     It prints each proposal's `executeAfter` and then `wait until <unix> (<UTC>)`: the `executeAfter` of the pending proposal, from the `RecoveryProposed` event in its receipt. The `resume after` / `resumeAt` in forge's output is the simulation's clock and can be minutes early on Sepolia, so do not use it.
   - If it exits 2 with `error: no recovery is pending: recovery-veto cancelled recovery-propose; the next Walkthrough run proposes again`, the runs stopped between the veto and the new proposal. Run the walkthrough command again (with `--start-fresh` if forge refuses, as below), then run the command above again. It never prints a wrong wait.
   - **If a run stops part-way** (an RPC error, a closed terminal), the same command is refused with "previous broadcast has unfinished operations". Then:
     - Wait until every transaction already sent is mined (look each hash up on Etherscan).
     - Run the same command with `--start-fresh` added. It archives the stopped run as `broadcast/Walkthrough.s.sol/11155111/run-latest.<ms>.json` and carries on from the chain.
     - Keep every run file that sent transactions: the archived `run-latest.<ms>.json` of the stopped run (forge writes no `run-<ms>.json` for a killed run) and each later `run-<ms>.json`. A run that sends nothing writes no run file.
   - **Fetch only the receipts the tool names.** Run `walkthrough execute-after` (above) with every run file. For each transaction it reports as `has no receipt` (it names the `cast receipt` command to fetch it and says to pass the file with `--receipt`), fetch that one receipt from the repository root, then run the command again with `--receipt` for each file:
     ```sh
     cast receipt <hash> --json --rpc-url "$SEPOLIA_RPC_URL" > receipt-<n>.json
     ```
     Do not fetch others: a transaction that was dropped and sent again by a later run is left out (the tool prints `left out: ...`), and a receipt for it is refused ("already has a receipt"), even though `cast receipt` finds one. Keep the receipt files for step 12.
9. **Checks while waiting**, with `TOKEN_ADDRESS`, `TARGET_CHAIN_ID=11155111`, `WALKTHROUGH_MNEMONIC` and `HOLDER_ADDRESS` set, and only after step 2's mnemonic check passed:
   ```sh
   forge script script/Checks.s.sol:Checks --rpc-url "$SEPOLIA_RPC_URL" --non-interactive | tee checks-waiting.log
   ```
   - There is no `--broadcast` and no account. Expect `passed` to be `locked-transfer two-factor-required replay expired collision-enroll collision-recovery early-execute`.
   - **Right away**, repeat each `CHECK` line. Each one must fail with the selector of its `<ErrorName>` (`cast sig "<ErrorName>()"`). Every line carries `block`, `from`, `to` and `data`, so no tool is needed:
     ```sh
     cast call --from <from> <to> <data> --block <block> --rpc-url "$SEPOLIA_RPC_URL"
     ```
   - Your RPC keeps no archive state (your answer to Q7 on #69: no), and the provider prunes a block's state after a short time. So repeat **each** `CHECK` line as soon as this Checks run ends, before anything else, and paste each result into `checks-waiting-cast.txt`. Do not leave it for later.
10. **Wait** until the `wait until` time from step 8 has passed on Sepolia (at least 2 x `RECOVERY_DELAY`: 4 days with the minimum delay). Then run step 8's walkthrough command again as **run 2**. Expect `status: string "complete"`, and copy its run file aside. A run that comes too early only reports `waiting` again and sends nothing.
11. **Checks after completion.** Run the Checks command with its own log, so that step 9's `checks-waiting.log` (the only record of `early-execute`, which cannot be repeated after run 2) is never overwritten. Expect `revoked-device` in place of `early-execute`:
    ```sh
    forge script script/Checks.s.sol:Checks --rpc-url "$SEPOLIA_RPC_URL" --non-interactive | tee checks-complete.log
    ```
    Then repeat each `CHECK` line with `cast call` immediately, as in step 9, and paste each result into `checks-complete-cast.txt`:
    ```sh
    cast call --from <from> <to> <data> --block <block> --rpc-url "$SEPOLIA_RPC_URL"
    ```
    **Then delete forge's cache for this chain.** After this last Sepolia run, and only once no run needs `--resume` or `--start-fresh` again, run from `contracts/`:
    ```sh
    rm -rf cache/Deploy.s.sol/11155111 cache/Walkthrough.s.sol/11155111 cache/Checks.s.sol/11155111
    ```
    Forge's recovery files and the `--start-fresh` archives under `contracts/cache` store the RPC URL, which on Sepolia usually carries the provider's key. Never share, paste or commit anything under `contracts/cache` (it is gitignored). The run files under `contracts/broadcast/` hold no URL and are kept for step 12.
12. **Record and evidence** (no chain access), from the repository root:
    - First switch to `main`. The tag holds an older deploy tool, which can print a mistyped value (#90, #104, #110). This is safe: the run files and `contracts/out` are gitignored and stay, and the commit still comes from the tag:
      ```sh
      git checkout main && git pull --ff-only
      ```
    - Record the build. The commit comes from the tag, not from `HEAD`:
      ```sh
      python3 tools/deploy/deploy_tool.py record build --broadcast contracts/broadcast/Deploy.s.sol/11155111/run-latest.json --artifact contracts/out/TwoFactorToken.sol/TwoFactorToken.json --network sepolia --release v0.1.0-testnet --commit "$(git rev-parse 'v0.1.0-testnet^{commit}')" --out deployments/sepolia/TwoFactorToken.json
      ```
    - Record the walkthrough, with every run file that sent transactions and the receipt files from step 8. This works however the runs were interrupted, including one transaction pending in two stopped runs. It prints both `executeAfter` values and any left-out transaction:
      ```sh
      python3 tools/deploy/deploy_tool.py record walkthrough --record deployments/sepolia/TwoFactorToken.json --broadcast <run file> [--broadcast <run file> ...] [--receipt <file> ...]
      ```
    - Record the checks. It prints the same `cast call` lines for the record:
      ```sh
      python3 tools/deploy/deploy_tool.py record checks --record deployments/sepolia/TwoFactorToken.json --log contracts/checks-waiting.log --log contracts/checks-complete.log
      ```
    - Set `verified` in the record to the explorer link. `python3 tools/deploy/deploy_tool.py check` must pass.
    - The repository is public. Before D1.5's PR commits the evidence, scan the run files, the receipt files and the logs (including the `*-cast.txt` files) for a local path and for the RPC URL or a key, not the record or `RELEASE.md` (their explorer links contain `://`, so they would always match). Run it in the shell where `.env` is loaded: an unset variable gives an empty pattern, and every file then reports `MATCH`. It prints only whether there is a match, and the values reach `grep` through a file descriptor, not its command line. Every line must say `clean`:
      ```sh
      for f in <run files, receipt files and logs>; do if grep -q -i -E '://|/home/|/Users/|/root/|[A-Za-z]:\\' "$f" || grep -q -F -f <(printf '%s\n' "${SEPOLIA_RPC_URL#*://}" "$ETHERSCAN_API_KEY") "$f"; then echo "MATCH $f"; else echo "clean $f"; fi; done
      ```
13. **Hand back.** On #69, post:
    - the address, the record file and the explorer link;
    - the `executeAfter` values `record walkthrough` printed, and any left-out transaction it reported;
    - that each `cast call` reverted as listed in steps 9 and 11 (the two `*-cast.txt` files);
    - that step 11 deleted the cache folders.

    A thread then opens D1.5's PR with the record and the filled `RELEASE.md`, and ticks #61's exit criteria.

## Sepolia: a fast run (#161)

A fast run is the whole walkthrough and every check on Sepolia in under an hour, on the testnet-only fast token. Use it as often as you like. **Every step below is the owner's: a thread never runs one.** `tools/deploy/tests/test_fast_run.py` checks this section.

**Which run to use** ("release step" means a step of "Sepolia: the owner's steps" above):

| Run | When | Token | Record |
|---|---|---|---|
| **Fork rehearsal** | After a change to a script, or before a release run. Nothing is broadcast | The real one, on a local fork (release step 5). Not in the release checkout from its step 6 until its evidence is committed: it would write over that run's files and `checks-waiting.log` | None |
| **Fast run** | Repeated runs on Sepolia: a wait of about 20 minutes | `FastRecoveryToken` | None |
| **Release run** | Once for each change of the contract's bytecode: a wait of at least 4 days | `TwoFactorToken` (the 13 steps above) | `deployments/sepolia/` and `releases/` |

A fast run is never release evidence: do not copy its files or its address to `deployments/`, `releases/` or #69.

**Before the first fast run**

1. **Make a separate checkout**, next to your usual one. Forge keeps its run files and recovery files per script and chain, so a fast run in the release checkout would mix with the release run's files and could block it. In a **new terminal**, so that no release value is loaded:
   ```sh
   git clone https://github.com/alessio/SecureToken.git SecureToken-fast
   cd SecureToken-fast/contracts
   (cd .. && npm ci --ignore-scripts --no-audit)
   forge build
   ```
   The tools and versions are those of release step 1.
2. **Fill in `.env` in this checkout.** Go back to its root (`cd ..`), and follow release step 2 there, including its checks of the phrase and of the forge variables. The deployer's keystore can be the same: do not import it again. `TARGET_CHAIN_ID` is 11155111, as there. These values differ from the release run:
   - `TOKEN_NAME='TEST My Token'`: the name must start with `TEST `.
   - `RECOVERY_DELAY=600`: 10 minutes, so the wait is 20 minutes. The limits are 300 and 3600.
   - `WALKTHROUGH_MNEMONIC`: its own phrase, never the release run's. You can keep it for later fast runs, because each run has a new token. The test accounts then keep their gas money too.

   The first fast run sends 0.03 Sepolia ETH to the three test accounts. Later runs with the same phrase top up only an account that runs low. A whole run uses about 32 million gas, nearly all of it for the deployment.

Release step 3 ("Never do this") applies to every command here.

**Every fast run**

Run these in the terminal where that `.env` is loaded, from `SecureToken-fast/contracts`. Never let a fast command and a release command send at the same time: they share the deployer's nonces, so either one can stop part-way.

1. **Check the deployer's balance, then deploy a new fast token.** `cast balance "$HOLDER_ADDRESS" --ether --rpc-url "$SEPOLIA_RPC_URL"` shows the balance. The deploy command prints `Estimated amount required` before it asks for the keystore password, and sends nothing until you type it. Type it only if the deployer has at least 0.05 ETH more than that amount: the test accounts, and a release run that is still waiting, need the rest. Otherwise press Ctrl-C and fund the deployer first.
   ```sh
   forge script script/DeployFast.s.sol:DeployFast --rpc-url "$SEPOLIA_RPC_URL" --non-interactive --broadcast --slow --account "$DEPLOYER_ACCOUNT" --sender "$HOLDER_ADDRESS"
   ```
   Expect `token: contract FastRecoveryToken <address>` under `== Return ==`, and `ONCHAIN EXECUTION COMPLETE & SUCCESSFUL`. If this step stopped, or the deployer had too little ETH, forge refuses the next try with "previous broadcast has unfinished operations". Then run the same command with `--resume` added: it sends the deployment only if it was not sent yet, and the address is the one that the stopped run printed. If `--resume` fails because the gas price has risen, or still waits after a few minutes, stop it with Ctrl-C and run the command with `--start-fresh` instead, and take the address that it prints. (Not before `--resume`: if the stopped run's deployment was mined after all, you would pay for a second token.) Put the token's address in the shell:
   ```sh
   export TOKEN_ADDRESS=<address>
   ```
2. **Start the walkthrough:**
   ```sh
   forge script script/Walkthrough.s.sol:Walkthrough --rpc-url "$SEPOLIA_RPC_URL" --non-interactive --broadcast --slow --account "$DEPLOYER_ACCOUNT" --sender "$HOLDER_ADDRESS"
   ```
   Expect `status: string "waiting"`. If it stops part-way, do what release step 8 says under "If a run stops part-way". If the error is `Insufficient funds` and the deployer has enough, a test account has too little for the gas price: run `export WALKTHROUGH_GAS_TOPUP=50000000000000000` (0.05 ETH) first.
3. **Run the checks straight away.** They must finish before the wait ends, or `early-execute` is skipped:
   ```sh
   forge script script/Checks.s.sol:Checks --rpc-url "$SEPOLIA_RPC_URL" --non-interactive
   ```
   Expect `passed` to be `locked-transfer two-factor-required replay expired collision-enroll collision-recovery early-execute`.
4. **Read when the wait ends:**
   ```sh
   (cd .. && python3 tools/deploy/deploy_tool.py walkthrough execute-after --token "$TOKEN_ADDRESS" --chain-id 11155111 --broadcast contracts/broadcast/Walkthrough.s.sol/11155111/run-latest.json)
   ```
   It prints `wait until <unix> (<UTC>)`. Do not use forge's `resume after`: it can be minutes early. If the walkthrough stopped part-way, pass every run file of this token, as release step 8 says. The folder also holds the files of your earlier fast runs, and the tool refuses those.
5. **After that time, finish the walkthrough:** run step 2's command again. Expect `status: string "complete"`. Then run step 3's command again. Expect `revoked-device` in place of `early-execute`.
6. **Only for the smoke test in `docs/smoke-testing.md` (4.6): verify the token on Etherscan**, so that the tester can call it there. `ETHERSCAN_API_KEY` comes from the environment, as in release step 7:
   ```sh
   forge verify-contract "$TOKEN_ADDRESS" script/fast/FastRecoveryToken.sol:FastRecoveryToken --chain sepolia --constructor-args "$(cast abi-encode 'constructor(string,string,uint256,uint256)' "$TOKEN_NAME" "$TOKEN_SYMBOL" "$TOKEN_SUPPLY" "$RECOVERY_DELAY")" --watch
   ```
   Expect `Verifying on etherscan...` and then `Pass - Verified`. If it says `Verifying on sourcify...`, `ETHERSCAN_API_KEY` is not set. Steps 2 to 5 are not needed for the smoke test: it uses accounts of its own.
7. **Delete forge's cache for Sepolia**, which holds the RPC URL:
   ```sh
   rm -rf cache/DeployFast.s.sol/11155111 cache/Walkthrough.s.sol/11155111 cache/Checks.s.sol/11155111
   ```

For the next fast run, start at step 1 again: a finished token cannot be used twice. To test newer code, run `git pull --ff-only`, `(cd .. && npm ci --ignore-scripts --no-audit)` and `forge build` first.
