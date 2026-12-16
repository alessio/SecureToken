# Foundry scripts (Stage 1)

Deploy and walkthrough scripts for the testnet stage. See `skills/testnet-deployment`.

- Each script runs against a local anvil chain first (`tools/test-chain`), in CI, before any public broadcast.
- Keys, RPC URLs and explorer keys come from the environment, never from files in the repo.
- Broadcasting to a public network is the owner's action.

Scripts are added by the Stage 1 specs on plan 0002: `Deploy.s.sol` (D1.1) and `Walkthrough.s.sol` (D1.3a).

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

Never run these scripts with `--json` (or its alias `--format-json`), `--debug`, `--dump` or `--decode-internal`: `--json` prints the mnemonic and derived private keys in forge's trace, and `--decode-internal` prints internal-function arguments, keys included, in text traces. Keep `.env` at the repository root (forge loads `contracts/.env` into every run; the dry-run helper refuses to run beside one). The template is `deploy.env.example`.

### Local dry run

Start `anvil` in one terminal, set the five variables (`TARGET_CHAIN_ID=31337`), then from `contracts/`:

```sh
forge script script/Deploy.s.sol:Deploy --rpc-url http://127.0.0.1:8545 --broadcast --slow --non-interactive --unlocked --sender <anvil account 0>
```

The public command is the runbook's (D1.4), not this README's. CI runs the same script against a real anvil chain through `tools/script-dry-run`.

### Tests

```sh
FOUNDRY_TEST=script/test forge test # 44 tests
```

Run from `contracts/`. The tests under `script/test/` run only with `FOUNDRY_TEST=script/test`, and plain `forge test` does not run them, so the `contracts` suite stays at 42. They are 13 for Deploy (`DeployScript.t.sol`) and 31 for the walkthrough (`WalkthroughScript.t.sol`). The dry-run tests (23) are in `tools/script-dry-run`.

## Walkthrough (`Walkthrough.s.sol`, D1.3a)

`script/Walkthrough.s.sol:Walkthrough` plays the flow guide's walkthrough on a deployed token: Locked, Enrolled and Recovering, then a recovery to a new device. On Sepolia the recovery wait is real time (2 x `recoveryDelay` after one veto, at least 4 days), so the script stops at the wait and carries on later.

**The resume rule: run it again; it does what is due.** Each run reads the chain and sends, in order, every step that is due and possible now, one transaction per step. A step already done is skipped, so a run never repeats one, whatever interrupted the last. Logs show `resume after <unix seconds> (<n> s from now)` at the wait. That time is the simulation's: on a live chain the transaction is mined a little later, so it can be early: by about 12 s on anvil, and by up to several minutes on Sepolia, where `recovery-repropose` is the 12th transaction of the first run and `--slow` waits for each one to be mined (about one 12 s slot each). A run that is too early only reports `waiting` again. The authority is the chain: `pendingRecovery(alice).executeAfter`, or the `executeAfter` of the `RecoveryProposed` event in the receipt.

The script prints its result in `== Return ==`: `steps` (the step ids sent in this run, space separated, in broadcast order), `status` (`complete`; `waiting`, stopped at the recovery wait, with `resumeAt` the pending `executeAfter`; `stopped`, which means the run just sent `WALKTHROUGH_STOP_AFTER`) and `resumeAt` (0 unless waiting). A run that sends nothing writes no `run-latest.json`; its result is only in stdout. `WALKTHROUGH_STOP_AFTER` stops a run only after it sends that step (an id that was done earlier is ignored). The ids that can be stopped after are the eleven in the table below, not the `fund-*` ones.

| Variable | Meaning |
|---|---|
| `TOKEN_ADDRESS` | The deployed `TwoFactorToken` (required) |
| `TARGET_CHAIN_ID` | The chain you mean to use, 31337 or 11155111; must equal the connected chain (required) |
| `WALKTHROUGH_MNEMONIC` | A fresh throwaway mnemonic from `cast wallet new-mnemonic`, testnet only, never reused (required). Never logged, returned or written. |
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

**Never run these scripts with `--json`, `--debug` or `--dump`** (or `--format-json`, `--decode-internal`): with `--json`, forge's trace holds the mnemonic (hex-encoded) and the derived private keys. At default verbosity and with `-vvvv`, neither the mnemonic nor a key appears in stdout, stderr, the broadcast files or forge's `cache/` (test 18 in `tools/script-dry-run`). The throwaway keys are testnet keys held in the environment only.

Use `--broadcast --slow` (each step's sender depends on the one before). If a broadcast stops part-way, whether forge is killed or an RPC call fails (for example `No Signer available`), forge keeps a recovery file, `contracts/cache/Walkthrough.s.sol/<chain id>/run-latest.json.recovery.json`, and refuses the next run with "previous broadcast has unfinished operations". The file is per script and chain id, not per node, so a fresh anvil with the same chain id is refused too (delete the file, or use `--start-fresh`). Before `--start-fresh`, wait until every transaction already sent is mined: the new run re-simulates from the chain, and a step whose transaction is still pending would be sent again. Then run it again with `--start-fresh`, and the script carries on from the chain. On anvil, `--unlocked` makes forge send every transaction through the RPC, so anvil must hold the derived keys: start it with `--mnemonic` and the public test mnemonic (`abandon abandon ... about`), never the real `WALKTHROUGH_MNEMONIC` (anvil prints every account's private key at startup, and `--mnemonic` puts the phrase on the process's command line), and run from one of its later accounts (index 7 or more). On Sepolia the holder signs with `--account` and the derived keys sign locally.

### Local dry run (anvil, with `evm_increaseTime`)

Start `anvil --mnemonic "<the public test mnemonic>" --accounts 8` (never the real `WALKTHROUGH_MNEMONIC`), deploy with `Deploy.s.sol` from account 7, then from `contracts/`:

```sh
forge script script/Walkthrough.s.sol:Walkthrough --rpc-url http://127.0.0.1:8545 --broadcast --slow --non-interactive --unlocked --sender <anvil account 7>
# the script stops at "waiting"; move the chain past the wait, then run the same command again
cast rpc evm_increaseTime <resumeAt minus the latest block time> --rpc-url http://127.0.0.1:8545
cast rpc evm_mine --rpc-url http://127.0.0.1:8545
```

CI runs the same flow through `tools/script-dry-run` (`walkthrough.dryrun.test.cjs`). The public command is the runbook's (D1.4), not this README's.
