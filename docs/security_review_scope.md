# Security review scope: TwoFactorToken with authenticator app

**Purpose:** brief for an independent security reviewer. Describes what to review, what the design claims, and where the open risks are. Not a request for a finding of "secure"; a request for an adversarial review.

## 1. In scope

1. **Contract:** `contracts/TwoFactorToken.sol` (v5). Enrollment, device-signed transfers, role changes, guardian recovery, veto budget, locked-by-default accounts.
2. **Signing core:** `authenticator/src/core.mjs`. Validation, summary rendering, digest, signing. Compare with the vectors.
3. **Mobile design (not yet built):** `docs/mobile_authenticator_design.md`. Key wrapping, biometric gating, validation before render, seed backup.
4. **Console and MetaMask design (not yet built):** `docs/metamask_integration_design.md`.

## 2. Claims to test

| Claim | Where it is made | How to test |
|---|---|---|
| A new account cannot spend, by any route | Contract, `transfer`, `transferFrom`, `secureTransfer` | Try every spend path on a Locked account |
| Enrollment needs the wallet key and the device signature | Contract, `enroll` | Submit with a valid device signature from a different sender; with the wallet key and a wrong device |
| A signature authorises exactly one transfer | Contract, nonce and deadline | Replay, reorder, and changed-amount attacks |
| A relayer cannot change recipient or amount | Contract, EIP-712 struct | Tamper each field |
| Recovery needs a guardian, a delay, and cannot be vetoed beyond the budget | Contract, recovery functions | Veto budget, delay doubling, cancellation by third parties |
| The app shows the summary of the bytes it signs | Core `summarize` and `signRequest` | Try to make the summary and the signed fields differ |
| No keys leave the device | Mobile design | Read the key-handling code once it exists |

## 3. Open risks already known to the authors

1. **Wallet-key thief before enrollment** can enroll their own device. Locking does not prevent this.
2. **Plaintext key in memory during signing** on a compromised OS. Mitigated by biometric gating, not eliminated.
3. **Seed phrase is the factor 2 secret.** Anyone holding it plus the wallet key can move tokens.
4. **JavaScript cannot zeroise** key material. Only the native apps can.
5. **Software secp256k1 key.** No platform keystore holds secp256k1. Phase 2 (P-256 hardware keys with a verifier contract) is not built.
6. **Lost device before enrollment** locks tokens permanently. There is no issuer rescue path.
7. **Test coverage.** Enrollment tests check that a call reverts, not which error fires. Mutation testing caught most planted bugs; one mutant survives by design (redundant check).

## 4. Materials provided

- Contract source, the Foundry suite (42 tests), the Echidna harness, and the mutation runner.
- Authenticator core with 35 checks and cross-platform vectors.
- Design documents listed in section 1.

## 5. Out of scope

- Google Authenticator and Microsoft Authenticator (investigated; not used as signers).
- Chain-level consensus issues and the wallet software (MetaMask, WalletConnect) themselves.
- Legal, regulatory, and custody questions.

## 6. Deliverable requested

A written report with: findings ranked by severity, reproduction steps, a statement of what was tested and what was not, and a view on whether the open risks in section 3 are acceptable for a stated value limit.

---

*This is a research design. Nothing here has been audited.*
