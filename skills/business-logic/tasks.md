# Tasks: business logic

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (B-001, B-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing rule to follow on every task
  - `gap`: a known weakness in the design
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### B-000 [kind] Short title
- Source: README section, contract function, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### B-017 [gap] EIP-7702-delegated device keys
- Source: plan #1 findings, #7 (2026-11), skills update 2026-12-09
- Detail: The canonical token chooses ECDSA or ERC-1271 by the authenticator's code at check time. An EOA device that gains an EIP-7702 delegation is then judged by the delegate. #7 records the authenticator kind at set time and rejects delegated EOAs. Rules R3, R6 and R7 depend on it.
- Status: open

### B-016 [lesson] Recovery wait under a wallet-key thief
- Source: Attack vector analysis 2026-12-04, L-7
- Detail: With the device lost and no backup, three wallet vetoes stretch recovery to 15 times the delay (30 days at the 2-day minimum). Keep this bound documented and tested.
- Status: open

### B-015 [gap] approve works although transferFrom always reverts
- Source: Attack vector analysis 2026-12-04, L-5
- Detail: Wallets show approvals that can never be used. v6 proposal: make approve revert with TwoFactorRequired.
- Status: open

### B-014 [gap] No rescue, pause or upgrade path
- Source: Attack vector analysis 2026-12-04, L-4
- Detail: No admin key can be abused, but frozen tokens and bugs cannot be fixed after deployment. Decide whether that trade-off stands, and say so in the README.
- Status: open

### B-013 [gap] Tokens sent to contracts or unenrollable addresses are locked forever
- Source: Attack vector analysis 2026-12-04, L-2, PoC AV-09
- Detail: secureTransfer to the token contract succeeds. v6 proposal: revert when to == address(this), and document that only accounts able to call enroll can ever spend.
- Status: open

### B-012 [gap] Wallet veto budget survives a guardian change
- Source: Attack vector analysis 2026-12-04, L-1, PoC AV-08
- Detail: setGuardian clears the pending recovery but not vetoCount. v6 proposal: reset veto counters on every role change.
- Status: open

### B-011 [gap] Disable reopens the wallet-key enrollment race
- Source: Attack vector analysis 2026-12-04, M-5, PoC AV-07
- Detail: setAuthenticator(0) returns the account to Locked, so a wallet-key holder can enroll their own device. Sweeper bots already automate leaked-key draining. v6 proposal: remove disable; rotation only. The pre-enrollment race itself stays a documented limit (B-001).
- Status: open

### B-010 [gap] Compromised guardian takes over if the owner misses the window
- Source: Attack vector analysis 2026-12-04, M-4
- Detail: executeRecovery succeeds for anyone after the delay, even when the owner still has the device. Mitigation is a longer delay (7 days or more recommended), alerting on RecoveryProposed, and a future M-of-N guardian option.
- Status: open

### B-009 [gap] Hostile backup blocks recovery forever
- Source: Attack vector analysis 2026-12-04, M-3, PoC AV-05
- Detail: Backup vetoes are unlimited and do not slow the guardian. v6 proposal: cap backup vetoes at 3 per cycle, count them toward the delay doubling, and let wallet key plus backup replace a hostile guardian.
- Status: open

### B-008 [gap] New device address is never proven
- Source: Attack vector analysis 2026-12-04, M-2, PoC AV-04
- Detail: setAuthenticator and proposeRecovery accept any address. A typo freezes an account with no guardian. v6 proposal: require an AcceptDevice signature from the new device, as enroll already does.
- Status: open

### B-007 [gap] After enrollment the device key alone controls the account
- Source: Attack vector analysis 2026-12-04, H-1, PoC AV-01 and AV-02
- Detail: A stolen device key drains the full balance in one transaction and can wipe a pending recovery by re-setting the guardian. Rules R6 and R7 make the design single-factor after enrollment. v6 proposal: spending above a device-only daily limit, and every role change, need both the device and the wallet key.
- Status: open

### B-001 [decision] Thief who holds the wallet key before enrollment
- Source: README "Limits", `enroll`
- Detail: Before enrollment, a thief with the wallet key can enroll their own device and guardian. Decide whether to add a mitigation (for example an enrollment window, or a device pre-set by the issuer). Until decided, the limit stays as written in the README.
- Status: open

### B-002 [gap] Lost device before enrollment strands tokens
- Source: README "Limits"
- Detail: Recovery needs an enrolled account, so tokens stay Locked forever if the device is lost before enrollment. An issuer rescue path would need a trusted party. Decide whether one is in scope.
- Status: open

### B-004 [question] Does a role change cancelling a pending recovery match intent?
- Source: `setGuardian`, `setBackup`, `setAuthenticator`
- Detail: A device-signed change to the guardian or backup deletes a pending recovery without spending a veto. The authenticator change also resets the veto count. Confirm this is intended, because the owner can cancel a recovery without using a veto.
- Status: open

### B-005 [question] Re-proposal after a wallet veto
- Source: `proposeRecovery`, `cancelRecovery`
- Detail: After a wallet-key veto, the guardian can propose again straight away, with the doubled wait. Confirm the guardian should be able to do this, or whether a cool-down is wanted.
- Status: open

### B-006 [rule] The deadline is inclusive
- Source: `_authorize`, `enroll`
- Detail: A signature is valid when the block timestamp equals its deadline, and rejected only after it. Keep this behaviour unless the spec says otherwise, and cover it with a test at the exact boundary.
- Status: open

## Closed

### B-003 [gap] Contract wallets cannot be the authenticator
- Source: README "Limits"
- Detail: The authenticator must be an EOA. Supporting contract wallets needs an ERC-1271 validation path, which is absent. Decide whether it is in scope.
- Resolution: The canonical token kept in Phase 1 (plan #1, decision 2) has an ERC-1271 path, so contract wallets can be the authenticator. The EIP-7702 flaw in that path is tracked by #7 and B-017.
- Status: superseded
