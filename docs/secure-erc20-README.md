# TwoFactorToken (v5)

An ERC20 token where every account starts **Locked**. A Locked account can receive tokens but cannot spend them. An account activates by **enrolling**: its wallet key submits the transaction, and a new device key signs the roles. Enrolled accounts spend only with a device signature, and a lost device is recovered through a guardian with a delay and a bounded veto.

**Status: research code, not audited, testnet only.** Do not deploy with real value without an independent audit.

## Contents

| Path | What it is |
|---|---|
| `contracts/src/TwoFactorToken.sol` | The contract (v5, Solidity 0.8.24, OpenZeppelin 5.0.2) |
| `contracts/` | Foundry tests: enrollment scenarios, 19 invariants (stateful fuzzing), deterministic checks, the Echidna harness, and a mutation runner |
| `assets/` | Cover photo, with credit in the README |
| `packages/e2e-js/` | Node tests on a local anvil chain (`test_v5.js`), and a model-based fuzzer (`fuzz.js`) |
| `diagrams/` | SVG and PNG diagrams (architecture, lifecycle, recovery, transfer, enrollment, end-to-end) |
| `docs/guide/TwoFactorToken_flow_guide.pdf` | 8-page guide: summary first, then the detailed flows with diagrams |
| `packages/authenticator-core/` | The authenticator signing core (JavaScript reference) and the cross-platform EIP-712 vectors |
| `apps/console/` | The browser app for MetaMask and the phone flow (see below) |
| `apps/mobile/` | Android and iOS `KeyVault` platform files (not compiled) |
| `ports/rust/`, `ports/kotlin/`, `ports/swift/` | Ports of the signing core, checked against the shared vectors |
| `enterprise/`, `migration/` | M-of-N verification policy, and legacy-token migration (see below) |
| `research/pending-enroll/` | Enrollment-race prototype: cancel key and pending enrollment |
| `docs/` | Design notes, security review scope, status |

## Rules

- **Locked by default.** Every account starts Locked. `transfer` and `transferFrom` always revert, for every account.
- **Enrollment.** The account's wallet key submits `enroll(authenticator, guardian, backup, nonce, deadline, deviceSig)`. `deviceSig` is an EIP-712 `Enroll` signature from the new device over the same roles. Both factors approve one message. Anyone else submitting the same signature is rejected.
- **Spending.** `secureTransfer` needs a device signature over `(from, to, amount, nonce, deadline)`. It reverts for a Locked account, an expired deadline, a stale nonce, a tampered field, or a high-s signature.
- **Role changes.** `setAuthenticator`, `setGuardian`, and `setBackup` need the current device's signature. `setAuthenticator(0)` disables 2FA and returns the account to Locked. Roles must be distinct, and no key may hold two roles.
- **Recovery.** The guardian proposes a new device. The wait is `recoveryDelay × 2^vetoCount`, capped at 8×. The owner's wallet key can veto at most 3 times per cycle. The backup key can veto without a limit. Anyone can execute after the wait, and the device is replaced. The veto budget resets on execution, rotation, or enrollment.

## Diagrams

- `diagrams/architecture.svg` — the contract's functions and the actors that call them
- `diagrams/account_lifecycle.svg` — Locked, Enrolled, and Recovering, with transitions
- `diagrams/enrollment_flow.svg` — how a recipient activates the account, what the device signs, and what the design does not block
- `diagrams/transfer_flow.svg` — a signed transfer from a protected account, with the four contract checks
- `diagrams/recovery_state_machine.svg` — recovery states and the veto budget
- `diagrams/end_to_end_flow.svg` — one token moving from Bob to Alice to Clare, with each account's state

Mermaid version of the lifecycle:

```mermaid
stateDiagram-v2
    [*] --> Locked
    Locked --> Enrolled : enroll (wallet key + device signature)
    Enrolled --> Locked : setAuthenticator(0), device-signed
    Enrolled --> Enrolled : rotate device or change roles, device-signed
    Enrolled --> Recovering : proposeRecovery (guardian)
    Recovering --> Enrolled : cancelRecovery (owner, max 3, or backup)
    Recovering --> Enrolled : executeRecovery after the wait (new device)
```

## Running the tests

### Node (`packages/e2e-js/`)

```bash
cd packages/e2e-js
npm install
npm test                 # end-to-end checks on a local anvil chain (33 checks)
node fuzz.js run 1 300   # model-based fuzzer, one seed; `npm run fuzz:long` runs five
```

Requires Node.js 18 or later. The JS suites start a local anvil chain through `tools/test-chain`, so Foundry's `anvil` must be on `PATH`, at the version `.github/workflows/ci.yml` pins (`tools/test-chain/README.md` says how to install it).

### Foundry (`contracts/`)

Run `npm ci` at the repository root first: every Foundry project reads OpenZeppelin 5.0.2 from the root `node_modules` (npm workspaces). Install Foundry. Each `foundry.toml` pins solc 0.8.24, which Foundry downloads.

```bash
cd contracts
forge build
forge test --match-contract EnrollmentTest      # 17 enrollment and lock scenarios
forge test                                      # all 42 tests, about 3 minutes
python3 run_mutants.py E1 E2                    # mutation runner, about a minute per mutant
```

### Echidna (`contracts/`)

Needs `crytic-compile` (`pip install crytic-compile`); Slither is recommended.

```bash
cd contracts
echidna test/echidna/EchidnaTwoFactor.sol --contract EchidnaTwoFactor --config echidna.yaml --test-limit 50000
```

Echidna cannot produce EIP-712 signatures, so `TokenUnderTest.sol` is a test-only subclass that sets enrollment state directly. Production enrollment is covered by Foundry and the Node tests. The three `echidna_reach_*` properties are expected to **fail**: a failure there shows the state was reached.

## Results (at packaging)

| Check | Result |
|---|---|
| Node end-to-end (`test_v5.js`) | 33 of 33 pass |
| Foundry, full suite | 42 of 42 pass (17 enrollment, 19 invariants, 6 deterministic and coverage) |
| Foundry invariants | 256 runs × depth 150 each; no violations |
| Echidna, 50,000 calls | All 9 safety properties pass |
| Model fuzzer (JS) | Seeds 31–33 pass with lifecycle enabled |
| Mutation testing (Foundry) | E1–E5 killed. E6 survives: its check is redundant with the authorization check |

Mutation list: E1 enroll without device signature, E2 guardian equal to account not rejected, E3 enroll nonce not consumed, E4 re-enrollment without the current device, E5 guardian set without device signature, E6 `secureTransfer` lock check removed (survives because `_authorize` still rejects a Locked account).

## Limits

- **Wallet-key thief before enrollment.** A thief who holds the wallet key before the owner enrolls can enroll their own device and guardian. Locking stops spending and planted guardians, not this. Enroll promptly.
- **Lost device before enrollment.** The tokens stay Locked permanently, because recovery needs an enrolled account. An issuer rescue path would need a trusted party and is not included.
- **Plain transfers are disabled entirely.** Enrolled accounts spend only through `secureTransfer`, so every spend needs a device signature.
- **The deployer is the initial holder.** It must enroll before it can distribute the supply through `secureTransfer`.
- **Test strength.** Enrollment tests check that a call reverts, not which error fires. The mutation runs compensate in part.
- The fuzzer's model and the invariants encode the author's reading of the design. A wrong assumption in the spec would not be caught.
- An authenticator may be an externally owned account or a contract that implements ERC-1271 isValidSignature. Contract authenticators and EIP-7702 delegation are open questions (#7, DF-001).

## Image credit

The cover photo (`assets/hacker-workstation.jpg`, also on the first page of the PDF guide) is by [Julio Lopez](https://unsplash.com/@juliolopez?utm_source=unsplash&utm_medium=referral&utm_content=creditCopyText) on [Unsplash](https://unsplash.com/photos/hacker-in-hoodie-working-on-multiple-computer-screens-hLAmfdxGlls?utm_source=unsplash&utm_medium=referral&utm_content=creditCopyText).

## Working browser app (apps/console/)

A runnable web app for MetaMask and the phone flow, with a local test chain:

```bash
cd apps/console && npm install && npm run web:build && npm run dev   # then open http://localhost:8080/?testwallet=1
cd apps/console && npm test && npm run e2e                           # 43 unit and integration checks; browser end-to-end in headless Chromium
```

Both lines start a local anvil chain, so Foundry's `anvil` must be on `PATH` (see "Running the tests"). See `apps/console/README.md` for the walkthrough, the MetaMask steps on the local chain, and the limits.

## Enterprise verification (enterprise/) and migration (migration/)

- `enterprise/`: an M-of-N verification policy (`MultiVerifier.sol`) that an enterprise account can use as its authenticator. Thresholds depend on the amount, large transfers and account-control changes carry a cooling-off delay, and the verifier set changes only with the current verifiers' approvals. The token accepts a contract authenticator through ERC-1271; single-device accounts are unchanged. `forge test` (12 tests).
- `migration/`: a contract that burns a legacy ERC20 and issues the 2FA token 1 for 1 (see its README).
- `docs/enterprise_mpc_design.md`: the MPC option and what it needs. Threshold MPC is not built here.

The main Foundry suite (42 tests) passes on the ERC-1271-capable token.

