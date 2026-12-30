# tools/test-chain

Starts a local [anvil](https://book.getfoundry.sh/anvil/) chain and returns an EIP-1193-style provider. It replaces ganache in the JS suites (#42, S1.5a #48). It is a CommonJS module with no npm dependencies (Node built-ins and the global `fetch`), no `package.json`, and is not an npm workspace. Callers reach it by a relative path.

```js
const { startAnvil } = require(path.join(__dirname, '..', '..', 'tools', 'test-chain', 'index.cjs'));
const chain = await startAnvil({ chainId: 1337, hardfork: 'shanghai', accounts: 8, balance: 1000 });
await chain.request({ method: 'eth_chainId', params: [] });   // '0x539'
await chain.stop();
```

ESM callers `import` the same file.

## Interface

`startAnvil(options) -> Promise<Chain>`

| Option | Default | Passed as | Valid values |
|---|---|---|---|
| `chainId` | required | `--chain-id` | a positive safe integer |
| `hardfork` | required | `--hardfork` | a non-empty string (no default: every caller states its EVM rules) |
| `accounts` | 10 | `--accounts` | an integer >= 1 |
| `balance` | 1000 | `--balance` | ether per account, an integer >= 0 |
| `mnemonic` | none | `--mnemonic` | a non-empty string; passed only when given. Public test mnemonics only: it appears in the process list and in anvil's banner, and only `0x` plus 64 hex digits is redacted |
| `port` | 0 | `--port` | 0 to 65535; 0 lets anvil pick a free port |
| `bin` | `'anvil'` | the executable | a non-empty string |
| `readyTimeoutMs` | 30000 | none | an integer >= 1 |

It always passes `--host 127.0.0.1`. An unknown option or an invalid value rejects with a `TypeError` (the message names the option) before anything starts.

The chain is ready when anvil has printed `Listening on 127.0.0.1:<port>` and `eth_chainId` returns `chainId`. The `readyTimeoutMs` deadline covers both steps. A failed start rejects and leaves no anvil running.

`Chain`: `rpcUrl`, `port`, `request({ method, params = [] })`, `stop()` and `disconnect()` (the same as `stop()`).

- `request` sends one JSON-RPC 2.0 POST. A JSON-RPC error rejects with an `Error` carrying `code`, `message` and `data` (when present). An HTTP error or a non-JSON-RPC body also rejects.
- `request` answers `eth_sendTransaction` once the transaction is mined, as ganache did, by sending anvil's `eth_sendTransactionSync` and returning the receipt's hash. Plain anvil answers earlier, and ethers' `wait()` can then hang (#167). A transaction that is never mined, such as one with a nonce gap, rejects after 30 seconds. This covers `request` only: a client that connects to `rpcUrl` itself gets anvil's own behaviour.
- `stop()` sends SIGTERM, then SIGKILL after 5 s, and resolves once anvil has exited. Calling it again resolves. After it, `request` rejects.

## Flags it never passes

- `--disable-code-size-limit`: CI relies on EIP-170.
- `--no-mining` and `--block-time`: the chain automines, as ganache does.
- `--fork-url`: the chain is always local.

## Output rule

anvil's banner prints its accounts' private keys. None of anvil's output reaches the parent's stdout or stderr: it is piped, never inherited, so suites that parse their output (for example `fuzz-json`) see only their own. The launcher keeps the last 20 lines for start errors, with every `0x` followed by 64 hex digits replaced by `0x<redacted>`.

## Lifecycle

The child process and its pipes are unref'd once ready, so a caller that forgets `stop()` does not hang Node. On the parent's `exit` event, every anvil still running is killed.

## Install Foundry locally

anvil comes with Foundry. Install the version `.github/workflows/ci.yml` pins (v1.9.0):

```sh
curl -L https://foundry.paradigm.xyz | bash
foundryup --install v1.9.0
anvil --version
```

## Tests

From `tools/test-chain`:

```sh
node --test test/launcher.test.cjs test/anvil.integration.test.cjs # 25 tests, none skipped with anvil on PATH
```

Tests 1 to 10 run against `fixtures/fake-anvil.cjs`. Tests 11 to 15 use the real anvil and are skipped when it is not on `PATH`; CI installs it, and the baseline counts skips, so a missing anvil fails CI.
