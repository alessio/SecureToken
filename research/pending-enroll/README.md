# Enrollment-race prototype

A prototype of the defence described in `docs/enrollment_race_research.md`. A thief who holds the wallet key can start an enrollment before the owner. This version makes that enrollment **pending**, not active, and lets a separate cancel key veto it during a delay.

**Research code. Not audited. Do not hold real value with it.**

## Files

| Path | What it is |
|---|---|
| `src/PendingEnrollToken.sol` | The token. The v6 enrollment checks, plus a cancel key, pending enrollment, cancellation, activation after the delay, and a cancel-key co-signed enrollment that activates at once. |
| `test/PendingEnroll.t.sol` | 13 deterministic scenarios: the race, veto, the wallet key's inability to cancel, the delay boundary, owner recovery, wrong co-signatures, the cancel key's limits, repeated attacks, disable and re-race, a compromised cancel key, and the legacy path. |
| `test/PendingEnrollFuzz.t.sol` | A stateful fuzzer. The handler is the account; each action predicts its outcome from the pre-state. 9 invariants and a coverage run. |
| `test/Vm.sol` | The Foundry cheatcode interface used by the tests. |

## Run

```bash
npm install                  # OpenZeppelin 5.0.2
forge test                   # 13 scenarios, 9 invariants, 1 coverage run
```

Foundry must be installed (https://book.getfoundry.sh). Solidity 0.8.24.

## The rules the design enforces

- **Cancel key:** set once at deployment, must be an EOA, must differ from the account, and can only cancel a pending enrollment. It cannot enroll alone, spend, or act as the account.
- **Pending:** a wallet-key and device enrollment without the cancel key's co-signature is recorded as pending for `enrollDelay` seconds. It cannot spend while pending.
- **Veto:** only the cancel key can cancel a pending enrollment. A successful cancel removes it.
- **Activation:** anyone may activate a pending enrollment once its delay has passed and it has not been cancelled. Never earlier.
- **Co-signed enrollment:** the wallet key submits and the cancel key co-signs the same digest. It activates at once and replaces any pending enrollment.
- **No cancel key:** enrollment is immediate, as in v6. This configuration keeps the race open.

## What the tests show, and what they do not

- The scenario tests and the fuzzer both fail on each of five planted bugs: no delay, a wallet key that can cancel, no pending state, no co-signature check, and a cancel that does not remove the pending enrollment.
- **Known limit, by design:** if the owner never cancels, the thief activates once the delay has passed. The delay protects only if the owner or a watchtower acts within it.
- **Known limit, by design:** a compromised cancel key lets the thief co-sign and enroll immediately.
- **Not implemented:** atomic device binding at issuance (the migrator enrolling the device in the same transaction that mints). The prototype sets only the cancel key, at deployment.
- **Not tested:** activation of a device that later acquires an EIP-7702 delegation. The contract refuses it at activation, which is fail-closed, but no test covers that case.
- **Not tested:** a contract-based device (ERC-1271) in the pending path.
- Single account only. No gas-cost analysis. No audit.
