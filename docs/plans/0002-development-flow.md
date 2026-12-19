# Plan 0002: TwoFactorToken development flow

**Issue:** #60. **Source:** `docs/guide/twofactortoken-flow.md`. **Approved:** by the owner, 2026-12-15.

Four gated stages take the token from research code to an Ethereum standard. If Stage 3's feedback does not support the design, the flow returns to Stage 1 with a new release.

| Stage | Issue | Skill | Committed outputs | Status |
|---|---|---|---|---|
| 1. Contract on Sepolia | #61 | `testnet-deployment` | `contracts/script/`, `deployments/sepolia/`, `releases/v0.1.0-testnet/` | in progress |
| 2. Mobile authenticator | #62 | `mobile-authenticator` | `apps/mobile/`, `packages/authenticator-core/`, `ports/` | blocked on Stage 1 |
| 3. Community feedback | #63 | `community-feedback` | `docs/feedback/` | blocked on Stage 2 |
| 4. EIP proposal | #64 | `eip-proposal` | `docs/eip/` | blocked on Stage 3 |

## Stage 1 specs

| Spec | Issue | What |
|---|---|---|
| D1.1 | #65 | `Deploy.s.sol`, dry-run on anvil in CI |
| D1.2 | #66 | `tools/deploy`: deployment records, release artefacts, `SHA256SUMS`, CI validation |
| D1.3a | #67 | `Walkthrough.s.sol`: the resumable flow-guide walkthrough and recovery |
| D1.3b | #71 | `Checks.s.sol`: revert cases checked against the live token, with `cast call` lines |
| D1.3c | #72 | `tools/deploy`: walkthrough and revert-check results written into the deployment record |
| D1.3d | #82 | `tools/script-dry-run`: CI rehearsal of the Sepolia keystore signing path |
| D1.3e | #83 | `tools/deploy`: `record walkthrough --receipt` for interrupted runs |
| D1.4a | #84 | Top-level `README.md` with the research-only notice and the standing risks, checked by `check` |
| D1.4b | #87 | Licence the repository CC0-1.0 (LICENSE, SPDX headers, manifest reasons, a check) |
| D1.4 | #68 | Release `v0.1.0-testnet`: research-only notice, release folder, owner runbook |
| D1.5 | #69 | Owner: broadcast on Sepolia, verify, run the walkthrough |

D1.1 and D1.2 can run in parallel. D1.3a follows D1.1, D1.3b follows D1.3a, and D1.3c follows D1.2, D1.3a and D1.3b. D1.3d, D1.3e and D1.4a follow D1.3c and can run in parallel. D1.4b follows D1.4a. D1.4 follows all of them. D1.5 is the owner's.

## Where the guide and the repo differ

| Guide | Repo | Record |
|---|---|---|
| The authenticator must be an ordinary key unless an ERC-1271 path is added | The canonical token already accepts ERC-1271 authenticators (plan #1, decision 2; EIP-7702 fix in #7) | DF-001, for the Adviser |
| Sepolia or Holesky | Holesky is retired; Sepolia is the target | TD-002 |
| PR to ethereum/EIPs | ERCs are submitted to ethereum/ERCs | EP-001 |
| The app lets the device veto a recovery | Only the wallet key or the backup key may cancel (R13); the device can rotate instead (R7) | `mobile-authenticator` skill |
| Recovery executes after a vetoed wait | A veto deletes the pending recovery; the guardian proposes again and waits `2 * recoveryDelay` | `testnet-deployment` skill |
| Stage 3 may follow a demo | Stage 3 starts at Stage 2's gate unless the owner decides otherwise | DF-003 |
| Generate and store the device key on the device | The app design derives it from a BIP-39 seed for backup, which no core implements yet (#11) | MA-002 |

## Owner-only actions

Public broadcasts and explorer verification, funding the deployer, store submissions, forum posts and contacting teams, and the ethereum/ERCs pull request. Threads prepare them and stop (`skills/development-flow`, DF-002).

## Risks carried through every stage

Unaudited code (testnet only until an audit, #15), the enrollment theft window before the owner enrolls (#13), permanent lock for a device lost before enrollment, and contract authenticators with EIP-7702 delegation (#7).
