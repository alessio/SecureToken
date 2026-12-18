# Foundry scripts (Stage 1)

Deploy and walkthrough scripts for the testnet stage. See `skills/testnet-deployment`.

- Each script runs against a local anvil chain first (`tools/test-chain`), in CI, before any public broadcast.
- Keys, RPC URLs and explorer keys come from the environment, never from files in the repo.
- Broadcasting to a public network is the owner's action.

Scripts are added by the Stage 1 specs on plan 0002: `Deploy.s.sol` (D1.1), `Walkthrough.s.sol` (D1.3a) and `Checks.s.sol` (D1.3b).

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
FOUNDRY_TEST=script/test forge test # 59 tests
```

Run from `contracts/`. The tests under `script/test/` run only with `FOUNDRY_TEST=script/test`, and plain `forge test` does not run them, so the `contracts` suite stays at 42. They are 13 for Deploy (`DeployScript.t.sol`), 31 for the walkthrough (`WalkthroughScript.t.sol`) and 15 for Checks (`ChecksScript.t.sol`, with the test-only `LenientToken`, `WrongErrorToken`, `PaddedLockedToken` and their `ForwardingToken` base). The dry-run tests (44) are in `tools/script-dry-run`.

## Walkthrough (`Walkthrough.s.sol`, D1.3a)

`script/Walkthrough.s.sol:Walkthrough` plays the flow guide's walkthrough on a deployed token: Locked, Enrolled and Recovering, then a recovery to a new device. On Sepolia the recovery wait is real time (2 x `recoveryDelay` after one veto, at least 4 days), so the script stops at the wait and carries on later.

**The resume rule: run it again; it does what is due.** Each run reads the chain and sends, in order, every step that is due and possible now, one transaction per step. A step already done is skipped, so a run never repeats one, whatever interrupted the last. Logs show `resume after <unix seconds> (<n> s from now)` at the wait. That time is the simulation's: on a live chain the transaction is mined a little later, so it can be early: by about 12 s on anvil, and by up to several minutes on Sepolia, where `recovery-repropose` is the 12th transaction of the first run and `--slow` waits for each one to be mined (about one 12 s slot each). A run that is too early only reports `waiting` again. The authority is the chain: `pendingRecovery(alice).executeAfter`, or the `executeAfter` of the `RecoveryProposed` event in the receipt.

The script prints its result in `== Return ==`: `steps` (the step ids sent in this run, space separated, in broadcast order), `status` (`complete`; `waiting`, stopped at the recovery wait, with `resumeAt` the pending `executeAfter`; `stopped`, which means the run just sent `WALKTHROUGH_STOP_AFTER`) and `resumeAt` (0 unless waiting). A run that sends nothing writes no `run-latest.json`; its result is only in stdout. `WALKTHROUGH_STOP_AFTER` stops a run only after it sends that step (an id that was done earlier is ignored). The ids that can be stopped after are the eleven in the table below, not the `fund-*` ones.

| Variable | Meaning |
|---|---|
| `TOKEN_ADDRESS` | The deployed `TwoFactorToken` (required) |
| `TARGET_CHAIN_ID` | The chain you mean to use, 31337 or 11155111; must equal the connected chain (required) |
| `WALKTHROUGH_MNEMONIC` | A fresh throwaway mnemonic from `cast wallet new-mnemonic`, testnet only, never reused (required). The script never logs, returns or writes it, but forge can: see "An invalid mnemonic is echoed" in the warning under Deploy (an invalid phrase is echoed). |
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
