# Legacy token migration to the 2FA token

A contract that takes an existing ERC20 and issues the 2FA token (`TwoFactorToken`, v5) 1 for 1. The legacy tokens are sent to a burn address, and the same amount of new tokens is minted to the holder.

## Contracts

| File | What it is |
|---|---|
| `src/LegacyMigrator.sol` | Burns legacy tokens and mints the new token. Deploys the new token in its constructor. |
| `src/MigratingTwoFactorToken.sol` | `TwoFactorToken` with one addition: `mintFromMigration`, callable only by the migrator fixed at deployment. Starts with zero supply. |
| `src/TwoFactorToken.sol` | The v5 token, unchanged. |

## How a holder migrates

1. Approve the migrator for `amount` of the legacy token.
2. Call `migrate(amount)`. The migrator:
   - sends `amount` legacy tokens to `0x000000000000000000000000000000000000dEaD` (the sink);
   - checks that the sink received exactly `amount`;
   - mints `amount` of the new token to the holder.
3. The new tokens start **Locked**. The holder enrolls a device before spending (see the TwoFactorToken design).

## Guarantees (enforced and tested)

- New supply equals total migrated, and total migrated equals what the sink received from migrations.
- New supply never exceeds the legacy tokens burned.
- Only the migrator can mint the new token.
- The migrator holds no legacy tokens after each call.
- Fee-on-transfer tokens are refused: the sink must receive exactly the amount, or the call reverts.
- Tokens that return nothing from `transferFrom` (USDT-style) work, through SafeERC20.
- A reentrant legacy token is stopped by the reentrancy guard, and the guard's own revert reason reaches the caller.
- Migration closes at `migrationEnd`, set at deployment.
- Deployment refuses a past end time, a legacy token whose decimals are not 18 or cannot be read, and a recovery delay below the 2-day minimum.
- No owner, no pause, no upgrade.

## Tests

```bash
cd migration
forge build
forge test     # 14 unit tests and 4 invariant campaigns
```

Mutation check: a missing exact-amount check, a missing reentrancy guard, a doubled mint, and a missing end-time check each fail the suite. The reentrancy test is written so that it fails only for the reason it is meant to catch.

## Decisions a holder should know about

- **Migrated tokens are Locked.** Migration gives the holder a 2FA token that cannot be spent until a device is enrolled. Tell holders to enroll before or right after migrating.
- **Burn is a transfer to a dead address.** This works for any ERC20. It is not a `burn()` call, so a legacy token with its own burn function is not used. The sink's key is not held by anyone, so the tokens are effectively out of circulation, but a token issuer that blacklists the sink address would block migration.
- **The peg is strict.** Fee-on-transfer tokens are refused, not partially migrated. Rebasing tokens were not tested.
- **No refund and no reversal.** Once migrated, the legacy tokens are gone.
- **Unmigrated tokens after the end are stranded.** The migrator does not reopen after `migrationEnd`. Choose the end time with holders in mind.
- **Tokens already sent to the sink before deployment cannot be claimed.** The migrator only mints for amounts it sends to the sink itself, so it cannot claim earlier transfers.
- **Legacy tokens with more than 18 decimals, or with an unreadable decimals function, cannot be migrated.**
- **Not audited.** The contracts are research code. Do not use them with real value without an independent audit.
