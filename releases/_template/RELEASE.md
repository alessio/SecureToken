# <version>

> **Research code, not audited, testnet only.** Do not hold real value with this contract.

## Known risks (carried through every stage, `skills/development-flow`)

1. Unaudited code: testnet only until an independent audit (#15).
2. A wallet-key thief acting before the owner enrolls can enroll their own device (#13).
3. A device lost before enrollment leaves the tokens Locked for ever.
4. Contract authenticators (ERC-1271) and EIP-7702 delegation (#7, DF-001).

- Commit: `<full sha>`
- Tag: `<version>`
- Stage: <1 to 4> (see `docs/plans/0002-development-flow.md`)
- Spec issues: #<n>, ...

## Changes

- ...

## Deployments

| Network | Chain ID | Address | Record |
|---|---|---|---|
| sepolia | 11155111 | `0x...` | `deployments/sepolia/TwoFactorToken.json` |

## Release checklist (`skills/best-practice`)

- [ ] 1. Node, Foundry and Echidna suites pass (CI run: ...)
- [ ] 2. Mutants killed or recorded
- [ ] 3. `echidna_reach_*` reviewed
- [ ] 4. Contract copies match, dependencies pinned
- [ ] 5. README rules and limits match the code
- [ ] 6. Audit status stated (research only until an audit is complete)
- [ ] 7. Deployment values chosen on purpose (`recoveryDelay`, supply holder, its enrollment)
- [ ] 8. Source verified on the explorer; address and constructor arguments recorded

## Artefacts

`artefacts/SHA256SUMS` covers every file in `artefacts/`.
