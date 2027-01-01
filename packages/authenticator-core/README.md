# Authenticator signing core (reference implementation)

The shared signing logic for the device key (factor 2) of TwoFactorToken. It validates a request, renders the summary the user must approve, computes the EIP-712 digest, and signs. The Android and Apple apps must reproduce its outputs. A Rust port lives in `../../ports/rust`.

## Contents

| Path | What it is |
|---|---|
| `src/core.mjs` | Validation (allowlisted domain, exact fields and types, deadline window), summary rendering, digest, signing |
| `src/transport.mjs` | The QR text codec (`twofa:req:1:`, `twofa:sig:1:`). Texts over 4096 characters and malformed payloads are refused |
| `src/device-app.mjs` | The phone app's request handler: decode, validate, ask for approval, sign |
| `test/core.test.mjs` | 24 unit tests, one per rejection path, plus summary, pinned-name, wrong-type and private key regressions |
| `test/transport.test.mjs` | 5 codec tests: round trips, malformed texts, the size limit, the package exports |
| `test/vectors.test.mjs` | Regression check against `vectors/vectors.json` |
| `test/chain.test.mjs` | End-to-end: the core signs, the real contract (the canonical v5 + ERC-1271 token, from `../../contracts/src`) accepts or rejects |
| `vectors/vectors.json` | 7 positive and 7 negative cross-platform vectors (digest, summary, signature) |
| `vectors/generate.mjs` | Regenerates the vectors. Run only when the core changes on purpose |

## Use

Node code and the browser import map read `two-factor-authenticator-core/core.mjs`, `/transport.mjs` and `/device-app.mjs`. The console keeps generated copies of the three in `apps/console/src/` (`npm run abi` there).

The EIP-712 domain name is the token's ERC-20 name. A policy pins it per token (`tokens[address].name`); without it, only `TwoFactorToken` is accepted. A name in a request alone is never trusted. A policy that lists the token twice, with keys that differ only in case, is refused. The version is always `1`.

## Run

```bash
npm install
npm test          # 48 checks; needs ../../contracts/src/TwoFactorToken.sol for the chain test
npm run vectors   # regenerate vectors (review the diff before committing)
```

The chain test starts a local anvil chain through `tools/test-chain`, so Foundry's `anvil` must be on `PATH`, at the version `.github/workflows/ci.yml` pins (`tools/test-chain/README.md` says how to install it).

## Limits of this reference

- `signRequest` and `deviceAddress` throw for a private key that is not `0x` and 64 hex digits, or is out of range. Their errors never quote the key.
- JavaScript cannot reliably wipe key material. The native apps must zeroise the key after signing; this core does not prove that.
- The core does not talk to the device, the Keystore, or the Secure Enclave. Those are the native layers' job (see `docs/mobile_authenticator_design.md`).
- The private key in the test vectors is a fixed, public test key (`0x1111…`). Never use it for real value.

## Fixed in this round

- Address values were compared with `0n` (a BigInt), so the zero-address checks never fired. A disable showed `New device 0x0000…` instead of the Locked warning, and empty roles showed a zero address instead of `none`. Found by the Rust port. Fixed, the vectors regenerated, and a regression test added.
