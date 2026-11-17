# Google Authenticator and Microsoft Authenticator: integration investigation

**Status:** investigation and options for discussion. Not implemented, not audited.
**Question:** can Google Authenticator or Microsoft Authenticator serve as the device key (factor 2) for TwoFactorToken (v5)?

---

## 1. Summary

**No, not as the device key.** The contract accepts a spend only when `ecrecover` of an EIP-712 signature returns the enrolled device address. Neither app can produce that signature.

- **Google Authenticator** generates TOTP and HOTP one-time codes (RFC 6238 and RFC 4226). It holds an HMAC secret, not a signing key. A six-digit code can't be verified on chain, and it can't authorize a particular transaction.
- **Microsoft Authenticator** supports TOTP codes, push approval with number matching, and passwordless phone sign-in. Its passwordless sign-in uses an asymmetric key pair registered with Microsoft Entra ID, and the app signs an Entra-issued nonce. That key is an RSA-type key in Entra's protocol, not a secp256k1 key, and the signed message is not an EIP-712 structure the contract can check.

Both apps can still play a supporting role. The sections below set out the realistic options and their trade-offs.

## 2. What each app actually does

| Capability | Google Authenticator | Microsoft Authenticator |
|---|---|---|
| TOTP / HOTP codes | Yes | Yes |
| Asymmetric signing key the user can use elsewhere | No | Only for Entra ID sign-in (Entra-registered key, Entra nonce) |
| Push approval with number matching | No | Yes (for Entra ID and other supporting services) |
| Shows what is being approved | No (a code only) | Push shows app or location context; not an arbitrary payload |
| Can sign an arbitrary EIP-712 message | No | No |
| Key is secp256k1 (usable with `ecrecover`) | No | No |
| Backup and sync | Google account sync | Microsoft account backup |

## 3. Why the contract cannot use them directly

The contract checks `_hashTypedDataV4(structHash).recover(sig) == authenticator`. For that to work, the device must hold a secp256k1 private key and sign the exact EIP-712 digest. Neither app exposes such a key or signs arbitrary data.

On-chain TOTP verification is also impractical. A TOTP secret stored on chain is public. Keeping it private with commit-reveal or a zero-knowledge proof is a large design change, and the code still does not bind to a transaction. A six-digit code proves that someone knows a shared secret at a time; it says nothing about which recipient or amount was approved.

## 4. Integration options

### Option A: TOTP as an off-chain gate, with a server holding the device key

1. The account's device key is held by an **authenticator service** (a server, ideally in an HSM or KMS).
2. The user enters a TOTP code from Google or Microsoft Authenticator.
3. The service checks the code, and only then signs the EIP-712 payload with the device key.
4. The signature is submitted on chain as usual.

**Advantages:** uses familiar apps and no new hardware.

**Problems:**
- **The service becomes a trust point.** Compromise of the service gives an attacker the device key, so both factors are in one place. This matches the trust-model warning in the original design.
- **TOTP does not show the payload.** The user types a code without seeing the recipient or amount. A phishing site can ask for the code and submit a different transfer, because the code is not bound to the transaction.
- **Real-time relay.** A code is valid for about 30 seconds, and a phishing site can relay it before it expires.

**Verdict:** weaker than a device that signs the payload. Acceptable only as a convenience tier for low-value actions, with the service in an HSM and rate limits applied.

### Option B: Microsoft Authenticator push with number matching as a console login

Use Entra ID (or another OIDC provider that supports Microsoft Authenticator) to sign the user into the 2FA console, so that the console can show account data and prepare payloads.

**Advantages:** good anti-fatigue protection through number matching.

**Limits:** this gates the console's session, not the chain. Anyone who gets a valid console session still needs the device signature to move tokens, so this adds a layer to the console but not to the contract. Entra ID also becomes a dependency for the account's operation.

**Verdict:** useful for the console and for enterprise custody, but not a substitute for the device signature.

### Option C: Microsoft Authenticator as the device (passwordless key)

Not feasible with the current contract. The key is registered to Entra ID, the signed data is an Entra nonce, and the signature scheme is not ECDSA over secp256k1. Supporting it would need a new verifier on chain, and a verifier for that scheme would be a contract change of the same size as the passkey case in the MetaMask design.

**Verdict:** out of scope for v5. Revisit if a passkey or Entra key verifier is added.

### Option D: Recommended path (unchanged from the MetaMask design)

Keep the device as a secp256k1 account: a hardware wallet with clear-signing, or a phone wallet over WalletConnect. Use Google or Microsoft Authenticator only where they add value: as a second check at the console login (Option B), or as an optional TOTP step for low-value actions (Option A, with a service in an HSM).

## 5. Borrowing one idea from Microsoft: number matching

Microsoft's number matching shows a two-digit code on the sign-in screen and asks the user to type it in the app. That defeats blind approval. The same idea can bind a device approval to a transaction:

- The console shows a short code derived from the payload, for example the first four words of its hash.
- The device displays the same code before signing.
- The user checks that the two match.

This is a substitute for clear-signing on devices that cannot show EIP-712 fields. It is weaker than full clear-signing, because the user must trust the code derivation, so it should be documented and reviewed before use.

## 6. Comparison

| Option | Device is a signing key | Shows payload | Phishing-resistant | Trust point | Fit for v5 |
|---|---|---|---|---|---|
| Hardware wallet or phone wallet (recommended) | Yes | Yes, with clear-signing | Yes | The device | Yes |
| A: TOTP plus service | No (service signs) | No | No | The service | Low-value tier only |
| B: Authenticator login to console | No | Console only | Partly | Entra or IdP | Console layer |
| C: Authenticator passwordless key | Entra key, not secp256k1 | No | Yes, for Entra | Entra | No, needs new verifier |

## 7. Open questions

1. Is a custodial service acceptable for any accounts, and if so, under what limits?
2. Should TOTP be accepted at all for spending, or only for console access?
3. Does the number-matching adaptation (section 5) need a formal specification before use?
4. Which identity provider does the console use for its own login?

## 8. Next steps if approved

1. Decide whether Option A is in scope, and if so, specify the authenticator service's controls (HSM, rate limits, audit logging).
2. Specify the number-matching derivation (section 5) and review it.
3. Prototype the console login with Entra ID and number matching (Option B).

---

*Outline for discussion. The design has not been audited. Do not use it to hold real value without an independent audit.*
