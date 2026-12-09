---
name: business-logic
description: Business rules of the TwoFactorToken design: Locked by default, device-signed enrollment, secureTransfer spending, device-signed role changes, and guardian recovery with a doubling delay and a bounded wallet veto. Use when a change touches who may move, enroll, change roles, propose, veto or execute recovery, when checking behaviour against the spec, or when asked what the token does.
---

# Business logic

These are the product rules. The README (`docs/secure-erc20-README.md`) "Rules" and "Limits" sections state them for people. The contract states them for the machine. Both must agree.

Read `tasks.md` in this folder first. Open decisions there may change a rule.

## Source of truth

1. The README rules are the spec.
2. The contract is the implementation.
3. If they disagree, say so and stop. Do not change either one silently. Log the conflict in `tasks.md` as a question.

## The rules

- **R1.** Every account starts Locked. A Locked account may receive tokens.
- **R2.** `transfer` and `transferFrom` always revert. A Locked caller gets `Locked`. An enrolled caller gets `TwoFactorRequired`.
- **R3.** Enrollment needs two factors over one message. The account's wallet key submits `enroll`. The new device key signs an EIP-712 `Enroll` over the same authenticator, guardian and backup. Anyone else submitting the same signature is rejected.
- **R4.** Enrollment roles must be distinct, and none may be the account itself. Guardian and backup are optional, and the zero address means unset.
- **R5.** Enrollment consumes the account's nonce. An enrolled account cannot enroll again. It must disable 2FA first, which needs the current device.
- **R6.** `secureTransfer` needs a device signature over from, to, amount, nonce and deadline. It reverts if the account is Locked, the deadline has passed, the nonce is not the next one, or the signature does not recover to the current authenticator. The deadline is inclusive: the call is valid when the block timestamp equals the deadline.
- **R7.** `setAuthenticator`, `setGuardian` and `setBackup` each need the current device's signature. Each one clears any pending recovery.
- **R8.** `setAuthenticator(0)` disables 2FA and returns the account to Locked. Guardian and backup stay set.
- **R9.** Changing the authenticator clears the veto count. Setting a guardian or backup does not clear it.
- **R10.** Only the guardian proposes a recovery, and only for an enrolled account that has a guardian. The new device must not collide with the account, guardian or backup.
- **R11.** Only one recovery may be pending at a time.
- **R12.** The wait is `recoveryDelay` multiplied by 2 to the power of the veto count. The wallet key's veto count is capped at 3, so the wait is at most 8 times the delay.
- **R13.** The owner's wallet key may veto up to 3 times per cycle. The backup key may veto without limit. No other caller may veto.
- **R14.** Anyone may execute a recovery after the wait. Execution re-checks that the new device does not collide with the current roles, replaces the device, and resets the veto count.
- **R15.** `recoveryDelay` is fixed at deployment and must be at least 2 days.
- **R16.** The deployer receives the full supply while Locked. It must enroll before it can pass tokens on through `secureTransfer`.

Tests and mutants check behaviour, not these numbers. When you change a rule, update the README, the contract and the matching tests together.

## Invariants the rules must keep

These are the Foundry invariants in `contracts/test/TwoFactorInvariants.t.sol`. If you change a rule, update its invariant first.

| Invariant | What it keeps true | Rules |
|---|---|---|
| `invariant_supplyIsConstant` | Total supply never changes after deployment | R16 |
| `invariant_tokensConserved` | Tracked balances sum to the supply | R2, R6 |
| `invariant_noPlainTransfer` | Plain transfer and transferFrom never succeed | R2 |
| `invariant_noSpendWhileLocked` | No tokens move out of a Locked account | R1, R6 |
| `invariant_noUnauthorizedEnrollment` | Enrollment needs the account key and a device signature | R3, R4 |
| `invariant_noReplay` | A consumed signature is never accepted again | R5, R6 |
| `invariant_noTamperedPayload` | A signature over one recipient or amount is not accepted for another | R6 |
| `invariant_noExpiredSignature` | A signature past its deadline is never accepted | R6 |
| `invariant_noStaleOrSkippedNonce` | Only the exact next nonce is accepted | R6 |
| `invariant_noRevokedKey` | A rotated-out authenticator cannot authorize transfers | R7 |
| `invariant_noNonceRegression` | The nonce never goes backwards | R5, R6 |
| `invariant_noUnauthorizedRoleChange` | Roles change only with a valid device signature | R7 |
| `invariant_onlyGuardianProposes` | Only the guardian can propose a recovery | R10 |
| `invariant_onlyOwnerOrBackupCancels` | Only the wallet key or the backup key can cancel | R13 |
| `invariant_noEarlyExecution` | No recovery executes before its wait ends | R12, R14 |
| `invariant_vetoCapHolds` | The wallet key's veto count never exceeds 3 | R13 |
| `invariant_delayBounded` | No pending recovery waits longer than 8 times the delay | R12 |
| `invariant_rolesDistinct` | Account, authenticator, guardian and backup never collide | R4 |
| `invariant_pendingWellFormed` | A recovery is pending only on an enrolled account | R10, R11 |

## Known limits (accepted by design)

The README states these. They are not bugs. Changing one is a product decision, and it is logged in `tasks.md` as a decision.

- A thief who holds the wallet key before enrollment can enroll their own device and guardian.
- A lost device before enrollment leaves the tokens Locked permanently. There is no issuer rescue path.
- Plain transfers are disabled for everyone. Every spend needs a device signature.
- The canonical token (`contracts/src/TwoFactorToken.sol`) accepts a contract authenticator through ERC-1271 (`_checkAuthenticatorSignature`), for example the enterprise M-of-N policy. Its known flaw is that an EOA device that later gains an EIP-7702 delegation is judged by the delegate's `isValidSignature`; the fix is #7. Until #7 lands, treat EIP-7702-delegated device keys as unsafe.
- Recovery needs an enrolled account with a guardian. A Locked account cannot recover.

## Procedure for a rule change

1. Name the rule number or numbers affected, and the reason.
2. Update the README rule and the contract together.
3. Update or add the matching invariant and tests.
4. Add or update mutants for the new check.
5. Log the decision in `tasks.md` with the date, the reason and who asked.

## Questions to raise when a request is unclear

- Should the guardian be able to propose again straight away after a wallet veto? Current behaviour: yes, with the doubled wait.
- Is an issuer rescue path wanted for a device that is lost before enrollment?
