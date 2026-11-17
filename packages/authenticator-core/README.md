# Authenticator signing core (reference implementation)

The shared signing logic for the device key (factor 2) of TwoFactorToken. It validates a request, renders the summary the user must approve, computes the EIP-712 digest, and signs. The Android and Apple apps must reproduce its outputs. A Rust port lives in `../../ports/rust`.

## Contents

| Path | What it is |
|---|---|
| `src/core.mjs` | Validation (allowlisted domain, exact fields and types, deadline window), summary rendering, digest, signing |
| `test/core.test.mjs` | 17 unit tests, one per rejection path, plus summary regressions |
| `test/vectors.test.mjs` | Regression check against `vectors/vectors.json` |
| `test/chain.test.mjs` | End-to-end: the core signs, the real contract (the canonical v5 + ERC-1271 token, from `../../contracts/src`) accepts or rejects |
| `vectors/vectors.json` | 7 positive and 7 negative cross-platform vectors (digest, summary, signature) |
| `vectors/generate.mjs` | Regenerates the vectors. Run only when the core changes on purpose |

## Run

```bash
npm install
npm test          # 36 checks; needs ../../contracts/src/TwoFactorToken.sol for the chain test
npm run vectors   # regenerate vectors (review the diff before committing)
```

## Limits of this reference

- JavaScript cannot reliably wipe key material. The native apps must zeroise the key after signing; this core does not prove that.
- The core does not talk to the device, the Keystore, or the Secure Enclave. Those are the native layers' job (see `docs/mobile_authenticator_design.md`).
- The private key in the test vectors is a fixed, public test key (`0x1111…`). Never use it for real value.

## Fixed in this round

- Address values were compared with `0n` (a BigInt), so the zero-address checks never fired. A disable showed `New device 0x0000…` instead of the Locked warning, and empty roles showed a zero address instead of `none`. Found by the Rust port. Fixed, the vectors regenerated, and a regression test added.
