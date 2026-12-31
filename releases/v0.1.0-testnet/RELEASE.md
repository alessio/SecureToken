# v0.1.0-testnet

> **Research code, not audited, testnet only.** Do not hold real value with this contract.

## Known risks (carried through every stage, `skills/development-flow`)

1. Unaudited code: testnet only until an independent audit (#15).
2. A wallet-key thief acting before the owner enrolls can enroll their own device (#13).
3. A device lost before enrollment leaves the tokens Locked for ever.
4. Contract authenticators (ERC-1271) and EIP-7702 delegation (#7, DF-001).
5. After enrollment the device key alone can spend and change roles, so the account is not two-factor after enrollment (P-008).

- Commit: `66913276a4681b6a71a84d47a71a29783a1bcd79`
- Tag: `v0.1.0-testnet`, an annotated tag made by the owner
- Stage: 1 (see `docs/plans/0002-development-flow.md`)
- Spec issues: #65, #66, #67, #71, #72, #82, #83, #84, #87, #68

## Changes

- First release: the Stage 1 scripts (`contracts/script/`: Deploy, Walkthrough, Checks), the deployment tools (`tools/deploy`, `tools/script-dry-run`, `tools/test-chain`) and the owner's Sepolia runbook (`contracts/script/README.md`).
- The contract is `contracts/src/TwoFactorToken.sol` as imported, with only its licence line changed by D1.4b (#87). Its SHA-256 is `d136e621a15211cc174ab5bc606fcad23ef43c4ce86e01148cd74d568c30eb53`, the value of the CI log line `sha256sum contracts/src/TwoFactorToken.sol` in the `deps` job.
- The project is CC0-1.0 (`LICENSE`). The OpenZeppelin 5.0.2 sources embedded in `TwoFactorToken.standard-input.json` keep their MIT licence.

## Deployments

| Network | Chain ID | Address | Record |
|---|---|---|---|
| sepolia | 11155111 | `0x2D348C6b6Fbf4c98e18229595761d6c97B97A856` | `deployments/sepolia/TwoFactorToken.json` |

## Release checklist (`skills/best-practice`)

- [x] 1. Node, Foundry and Echidna suites pass (CI run: the checks of the release PR, https://github.com/alessio/SecureToken/pull/93/checks; Echidna in the nightly run https://github.com/alessio/SecureToken/actions/runs/50262300119)
- [x] 2. Mutants killed or recorded (the `mutants` job of the nightly run https://github.com/alessio/SecureToken/actions/runs/50262300119, on the token with the CC0 line)
- [x] 3. `echidna_reach_*` reviewed (the `echidna` job of the same nightly run)
- [x] 4. Contract copies match, dependencies pinned (`python3 tools/deps/check_pins.py` passes, and the `deps` job of the release PR's checks)
- [x] 5. README rules and limits match the code (D1.4 corrected the imported README's authenticator limit to ERC-1271; `python3 tools/deploy/deploy_tool.py check`)
- [x] 6. Audit status stated: research only, no audit (#15)
- [x] 7. Deployment values chosen on purpose by the owner (#69): `E202FA Token`, `E202FA`, 1,000,000,000 tokens, a `RECOVERY_DELAY` of 2 days. The deployer holds the supply, and its enrollment is the record's `holder-enroll` step
- [x] 8. Source verified on the explorer (https://sepolia.etherscan.io/address/0x2D348C6b6Fbf4c98e18229595761d6c97B97A856#code); address and constructor arguments recorded in `deployments/sepolia/TwoFactorToken.json`

## Artefacts

`artefacts/` holds `TwoFactorToken.abi.json`, `TwoFactorToken.standard-input.json`, `TwoFactorToken.bytecode.hex`, `TwoFactorToken.deployed-bytecode.hex` and `SHA256SUMS` over the other four. Check them with:

```sh
(cd releases/v0.1.0-testnet/artefacts && sha256sum --check --strict SHA256SUMS)
python3 tools/deploy/deploy_tool.py artefacts verify --dir releases/v0.1.0-testnet/artefacts --solc <solc 0.8.24>
```
