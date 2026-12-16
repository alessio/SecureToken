# Foundry scripts (Stage 1)

Deploy and walkthrough scripts for the testnet stage. See `skills/testnet-deployment`.

- Each script runs against a local anvil chain first (`tools/test-chain`), in CI, before any public broadcast.
- Keys, RPC URLs and explorer keys come from the environment, never from files in the repo.
- Broadcasting to a public network is the owner's action.

Scripts are added by the Stage 1 specs on plan 0002.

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
FOUNDRY_TEST=script/test forge test # 13 tests
```

Run from `contracts/`. The tests under `script/test/` run only with `FOUNDRY_TEST=script/test`, and plain `forge test` does not run them, so the `contracts` suite stays at 42. The dry-run tests (12) are in `tools/script-dry-run`.
