# tools/script-dry-run

Runs a Foundry script against a local anvil chain, in a clean environment, and returns the parsed broadcast file (D1.1, #65). It is a CommonJS module with no npm dependencies and no `package.json`, like `tools/test-chain`. It needs `forge` (and, for the tests, `anvil` and `cast`) from Foundry v1.9.0 on `PATH`.

```js
const { runForgeScript } = require(path.join(__dirname, '..', '..', 'tools', 'script-dry-run', 'index.cjs'));
const r = await runForgeScript({ target: 'script/Deploy.s.sol:Deploy', rpcUrl: chain.rpcUrl,
  sender: '0xf39F...2266', broadcast: true, env: { TOKEN_NAME: '...' }, timeoutMs: 300000 });
// r = { code, signal, stdout, stderr, broadcastDir, run }
```

It runs `forge script <target> --rpc-url <rpcUrl> --non-interactive --offline [--broadcast --slow] [--unlocked --sender <sender>] [...extraArgs]` in `contracts/`, without a shell, with stdout and stderr captured.

| Option | Default | Meaning |
|---|---|---|
| `target` | required | `<file>:<Contract>` |
| `rpcUrl` | required | `http://127.0.0.1:<port>` or `http://localhost:<port>` only; anything else throws a `TypeError` before forge starts |
| `sender` | none | passed as `--unlocked --sender`; without it forge uses its default sender |
| `broadcast` | false | adds `--broadcast --slow` |
| `env` | `{}` | variables for the script. Refused: any name starting with `FOUNDRY_` or `DAPP_` in any letter case (forge reads such a name as config, and `FOUNDRY_ETH_RPC_URL` or `DAPP_ETH_RPC_URL` would override `rpcUrl`, so `env` cannot override `rpcUrl`), and `ETH_KEYSTORE`, `ETH_KEYSTORE_ACCOUNT`, `ETH_PASSWORD`, `ETHERSCAN_API_KEY`, `VERIFIER_API_KEY` and `TEMPO_SPONSOR_URL` (a signer, an explorer key or a remote service) |
| `extraArgs` | `[]` | extra forge arguments. Refused with a `TypeError`: `--broadcast`, `--rpc-url`/`--fork-url` (short `-r`), `--private-key(s)`, `--mnemonic*`, `--keystore*`, `--account`/`--accounts`, `--password`, `--password-file`, `--interactive`/`-i`, `--interactives`, the whole `--session*` family, `--ledger`/`-l`, `--trezor`/`-t`, `--aws`, `--gcp`, `--turnkey`, `--browser*`, the `--tempo*` family, `--hd-paths`, `--sponsor-url`, `--etherscan-api-key`, `--verify*`, `--json`, `--format-json`, `--debug`, `--dump`, `--decode-internal`; each also with `=value`. A single-dash argument may not contain `r`, `l`, `t` or `i` |
| `timeoutMs` | 300000 | on expiry the child gets SIGKILL and the promise rejects |
| `bin` | `'forge'` | the executable (tests use a fake) |
| `projectDir` | `contracts/` | the Foundry project; a test can point it elsewhere |

- **Clean environment.** The child gets only `PATH`, `HOME`, `FOUNDRY_BROADCAST` (a fresh temporary directory per call, returned as `broadcastDir`) and `env`. An owner's `SEPOLIA_RPC_URL`, `ETHERSCAN_API_KEY`, `ETH_RPC_URL`, `WALKTHROUGH_MNEMONIC` or any `FOUNDRY_*` in the parent shell never reaches a dry run.
- **Refuses beside an `.env`.** If `<projectDir>/.env` exists, forge would load it into every run, so the call rejects. Keep `.env` at the repository root.
- **`--json` and `--format-json` are refused** because forge 1.9.0 prints the mnemonic and derived private keys in its JSON trace. **`--decode-internal` is refused** because it prints internal-function arguments, keys included, in text traces. The list was read from `forge script --help` for 1.9.0; a denylist goes stale, so a later spec should consider an allowlist.
- `run` is the parsed `<broadcastDir>/<Script>.s.sol/<chainId>/run-latest.json` (`dry-run/run-latest.json` without `broadcast`), or `null`. Receipts are read only from that file, which forge writes after it has polled them.
- The child is killed when the parent exits.

## Tests

```sh
node --test --test-concurrency=1 --test-force-exit test/deploy.dryrun.test.cjs # 12 tests, none skipped with Foundry on PATH
```

Run from this directory. `--test-concurrency=1` because the test files share one Foundry project and its `out/` and `cache/`; `--test-force-exit` so that a leaked child cannot hold the job. The tests skip when `anvil`, `cast` or `forge` is missing, and the CI baseline counts skips.
