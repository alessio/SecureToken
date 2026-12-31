# tools/script-dry-run

Runs a Foundry script against a local anvil chain, in a clean environment, and returns the parsed broadcast file (D1.1, #65). It is a CommonJS module with no npm dependencies and no `package.json`, like `tools/test-chain`. It needs `forge` (and, for the tests, `anvil` and `cast`) from Foundry v1.9.0 on `PATH`. With the `signer` option the helper itself also runs `cast` (see "The keystore signing path").

```js
const { runForgeScript } = require(path.join(__dirname, '..', '..', 'tools', 'script-dry-run', 'index.cjs'));
const r = await runForgeScript({ target: 'script/Deploy.s.sol:Deploy', rpcUrl: chain.rpcUrl,
  sender: '0xf39F...2266', broadcast: true, env: { TOKEN_NAME: '...' }, timeoutMs: 300000 });
// r = { code, signal, stdout, stderr, broadcastDir, run }
```

It runs `forge script <target> --rpc-url <rpcUrl> --non-interactive [--broadcast --slow] [--unlocked --sender <sender>] [...extraArgs]` in `contracts/` (with `signer`: `--broadcast --slow --account <keystore> --password-file <passwordFile> --sender <address>` instead of `--unlocked --sender`, see below), without a shell, with stdout and stderr captured.

| Option | Default | Meaning |
|---|---|---|
| `target` | required | `<file>:<Contract>` |
| `rpcUrl` | required | `http://127.0.0.1:<port>` or `http://localhost:<port>` only; anything else throws a `TypeError` before forge starts |
| `sender` | none | passed as `--unlocked --sender`; without it forge uses its default sender |
| `broadcast` | false | adds `--broadcast --slow` |
| `env` | `{}` | variables for the script, **allowlisted** (a `TypeError` for any other name, in any letter case): `TOKEN_NAME`, `TOKEN_SYMBOL`, `TOKEN_SUPPLY`, `RECOVERY_DELAY`, `TARGET_CHAIN_ID`, `TOKEN_ADDRESS`, `WALKTHROUGH_MNEMONIC`, `WALKTHROUGH_GAS_TOPUP`, `WALKTHROUGH_STOP_AFTER`, `HOLDER_ADDRESS`. So no `FOUNDRY_*` or `DAPP_*` (forge reads such a name as config, and `FOUNDRY_ETH_RPC_URL` would override `rpcUrl`), no signer, explorer key or remote service |
| `extraArgs` | `[]` | extra forge arguments, **allowlisted**: `-v` to `-vvvvv`, `--legacy`, `--start-fresh`, and these with a value (`--flag value` or `--flag=value`): `--gas-price`, `--priority-gas-price`, `--gas-limit`, `--gas-estimate-multiplier`, `--timeout`, `--threads`, `-j`. Anything else is a `TypeError` before forge starts, including every flag that carries a key, picks a remote chain, broadcasts or leaks a trace (`--json`, `--format-json`, `--debug`, `--dump`, `--decode-internal`, `--broadcast`, `--rpc-url`, the signer flags, `--session*`, `--verify*`, ...) and any flag forge adds later. A value may not start with `-` |
| `timeoutMs` | 300000 | on expiry the child gets SIGKILL and the promise rejects |
| `bin` | `'forge'` | the executable (tests use a fake) |
| `projectDir` | `contracts/` | the Foundry project; a test can point it elsewhere |
| `signer` | none | `{ keystore, passwordFile }`: absolute paths of a Foundry keystore file and its password file, each a regular file and not a symlink. Requires `broadcast: true`, and cannot be combined with `sender`. Unknown keys are a `TypeError`. See "The keystore signing path" |
| `castBin` | `'cast'` | the `cast` that resolves the signer's address (tests use a fake); a command name or an absolute path, never a relative path |

- **Clean environment.** The child gets only `PATH`, `HOME`, `FOUNDRY_BROADCAST` (a fresh temporary directory per call, returned as `broadcastDir`) and `env`. An owner's `SEPOLIA_RPC_URL`, `ETHERSCAN_API_KEY`, `ETH_RPC_URL`, `WALKTHROUGH_MNEMONIC` or any `FOUNDRY_*` in the parent shell never reaches a dry run.
- **Refuses beside an `.env`.** If `<projectDir>/.env` exists, forge would load it into every run, so the call rejects. Keep `.env` at the repository root.
- **Allowlists, not denylists** (D1.3a, #67). Forge keeps adding flags and config variables that carry a key, redirect the RPC or leak a trace, so a flag or an env name is refused unless it is listed in `index.cjs`. `--json` and `--format-json` are refused because forge 1.9.0 prints the mnemonic and derived private keys in its JSON trace; `--decode-internal` because it prints internal-function arguments, keys included. A spec that needs another flag or variable adds it to the list, with its test, in the same PR.
- `run` is the parsed `<broadcastDir>/<Script>.s.sol/<chainId>/run-latest.json` (`dry-run/run-latest.json` without `broadcast`), or `null`. Receipts are read only from that file, which forge writes after it has polled them.
- `env`, `extraArgs` and `signer` are copied (and frozen) before they are checked, and only the copies are used, so changing the caller's objects after the call cannot reach forge.
- The child is killed when the parent exits. On a timeout the rejected `Error` carries `broadcastDir`, so a caller can read the killed run's `run-latest.json` and remove the folder.
- `DEV_ADDRESSES` (exported) is the frozen list of the ten EIP-55 addresses of `abandon ... about` at `m/44'/60'/0'/0/0..9`.

## The keystore signing path (D1.3d, #82)

On Sepolia the holder signs with forge's keystore signer and the derived actors sign locally in the same run, which is not what `--unlocked --sender` does (there every transaction goes through `eth_sendTransaction`). `signer` rehearses the Sepolia path on a local anvil chain with keys that are public anyway. Before forge starts, in this order, the first failure wins and nothing is spawned after it:

1. option checks (`TypeError`);
2. both files exist, are regular files and are not links (`Error` naming the option, never the file's content);
3. `cast wallet address --account <keystore> --password-file <passwordFile>` in a clean environment (`PATH`, `HOME` only), `cwd` a fresh empty folder of its own under the temporary directory (removed when cast exits, so a relative `PATH` entry cannot find a planted binary and no `.env` in the shared temporary folder is loaded; a `foundry.toml` in an ancestor directory can still make cast load the `.env` beside it, which fails closed), 60 s; `castBin` must be a command name or an absolute path: a non-zero exit is "cannot open the keystore" (cast's output is not echoed);
4. the address is one of `DEV_ADDRESSES`, else "signer <address> is not one of the public dev accounts" (a real key can never go through the helper);
5. `eth_chainId` from `rpcUrl` is `0x7a69` (31337), else an `Error` naming the chain id it got, or that the RPC did not answer (so an anvil forking Sepolia is refused);
6. the `.env` refusal above; then forge.

Forge's arguments, in this order: `script <target> --rpc-url <rpcUrl> --non-interactive --broadcast --slow --account <keystore> --password-file <passwordFile> --sender <resolved address> [...extraArgs]`. `--private-key(s)`, `--mnemonic*`, `--keystore`, `--account`, `--password`, `--password-file`, `--sender`, `--unlocked`, `--sig`, the hardware and cloud signers, `--session-*` and the five secret-leaking flags stay off the `extraArgs` allowlist, and `ETH_KEYSTORE`, `ETH_KEYSTORE_ACCOUNT` and `ETH_PASSWORD` stay off the `env` allowlist.

**The only differences from the runbook's public commands** (D1.4 checks them): `--rpc-url` (local here); the `--account` value (an absolute path here, a keystore name there); `--password-file` (here only: on Sepolia the owner types the password at the prompt); verbosity (`-vvvv` on some runs here).

Findings (forge 1.9.0), each recorded by a test in `signer.dryrun.test.cjs`:
- `--account` takes an absolute path (forge joins the name onto `~/.foundry/keystores`, and an absolute name replaces that folder), so `HOME` is not changed.
- `--non-interactive` does **not** stop the keystore password prompt. Without `--password-file`, in a terminal, forge simulates and then waits at `Enter keystore password:`; without a terminal it fails after the simulation with `No such device or address (os error 6)` and sends nothing, and the next run is not refused. So the runbook keeps `--non-interactive` and the owner types the password; CI adds `--password-file`.
- Interruption: with anvil's automine off, forge sends the first transaction and waits for ever, so a kill is the only way out. After it, a run in any `FOUNDRY_BROADCAST` folder is refused with "unfinished operations" (the state is `contracts/cache/Walkthrough.s.sol/31337/run-latest.json.recovery.json`) until `--start-fresh`, which carries on from the chain. The killed run's `run-latest.json` has all transactions, only the first with a hash, and no receipts.

The tests make the keystore and the password file (a fixed, public test password) in a temporary folder and delete it afterwards: no keystore, password file or key is committed. anvil is started with its default accounts, so it holds none of the walkthrough's keys. The secret scan covers stdout, stderr, the broadcast folders and `contracts/cache/{Deploy,Walkthrough}.s.sol/` for the dev key, the actor keys (hex and decimal), the mnemonic (text and hex) and the password.

## Tests

```sh
node --test --test-concurrency=1 --test-force-exit test/deploy.dryrun.test.cjs test/walkthrough.dryrun.test.cjs test/checks.dryrun.test.cjs test/signer.dryrun.test.cjs # 49 tests, none skipped with Foundry on PATH
```

Run from this directory. `--test-concurrency=1` because the test files share one Foundry project and its `out/` and `cache/`; `--test-force-exit` so that a leaked child cannot hold the job. Concurrent `broadcast: true` runs of the same script in the same `projectDir` are refused immediately via a lock file in `os.tmpdir()` (instead of racing on forge's shared `cache/<Script>.s.sol/<chainId>/run-latest.json.recovery.json`, #97), and stale locks from dead PIDs are reclaimed automatically. The terminal-prompt test (8) needs util-linux `script`, which the Ubuntu runner has. The tests skip when `anvil`, `cast` or `forge` is missing, and the CI baseline counts skips.

The walkthrough tests start anvil with the walkthrough's public test mnemonic and 8 accounts (`--unlocked` sends every transaction through the RPC, so anvil must hold the derived actors' keys; the holder is account 7), and set the actors' ether to 0 so that the top-up steps are needed. After the first run they read the chain's `pendingRecovery(alice).executeAfter` and move anvil's clock to it with `evm_increaseTime` and `evm_mine`. The Checks tests (D1.3b, #71) deploy and walk through the same way, then run `script/Checks.s.sol:Checks` without `broadcast` (it sends nothing, so it has no sender and writes no `run-latest.json`; its result is the `== Return ==` block and the `CHECK` lines in stdout), and repeat every `CHECK` line with `cast call --from ... --block ...`. The secret scan they share with the walkthrough tests is `test/secrets.cjs`. The last two run the same scripts on a fast token (#160). Wall-clock time of the whole job's command: about 20 seconds locally once forge has compiled.

If a walkthrough dry run fails part-way, forge keeps a recovery file under `contracts/cache/Walkthrough.s.sol/31337/`, and every later walkthrough run on chain 31337 is refused until that folder is removed (CI starts clean, so this affects local runs only).
