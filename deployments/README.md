# Deployments

One folder per network, one JSON record per deployed contract: `deployments/<network>/<Contract>.json`. Records are public data and are committed. They never contain keys, RPC URLs with credentials, or API keys.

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
| `walkthrough` | `[{"step": "enroll Alice", "txHash": "0x..."}]` | Stage 1 evidence |

Local anvil runs (chain 31337) are never recorded here.

Broadcasting to a public network is the owner's action (`skills/development-flow`).
