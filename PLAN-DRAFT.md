# Plan (draft for review): import and harden "Secure ERC20" (TwoFactorToken)

Status: **awaiting your approval.** Once approved, this becomes a `type:plan` issue, and each item below becomes a `type:spec` sub-issue, run through the Adviser → Researcher → Implementer → Reviewer flow in `CLAUDE.md`.

## 1. What the ZIP contains (findings)

**Product.** TwoFactorToken is an ERC20 where every account starts Locked. An account enrolls with a wallet-key transaction plus an EIP-712 device signature. After that it spends only through device-signed `secureTransfer`, and a lost device is recovered by a guardian, subject to a delay and a veto budget. Solidity 0.8.24 with OpenZeppelin 5.0.2. Status: research code, not audited.

| Area | Contents | Stated results |
|---|---|---|
| `contracts/` | v5 token, ECDSA-only | — |
| Foundry suite | 17 enrollment tests, 19 invariants, Echidna harness, mutation runner | 42/42 pass, mutants E1–E5 killed, E6 survives |
| `js/` | ganache end-to-end tests, model-based fuzzer | 33/33 pass |
| `authenticator/` | JS signing core and cross-platform EIP-712 vectors | 35 checks |
| `rust/`, `kotlin/`, `swift/` | Ports of the signing core, checked against the vectors | Not verified here |
| `console/` | MetaMask (EIP-6963) web app, QR transport, phone handler | 16 checks, plus headless end-to-end |
| `enterprise/` | `MultiVerifier` M-of-N policy, and the token with ERC-1271 authenticators | 12 tests |
| `migration/` | Burns a legacy ERC20 and mints the new token 1:1 | 14 tests, 4 invariant campaigns |
| `Experimental code/` | `PendingEnrollToken`: cancel key, delayed enrollment, EIP-7702 guard | 13 scenarios, 9 invariants |
| `apps/` | Android and iOS `KeyVault`, uncompiled | — |
| `docs/`, `diagrams/`, PDF | Designs, security-review scope, flow guide | — |

**Problems found while studying it:**

1. **Three copies of the tree, with two different token sources.**
   - The root, `foundry/` and `foundry/foundry/` overlap.
   - `contracts/`, `foundry/contracts`, `foundry/foundry/src` and `migration/src` hold the v5 ECDSA-only token.
   - `foundry/src` and `enterprise/src` hold the v5 + ERC-1271 token. The README says the 42-test suite runs against this one.
   - `docs/next_steps_status.md` exists in two different versions.
   - There are also `__MACOSX` and `.DS_Store` junk files.
2. **Security issue in the ERC-1271 token (`enterprise/src`, `foundry/src`).**
   - `_checkAuthenticatorSignature` decides between ECDSA and ERC-1271 using `authenticator.code.length` at the time of the check.
   - With EIP-7702, an EOA device key can gain code. Its signatures would then be judged by the delegate contract's `isValidSignature`, not by the key, which can let a delegate approve transfers the device never signed.
   - `Experimental code/` already fixes this: it records the authenticator kind at set-time and refuses EIP-7702-delegated EOAs. That fix has no test for the case of activating a device that gains a delegation later.
3. **Missing material.**
   - `docs/enrollment_race_research.md` is referenced but not in the ZIP.
   - The experimental README talks about "v6 enrollment checks", but there is no standalone v6 token.
4. **Test strength (the authors list this themselves).** Enrollment tests assert that a call reverts, not which error fires. Mutant E6 survives.
5. **Duplicated code.** `authenticator/src/core.mjs` and `console/src/core.mjs` are byte-identical copies, which conflicts with the modularity rule.
6. **Design gap.** The mobile design calls for a BIP-39/BIP-32 seed backup. None of the cores implement it.
7. **Smaller contract observations, to research rather than change blindly:**
   - `approve` still works, so allowances exist even though no code path can spend them.
   - Signature deadlines have no upper bound.
   - `setGuardian` and `setBackup` do not reset the veto budget, while authenticator rotation does.
   - The deployer must enroll before it can distribute the supply.
8. **Tooling in this container.** `registry.npmjs.org` doesn't resolve and Foundry downloads are blocked, so the Solidity and JS suites can't run here. Verification will run in GitHub Actions: `foundry-rs/foundry-toolchain`, Node, Rust, a JDK, and macOS for Swift.

## 2. Phases and specs

Each spec is one PR, written tests first. Order matters: nothing is changed until the imported baseline is green in CI.

### Phase 0: land the workflow (prerequisite)
- **S0.1** Merge the setup branch to `main` and sync labels. **Needs your OK:** a PR to `main`, or permission to push.

### Phase 1: import and consolidate (no behaviour changes)
- **S1.1** Monorepo layout, using one canonical copy of each file:
  - `contracts/`: a Foundry project with `src/` and `test/`, including the invariants, Echidna harness and mutation runner
  - `packages/authenticator-core/`: the JS core, used by the console
  - `apps/console/` and `apps/mobile/`: the console, and the KeyVault sources
  - `ports/{rust,kotlin,swift}/`
  - `enterprise/`, `migration/` and `research/pending-enroll/`
  - `docs/`, `diagrams/` and `assets/`

  Drop `__MACOSX`, `.DS_Store` and the duplicate trees. Keep the later `next_steps_status.md` and the PDF.
- **S1.2** Pin dependencies: OpenZeppelin 5.0.2 as a Foundry lib or npm package (one way, not both), solc 0.8.24, and the Node lockfiles.
- **S1.3** CI matrix, one job per component, to prove the stated baseline. The "Stated results" column of the table above is the bar. Echidna and long fuzz runs go in a nightly workflow.
- **S1.4** A baseline report issue: the stated results against what CI actually shows.

### Phase 2: security fixes and test hardening (contracts)
- **S2.1** Decide the canonical token: ECDSA-only v5, or v5 + ERC-1271. **Recommended: v5 + ERC-1271 with the recorded-kind fix (S2.2).** It's needed for enterprise, and it has a single source.
- **S2.2** EIP-7702 fix for the ERC-1271 path:
  - Record whether the authenticator is an EOA or a contract when it is set.
  - Reject authenticators carrying an EIP-7702 delegation (`0xef0100` prefix).
  - Tests first: an EOA that gains a delegation after enrollment must still be checked with ECDSA only.
- **S2.3** Make every revert test assert the exact custom-error selector. Re-run mutants E1–E6.
- **S2.4** Mutation runner in nightly CI. The Reviewer records E6 as accepted and redundant, or removes the redundant check.
- **S2.5** Research issue on the smaller observations in §1.7. The Adviser decides fix or document for each.

### Phase 3: signing core and ports
- **S3.1** One shared JS core package, with the console depending on it.
- **S3.2** Rust, Kotlin and Swift ports reproduce `vectors.json` in CI.
- **S3.3** Seed-backup decision (**needs you**): add BIP-39/BIP-32 derivation and vectors to all cores, or change the design to raw-key backup. **Recommended: BIP-39/BIP-32.**
- **S3.4** A JS port of `tools/memo` using the same on-disk format, to cache vector generation and fuzz-seed results across threads.

### Phase 4: enrollment-race defence
- **S4.1** A research issue to rebuild the missing `enrollment_race_research.md` from the prototype.
- **S4.2** An Adviser proposal: adopt pending enrollment and the cancel key in the canonical token, or keep it as research. It must include the missing EIP-7702 and ERC-1271 pending-path tests.

### Phase 5: enterprise and migration on the canonical token
- **S5.1** Rebase `MultiVerifier` and `LegacyMigrator` onto the canonical token, instead of their own copies. Their suites must stay green.

### Out of scope (blocked outside this environment)
Native app builds and device biometric tests, real MetaMask and hardware-wallet runs, MPC integration, and the independent security audit. Each gets a tracking issue labelled `status:blocked`.

## 3. Decisions needed from you
1. Phase 0: may I open a PR from the setup branch to `main`, or push directly?
2. Canonical token (S2.1): v5 + ERC-1271 with the EIP-7702 fix? (recommended)
3. Seed backup (S3.3): BIP-39/BIP-32 or raw key?
4. Should the large binaries (the 1.5 MB PDF, 13 PNG/SVG diagrams and the 190 KB photo) be committed, or kept out of git?
