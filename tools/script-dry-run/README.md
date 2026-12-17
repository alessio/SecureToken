# tools/script-dry-run

Runs a Foundry script against a local anvil chain, in a clean environment, and returns the parsed broadcast file (D1.1, #65). It is a CommonJS module with no npm dependencies and no `package.json`, like `tools/test-chain`. It needs `forge` (and, for the tests, `anvil` and `cast`) from Foundry v1.9.0 on `PATH`.

```js
const { runForgeScript } = require(path.join(__dirname, '..', '..', 'tools', 'script-dry-run', 'index.cjs'));
const r = await runForgeScript({ target: 'script/Deploy.s.sol:Deploy', rpcUrl: chain.rpcUrl,
  sender: '0xf39F...2266', broadcast: true, env: { TOKEN_NAME: '...' }, timeoutMs: 300000 });
// r = { code, signal, stdout, stderr, broadcastDir, run }
```

It runs `forge script <target> --rpc-url <rpcUrl> --non-interactive [--broadcast --slow] [--unlocked --sender <sender>] [...extraArgs]` in `contracts/`, without a shell, with stdout and stderr captured.

| Option | Default | Meaning |
|---|---|---|
| `target` | required | `<file>:<Contract>` |
| `rpcUrl` | required | `http://127.0.0.1:<port>` or `http://localhost:<port>` only; anything else throws a `TypeError` before forge starts |
| `sender` | none | passed as `--unlocked --sender`; without it forge uses its default sender |
| `broadcast` | false | adds `--broadcast --slow` |
| `env` | `{}` | variables for the script, **allowlisted** (a `TypeError` for any other name, in any letter case): `TOKEN_NAME`, `TOKEN_SYMBOL`, `TOKEN_SUPPLY`, `RECOVERY_DELAY`, `TARGET_CHAIN_ID`, `TOKEN_ADDRESS`, `WALKTHROUGH_MNEMONIC`, `WALKTHROUGH_GAS_TOPUP`, `WALKTHROUGH_STOP_AFTER`, `HOLDER_ADDRESS`. So no `FOUNDRY_*` or `DAPP_*` (forge reads such a name as config, and `FOUNDRY_ETH_RPC_URL` would override `rpcUrl`), no signer, explorer key or remote service |
| `extraArgs` | `[]` | extra forge arguments, **allowlisted**: `-v` to `-vvvvv`, `--legacy`, and these with a value (`--flag value` or `--flag=value`): `--gas-price`, `--priority-gas-price`, `--gas-limit`, `--gas-estimate-multiplier`, `--timeout`, `--threads`, `-j`. Anything else is a `TypeError` before forge starts, including every flag that carries a key, picks a remote chain, broadcasts or leaks a trace (`--json`, `--format-json`, `--debug`, `--dump`, `--decode-internal`, `--broadcast`, `--rpc-url`, the signer flags, `--session*`, `--verify*`, ...) and any flag forge adds later. A value may not start with `-` |
| `timeoutMs` | 300000 | on expiry the child gets SIGKILL and the promise rejects |
| `bin` | `'forge'` | the executable (tests use a fake) |
| `projectDir` | `contracts/` | the Foundry project; a test can point it elsewhere |

- **Clean environment.** The child gets only `PATH`, `HOME`, `FOUNDRY_BROADCAST` (a fresh temporary directory per call, returned as `broadcastDir`) and `env`. An owner's `SEPOLIA_RPC_URL`, `ETHERSCAN_API_KEY`, `ETH_RPC_URL`, `WALKTHROUGH_MNEMONIC` or any `FOUNDRY_*` in the parent shell never reaches a dry run.
- **Refuses beside an `.env`.** If `<projectDir>/.env` exists, forge would load it into every run, so the call rejects. Keep `.env` at the repository root.
- **Allowlists, not denylists** (D1.3a, #67). Forge keeps adding flags and config variables that carry a key, redirect the RPC or leak a trace, so a flag or an env name is refused unless it is listed in `index.cjs`. `--json` and `--format-json` are refused because forge 1.9.0 prints the mnemonic and derived private keys in its JSON trace; `--decode-internal` because it prints internal-function arguments, keys included. A spec that needs another flag or variable adds it to the list, with its test, in the same PR.
- `run` is the parsed `<broadcastDir>/<Script>.s.sol/<chainId>/run-latest.json` (`dry-run/run-latest.json` without `broadcast`), or `null`. Receipts are read only from that file, which forge writes after it has polled them.
- The child is killed when the parent exits.

## Tests

```sh
node --test --test-concurrency=1 --test-force-exit test/deploy.dryrun.test.cjs test/walkthrough.dryrun.test.cjs test/checks.dryrun.test.cjs # 30 tests, none skipped with Foundry on PATH
```

Run from this directory. `--test-concurrency=1` because the test files share one Foundry project and its `out/` and `cache/`; `--test-force-exit` so that a leaked child cannot hold the job. The tests skip when `anvil`, `cast` or `forge` is missing, and the CI baseline counts skips.

The walkthrough tests start anvil with the walkthrough's public test mnemonic and 8 accounts (`--unlocked` sends every transaction through the RPC, so anvil must hold the derived actors' keys; the holder is account 7), and set the actors' ether to 0 so that the top-up steps are needed. After the first run they read the chain's `pendingRecovery(alice).executeAfter` and move anvil's clock to it with `evm_increaseTime` and `evm_mine`. The Checks tests (D1.3b, #71) deploy and walk through the same way, then run `script/Checks.s.sol:Checks` without `broadcast` (it sends nothing, so it has no sender and writes no `run-latest.json`; its result is the `== Return ==` block and the `CHECK` lines in stdout), and repeat every `CHECK` line with `cast call --from ... --block ...`. The secret scan they share with the walkthrough tests is `test/secrets.cjs`. Wall-clock time of the whole job's command: about 20 seconds locally once forge has compiled.

If a walkthrough dry run fails part-way, forge keeps a recovery file under `contracts/cache/Walkthrough.s.sol/31337/`, and every later walkthrough run on chain 31337 is refused until that folder is removed (CI starts clean, so this affects local runs only).
