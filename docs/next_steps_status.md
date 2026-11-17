# Next steps: status

**Status:** progress report against the four next steps in `mobile_authenticator_design.md` (section 11). Not audited.

| # | Step | Status | Evidence / blocker |
|---|---|---|---|
| 1 | Build the shared core and pass the EIP-712 vectors | **Done (reference implementation)** | `authenticator/`: 35 checks pass, including 5 end-to-end checks against the real v5 contract on a local chain |
| 2 | Prototype the Android and Apple apps (enrol, sign `SecureTransfer`, render the summary) | **Not started in this environment** | No Android SDK, Xcode, or Swift toolchain here. The native ports must reproduce `authenticator/vectors/vectors.json` before any UI work |
| 3 | Biometric and memory tests on physical devices | **Blocked** | Requires physical Android and iPhone devices. Emulators report software-only keystores, so they cannot test this. Test plan in section 4 below |
| 4 | Independent security review | **Blocked; scope prepared** | Requires an external reviewer. Scope and questions are in `security_review_scope.md` |

## What was verified

- The core's EIP-712 digests equal what the contract checks: an `Enroll` and a `SecureTransfer` signed by the core were accepted on chain.
- A relayer that changed the amount after signing was rejected by the contract.
- A replayed transfer was rejected by the contract.
- A request for another chain was refused by the core, before any signing.
- Tokens listed in the summary are rendered from the signed fields. An unlisted token is shown as raw base units, labelled as unlisted.

## What was found and fixed during this step

- The token symbol lookup compared a checksummed address with a lowercase key, so the symbol fell back to a generic name. Fixed with a case-insensitive lookup. An unlisted token now shows raw base units with its address, rather than a made-up symbol.

## Section 4: test plan for step 3 (for the device team)

1. Enrolment change invalidates the wrapping key, on both platforms.
2. Failed biometric matches trigger lockout and no signature is produced.
3. The prompt cannot be bypassed by the app's own code path (test with a debugger attached and with a modified build).
4. After signing, the key buffer is zeroed (heap inspection on a debug build; document what the platform allows).
5. Screen capture and screenshots are blocked on the signing screen.
6. Rejecting on the device aborts the flow and no signature is returned.

## Recommended order from here

1. Native teams run `vectors.json` against their ports before any UI is built.
2. Device tests (step 3) on at least one Android and one iPhone model.
3. Independent review (step 4) before any release, using `security_review_scope.md`.

## Update: console (MetaMask integration) built

Built and tested in `console/`:

- EIP-6963 discovery that selects MetaMask by `rdns`, and refuses to fall back to another wallet.
- Enroll, send, and disable flows. Each checks the device's answer (digest and signer) before the wallet sends anything.
- A QR text transport (`twofa:req:1:` / `twofa:sig:1:`) and a reference phone handler that validates against its own allowlist and asks for approval.
- A browser page, a build step, and a static server.

Verified: 16 checks pass from a clean install. They run the real v5 contract on a local chain, with a stand-in for MetaMask and a stand-in for the phone. Refusals covered: a signature from another key, a different amount, a user rejection on the phone, and a transfer after disable (the contract rejects it).

Update: the browser page is now verified in headless Chromium (`npm run e2e`), against the real contract. MetaMask itself has not been run against it.

Not verified:

- MetaMask itself (only a stand-in wallet with the same discovery identifier was used).
- The QR code is rendered by a library, but no scanner has read it back in this environment.
- The phone apps are not built, so the phone side is only the Node reference handler.

Open items: camera scanning, showing the phone's device address for checking on the console, and guardian/backup confirmation on the phone's screen.
