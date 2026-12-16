---
name: mobile-poc
description: "Track B of Plan 0003 (specs P3.B1, P3.B2) - bare-minimum standalone Mobile Authenticator PWA PoC in apps/mobile-poc/ backed by packages/authenticator-core. Covers local PoC key vault, pairing address QR, camera QR scanning of twofa:req:1:, human-readable approval rendering across all 5 EIP-712 types, scannable twofa:sig:1: QR output, pinned allowlist enforcement, and explicit PoC-only boundaries separate from Stage 2 native apps. Use when building or reviewing apps/mobile-poc/."
---

# Mobile authenticator PoC (Plan 0003 Track B)

Read `tasks.md` in this folder first, plus `docs/mobile_authenticator_design.md` and `docs/plans/0003-poc-bundle.md`. Load `mobile-authenticator` for shared EIP-712 type layouts and `business-logic` for contract rules.

## Owned scope (disjoint specs)

- **`P3.B1` (PWA shell, local vault & approval UI):** `apps/mobile-poc/index.html`, `apps/mobile-poc/app.mjs`, `apps/mobile-poc/vault.mjs`, `apps/mobile-poc/manifest.webmanifest`, `apps/mobile-poc/test/vault.test.mjs`.
- **`P3.B2` (Camera QR scanner & response QR generator):** `apps/mobile-poc/qr.mjs`, `apps/mobile-poc/test/qr.test.mjs`.

Consume `packages/authenticator-core` (including its `vectors/vectors.json` and shared transport codec exported by `P3.0`) read-only. Never duplicate `core.mjs` logic inside `apps/mobile-poc/`.

## PoC-only boundaries (non-negotiable)

1. **Prominent PoC notice.** Every screen must display: **PoC ONLY — NOT hardware Keystore/Secure Enclave; unaudited research code; testnet tokens only**. Never claim hardware-backed biometrics or key zeroisation in JS.
2. **Keep Stage 2 native scope intact.** `apps/mobile-poc/` does not replace Stage 2 (`#62`) native Android/iOS apps (`apps/mobile/`, `ports/`).
3. **Never leak or memoize secrets.**
   - Do not log private keys, seeds, mnemonics, or WebCrypto passphrases to `console`, URLs, DOM debug fields, or error messages.
   - Never pass any key, seed, mnemonic, or passphrase into `tools/memo` (`CLAUDE.md` §4).
   - Share only the **device address** (and its pairing QR) with the console.
4. **Key storage (`vault.mjs`).**
   - Generate or restore a secp256k1 device key (using BIP-39 24-word derivation if `#11` has landed; otherwise a random secp256k1 key) in browser-local storage, optionally wrapped with WebCrypto AES-GCM under a user passphrase.
   - An explicit backup view may reveal the secret once with an offline warning; no network request or automatic export ever leaves the browser.

## Signing, allowlist & QR rules

1. **One layout source.** Compute summaries, validation, EIP-712 digests, and signatures strictly through `packages/authenticator-core` (`validateRequest`, `summarize`, `signRequest`). Parity with `packages/authenticator-core/vectors/vectors.json` is mandatory.
2. **Pinned allowlist.** Validate `domain` (`name`, `version`, `chainId`, `verifyingContract`) and token metadata against the allowlist shipped with the build — never trust domain/symbol/decimals sent inside an untrusted request.
3. **Approve from computed lines.** Render the human-readable lines from `summarize()` using safe DOM text escaping (`textContent`), require explicit user Approve/Reject tap, and return nothing on Reject.
4. **Never pay gas.** The mobile PoC never holds ETH/gas or calls `eth_sendTransaction`.
5. **QR transport (`qr.mjs`).**
   - Scan `twofa:req:1:` via camera (`BarcodeDetector` with pure-JS fallback) **and** provide a `<textarea>` paste fallback for HTTP/headless Chromium tests.
   - Render `twofa:sig:1:` as a scannable QR code on screen **and** provide a copy/text fallback.
6. **Pin every dependency.** Any browser QR dependency must use an exact version in `package.json` (`tools/deps/check_pins.py`).

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for the mobile PoC, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
