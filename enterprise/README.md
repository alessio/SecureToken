# Enterprise verification: M-of-N policy on top of the 2FA token

For an enterprise account, one device is not enough. This adds an on-chain verification policy: an account is controlled by a set of verifiers (each a device key or an MPC wallet), and a transfer needs M approvals, chosen by the amount. The phone app stays in the loop: each verifier approves the same EIP-712 digest that the app already signs.

## Contracts

| File | What it is |
|---|---|
| `src/MultiVerifier.sol` | The policy. Verifier set, amount tiers (threshold and cooling-off delay), proposals, approvals, and ERC-1271 approval checks. |
| `src/TwoFactorToken.sol` | The token. Changed in one place: an authenticator can be a contract (ERC-1271). Single-key devices behave exactly as before. |

## How a transfer is approved

1. Anyone proposes the transfer: `proposeTransfer(from, to, amount, nonce, deadline)`. The policy computes the EIP-712 digest itself, so the amount it approves is the amount that executes.
2. Verifiers approve the digest: each signs it on their device or MPC wallet, and calls `approve` (anyone may relay the signature). Each verifier counts once.
3. The tier decides the rule: for example, under 10 needs 1 approval, under 1,000 needs 2, and above that needs 3 with a one-day cooling-off delay.
4. The holder (or anyone) calls `secureTransfer` on the token. The token asks the policy (ERC-1271). The policy approves only if the threshold is met, the delay has passed, and the proposal has not expired.

Account-control changes (enroll, switching the verifier set, changing guardian or backup) are proposed with `proposeDigest`. They use the top tier, so they carry the cooling-off delay.

## Changing the verifier set

Deploy a new `MultiVerifier` with the new set and tiers, then switch the account's authenticator with a policy-approved `SetAuthenticator`. This needs the current verifiers' approvals, so no single key can change who controls the account.

## Tests

```bash
(cd .. && npm ci)                      # OpenZeppelin 5.0.2, installed at the repository root
forge test                          # 12 tests: thresholds, delay, refusals, verifier-set switch, EOA regression
```

Mutation check: removing the cooling-off delay, the threshold check, the duplicate-approval check, or the verifier check each fails the suite. Removing the expiry check in the ERC-1271 path does not fail any test, because the token enforces the same deadline before it asks the policy. The check is defense in depth, and it is kept.

## Limits

- **Not an MPC protocol.** The policy works with any set of verifiers, and an MPC wallet can be one of them. It does not perform threshold signing. See `../docs/enterprise_mpc_design.md`.
- **Verifier keys are the trust base.** If M verifiers collude or are compromised, the account is compromised.
- **Proposals are public.** Anyone can propose; approval is what matters. A proposal does not move funds by itself.
- **Not audited.** Research code. Do not use it with real value without an independent audit.
