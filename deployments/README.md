# Deployments

One folder per network, one JSON record per deployed contract: `deployments/<network>/<Contract>.json`. The testnet-only fast token (#160) never gets one. Records are public data and are committed. They never contain keys, RPC URLs with credentials, or API keys.

Fields of a record:

| Field | Example | Notes |
|---|---|---|
| `contract` | `"TwoFactorToken"` | |
| `network` | `"sepolia"` | Folder name |
| `chainId` | `11155111` | |
| `address` | `"0x..."` | Checksummed |
| `txHash` | `"0x..."` | Deployment transaction |
| `blockNumber` | `0` | Block that included it |
| `deployer` | `"0x..."` | Address only |
| `constructorArgs` | `{"name": "...", "symbol": "...", "supply": "...", "recoveryDelay": 172800}` | Integers above 2^53 as decimal strings |
| `compiler` | `{"solc": "0.8.24", "optimizer": false, "runs": 200, "evmVersion": "..."}` | The effective settings from the build's metadata (`forge inspect TwoFactorToken metadata`); `contracts/foundry.toml` pins only the solc version |
| `commit` | `"<full sha>"` | Source commit |
| `release` | `"v0.1.0-testnet"` | Folder in `releases/` |
| `verified` | `"https://sepolia.etherscan.io/address/0x...#code"` | Empty until verified |
| `walkthrough` | `[{"step": "alice-enroll", "txHash": "0x...", "blockNumber": 0}]` | Stage 1 evidence. `step` is lower-case words joined by `-`; no `txHash` repeats; `blockNumber` is at least the deployment's |
| `revertChecks` | `[{"check": "replay", "error": "BadNonce", "block": 0}]` | Reverts confirmed with `eth_call`. `check` is written like `step`, `error` is a custom-error name (`^[A-Z][A-Za-z0-9]*$`), `block` is at least the deployment's |

Bounds the check enforces: `recoveryDelay` from 172800 (2 days) to 2592000 (30 days), the Deploy script's guards; `supply` a positive decimal string without a sign or a leading zero; `commit` the full 40-digit lower-case SHA; `address` and `deployer` EIP-55 and not the zero address; `txHash` 0x plus 64 lower-case hex digits; `verified` empty or exactly `<explorer>/address/<address>#code`; `release` names a folder whose `RELEASE.md` exists. Only `deployments/<network>/<Contract>.json`, `.gitkeep` in a network folder and this README may exist here.

`walkthrough` and `revertChecks` are filled from the D1.3a and D1.3b outputs, not by hand (`tools/deploy/README.md`, section Evidence). Each `walkthrough` entry is one of the eleven walkthrough steps (the top-up sends are left out), and the state each step shows is:

| Step | State shown |
|---|---|
| `holder-enroll` | the holder is Enrolled |
| `holder-to-alice` | Alice is **Locked** and receives 100 |
| `alice-enroll` | Alice is **Enrolled** |
| `alice-to-clare` | Clare is Locked and receives 40 |
| `clare-enroll` | Clare is Enrolled |
| `clare-spends-all` | Clare's whole balance is spendable |
| `recovery-propose` | Alice is **Recovering** |
| `recovery-veto` | the pending recovery is deleted (`vetoCount` 1) |
| `recovery-repropose` | Alice is Recovering again, the wait is twice the delay |
| `recovery-execute` | Alice is on the new device |
| `alice-spends-new-device` | the new device signs and the old one is revoked |

The eight `revertChecks` are `replay` (`BadNonce`), `expired` (`Expired`), `collision-enroll` and `collision-recovery` (`InvalidAuthenticator`), `locked-transfer` (`Locked`), `two-factor-required` (`TwoFactorRequired`), `early-execute` (`RecoveryNotReady`) and `revoked-device` (`BadSignature`). On Sepolia the walkthrough takes two runs days apart, so the transactions sit in two broadcast files and the checks in two logs:

```sh
python3 tools/deploy/deploy_tool.py record walkthrough --record deployments/sepolia/TwoFactorToken.json \
  --broadcast <run 1 file> --broadcast <run 2 file>
python3 tools/deploy/deploy_tool.py record checks --record deployments/sepolia/TwoFactorToken.json \
  --log <log while waiting> --log <log after completion>
```

Both commands refuse a record whose list is not empty unless `--replace` is given, refuse any input that does not match the record's token and chain, and write nothing when the result fails `check`. `record checks` prints the `cast call` for each check; the owner repeats them and ticks them on #61.

Build a record from forge's output, and check every record and release (`tools/deploy/README.md`):

```sh
python3 tools/deploy/deploy_tool.py record build --broadcast contracts/broadcast/Deploy.s.sol/11155111/run-latest.json \
  --artifact contracts/out/TwoFactorToken.sol/TwoFactorToken.json --network sepolia --release v0.1.0-testnet \
  --commit <40-digit sha> --out deployments/sepolia/TwoFactorToken.json
python3 tools/deploy/deploy_tool.py check
```

CI runs `check` on every pull request. Local anvil runs (chain 31337) are never recorded here, and a folder for them is a problem.

Broadcasting to a public network is the owner's action (`skills/development-flow`).
