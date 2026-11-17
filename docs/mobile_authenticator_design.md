# Mobile authenticator app: design for Android and Apple (outline for discussion)

**Status:** outline design for discussion. Not implemented, not audited.
**Purpose:** a phone app that holds the device key (factor 2) for TwoFactorToken (v5). It signs the five EIP-712 types, gates every signature on biometric authentication, and shows the user what they are approving.

---

## 1. Summary

The app holds a **secp256k1 device key**, which is the only key type the contract accepts. Neither Apple's Secure Enclave nor Android's Keystore or StrongBox can generate or hold secp256k1 keys, because they support P-256 only. So the design uses a software secp256k1 key, **encrypted at rest under a hardware-bound AES key that requires a biometric check for every use**. The plaintext key exists only inside a single signing call and is wiped afterwards.

Three properties follow from this:

1. **Biometrics gate every signature.** Without a fresh biometric match, the wrapping key cannot be used and the device key cannot be decrypted.
2. **The app shows the summary it signs.** The app computes the human-readable summary from the same bytes it signs, so the user sees what the signature will authorize, on the phone, before approving.
3. **The phone is a separate device from the browser.** A compromised browser or console cannot make the app sign something the user did not see.

The main limitation: while a signature is being produced, the plaintext key is in the app's memory. A compromised OS can read it then. Section 7 covers this.

## 2. What the hardware can and cannot do

| Capability | Apple (Secure Enclave) | Android (Keystore / StrongBox) |
|---|---|---|
| secp256k1 keys | No | No |
| P-256 keys in hardware | Yes | Yes (StrongBox where present, otherwise TEE) |
| Keys non-exportable | Yes | Yes |
| Biometric-gated key use | Yes (access control on the key) | Yes (`setUserAuthenticationRequired`, per-use auth) |
| Hardware-bound AES wrapping key | Yes, via Keychain access control | Yes, via Keystore AES key |

Consequence: the hardware can protect a **wrapping key**, not the **signing key**. The secp256k1 private key lives in encrypted app storage, not in a secure element.

**Future option (Phase 2):** a P-256 signing key inside the Secure Enclave or StrongBox, with a contract that verifies P-256 signatures (for example through a P-256 precompile where the chain offers one, or a verifier contract). This removes the software key entirely, but it is a contract change, not an app change, and it is out of scope for v5.

## 3. Key model

- **Device key:** secp256k1, derived from a BIP-39 seed (24 words) so it can be backed up and restored. The device address is the `authenticator` in the enrollment.
- **Wrapping key:** AES-256-GCM. On Android it is a Keystore key; on Apple it is a Keychain item protected by a biometric access control. It cannot be exported.
- **Envelope:** the BIP-39 seed or the derived private key is encrypted with the wrapping key. The ciphertext and nonce are stored in app-private storage. Associated data binds the ciphertext to the account and the app version.
- **Invalidation:** the wrapping key is created with `biometric current set` semantics. If the user enrols a new fingerprint or face, the key is invalidated, and the seed must be restored from the backup. This stops an attacker who adds their own biometric from using an existing key.

## 4. Biometric authentication

| Platform | Mechanism | Per-use check |
|---|---|---|
| Android | `BiometricPrompt` (API 28+) with a `CryptoObject` that wraps a `Cipher` bound to the Keystore key, and `setUserAuthenticationParameters` requiring strong biometrics on every use | The cipher only initialises after the prompt succeeds |
| Apple | `LocalAuthentication` with a Keychain item whose access control requires `biometryCurrentSet`; the read prompts for Face ID or Touch ID | The Keychain read fails without a fresh match |

Rules:

1. **Strong biometrics only.** No device PIN fallback for signing. A PIN fallback would allow a shoulder-surfed PIN to sign.
2. **Every signature needs a fresh match.** No caching of an authenticated session for signing.
3. **Enrolment is biometric-gated too.** Creating or restoring a key needs a match, so an unlocked phone alone cannot add a new device key.
4. **Failure is closed.** Three failed matches, or a lockout, stop the signing flow and require the device passcode to unlock the app again.

## 5. Signing flow

The console (or a relayer) hands the app a request. The default transport is **QR**, so the phone never needs a network connection to sign. WalletConnect is an optional second transport.

1. **Receive.** The app scans a QR code containing the typed data, or receives it over WalletConnect.
2. **Parse and validate.** The app checks:
   - `primaryType` is one of `Enroll`, `SecureTransfer`, `SetAuthenticator`, `SetGuardian`, `SetBackup`. Anything else is rejected.
   - The domain (`name`, `version`, `chainId`, `verifyingContract`) matches an **allowlist shipped with the app**, one entry per supported chain and deployment.
   - Field types match the schema exactly. Unknown or extra fields are rejected.
   - The deadline is in the future and within a maximum window (for example 15 minutes for transfers).
3. **Render.** The app builds the summary from the typed fields, not from any text sent with the request. For a transfer: amount in token units (decimals from the allowlist), recipient address, account, nonce, and deadline. The summary is shown in full before the user can continue.
4. **Confirm.** The user taps Approve, then completes a biometric check. Cancel discards the request.
5. **Sign.** The app unwraps the seed (or key) inside the biometric-gated call, signs the EIP-712 digest, and zeroises the key material.
6. **Return.** The signature is shown as a QR code (or sent over WalletConnect). The app then clears the request from memory.

```mermaid
sequenceDiagram
    participant C as Console
    participant A as Authenticator app
    participant B as Biometric + Keystore/Keychain
    participant U as User

    C->>A: typed data (QR)
    A->>A: validate type, domain allowlist, fields, deadline
    A->>U: show summary computed from the signed fields
    U->>A: Approve
    A->>B: unwrap device key (biometric required)
    B-->>U: Face ID / fingerprint prompt
    U-->>B: match
    B-->>A: wrapping key released for this call only
    A->>A: decrypt key, sign EIP-712 digest, zeroise
    A-->>C: signature (QR)
```

## 6. Enrollment, backup, and recovery

- **Enrolment.** The app generates the device key, shows the device address, and the user enrols it with the console (the wallet key submits `enroll`, and the app signs the `Enroll` message as in step 5).
- **Backup.** The seed phrase is shown once, in a screen that asks the user to confirm several words. It is not sent anywhere. The user is told to store it offline.
- **Restore on a new phone.** The user enters the seed phrase, which regenerates the same device address. No contract change is needed. The biometric key is created anew on the new device.
- **Lost phone, seed kept.** Restore from the seed. Same address, same enrollment.
- **Lost phone and seed.** Guardian recovery (`proposeRecovery`, then the wait) replaces the device. The owner's wallet key can veto as in the v5 design.

**Important:** the seed phrase is the factor 2 secret. Anyone holding it can sign for the account, so an attacker who obtains it and the wallet key can move tokens. This is the same risk as any software wallet seed, and it is the cost of the software key described in section 2.

**Cloud backup:** the encrypted envelope must be excluded from iCloud Keychain sync and from Android auto-backup (`allowBackup="false"` and the device-transfer rules), so that a copy cannot leave the device. The seed phrase itself is never stored by the app.

## 7. Threat model

| Threat | Mitigation | Residual risk |
|---|---|---|
| Stolen phone, locked | Biometric per use; wrapping key unusable without a match | Coercion of the user |
| Stolen phone, unlocked, attacker has the wallet key | Biometric required for each signature | Attacker can ask the user to approve; the summary and the device prompt show what is approved |
| Attacker adds own fingerprint or face | Key invalidated on enrolment change (current-set semantics) | Restore from seed is then needed |
| Malicious console sends a different transfer | App renders the summary from the signed fields; user approves on the phone | User approves without reading |
| Lookalike app | Store listing and signing key checks; app verifies its own integrity where the platform allows | Users installing from unofficial sources |
| Rooted or jailbroken device | Detect and warn; refuse to sign on compromised devices where detection is reliable | Detection can be bypassed; a rooted OS can read memory during signing |
| Memory scraping during signing | Key in memory only during one call; zeroise; disable screenshots and screen capture on the signing screen | A compromised OS can read memory during the call |
| Seed phrase leaked | None in the app | Must be avoided by the user; treat as a full factor 2 compromise |
| Replay of an old signature | Nonce and deadline are enforced on chain; the app also refuses expired requests | None beyond the chain's checks |
| Cloud backup exposes the key | Excluded from sync and auto-backup | Depends on OS correctness |

## 8. Architecture

- **Shared core.** One implementation of EIP-712 hashing, schema validation, and secp256k1 signing, used by both apps, so that parity is tested once. A well-reviewed Rust library exposed through bindings (for example uniffi) is a reasonable choice. The core must be tested against published EIP-712 test vectors and against the contract's own digests.
- **Android.** Kotlin with Jetpack Compose. `BiometricPrompt`, Android Keystore. Minimum API 28, the first version with `BiometricPrompt`.
- **Apple.** Swift with SwiftUI. `LocalAuthentication`, Keychain with access control. Minimum OS version to set during design.
- **No backend.** The app does not talk to a server to sign. The only network use is optional: reading the nonce from a chain RPC chosen by the user, and WalletConnect.
- **No analytics or third-party SDKs** in the signing path.

## 9. Testing

1. **Vectors.** EIP-712 digests for all five types compared with the contract's `_hashTypedDataV4` output and with a reference library.
2. **Negative tests.** Wrong domain, unknown type, extra field, expired deadline, changed amount after rendering. Each must be rejected or shown.
3. **Biometric tests on real devices.** Emulators report software-only keystores, so hardware behaviour must be tested on physical phones: enrolment change invalidates the key, lockout after failed matches, the prompt cannot be bypassed.
4. **Memory tests.** Confirm the key is zeroised after signing (heap inspection on a debug build).
5. **Fuzzing.** The QR and WalletConnect parsers, with malformed JSON and oversized inputs.
6. **Cross-check.** A signature from the app must pass `ecrecover` on the contract in the end-to-end test in the console.

## 10. Open questions

1. Is a software secp256k1 key with biometric-gated unwrapping acceptable for the value the accounts will hold, or should Phase 2 (P-256 hardware keys with a verifier contract) be prioritised?
2. Which minimum OS versions are acceptable for both platforms?
3. Should the seed phrase be 12 or 24 words?
4. Who signs the app and maintains the allowlist, and how are allowlist updates delivered without weakening the check?
5. Is QR as the default transport acceptable for the user experience, or is WalletConnect required from day one?

## 11. Next steps if approved

1. Build the shared core and pass the EIP-712 vectors (section 9.1).
2. Build a minimal Android and Apple prototype: enrol, sign a `SecureTransfer`, render the summary.
3. Run the biometric and memory tests on physical devices.
4. Commission an independent security review of the key handling and the signing screen before any release.

---

*Outline for discussion. The app, the contract, and the console have not been audited. Do not use this design to hold real value without an independent audit.*
