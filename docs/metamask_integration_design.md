# MetaMask integration design (outline for discussion)

**Status:** outline design for discussion. Not implemented, not audited.
**Scope:** how a MetaMask user enrolls, sends, disables, and recovers a TwoFactorToken (v5) account using a browser-extension wallet, with a second factor that MetaMask does not hold.

---

## 1. Summary

MetaMask holds the account's **wallet key** (factor 1). It submits `enroll`, `disable`, and any `secureTransfer` transaction, and pays gas. The **device key** (factor 2) must live somewhere MetaMask cannot sign with on its own: a hardware wallet connected to MetaMask, or a phone that approves requests over WalletConnect. The dapp (a "2FA console" web page) talks to MetaMask through the standard EIP-1193 provider and never holds a key.

The design rests on one constraint: **the device key must be a secp256k1 externally owned account.** The contract verifies signatures with ECDSA `recover` only, so a passkey (P-256) or a smart-contract wallet cannot be the device without a contract change.

## 2. Why the device must not be a second account inside MetaMask

If the device key is a software account in the same MetaMask profile, one compromised browser profile holds both factors. The second factor adds nothing against malware or a stolen unlocked browser. Acceptable device choices, in order of strength:

| Device | How it connects | Second factor holds against a compromised browser? | Notes |
|---|---|---|---|
| Hardware wallet (Ledger, Trezor) added as a MetaMask account | USB or Bluetooth, MetaMask asks the device to sign | Yes, if the device shows what it signs | Requires clear-signing of EIP-712 fields; otherwise the user is signing a hash |
| Phone wallet via WalletConnect | Phone approves each request | Yes | Phone is a separate device; pairing must be checked |
| Software account in MetaMask | Same profile | No | Acceptable only for testing |
| Companion browser extension | Same browser | No, same browser trust boundary | Not recommended |

**Recommendation:** a hardware wallet with clear-signing, or a phone wallet over WalletConnect.

## 3. Components

- **MetaMask (wallet key, factor 1).** Signs `enroll`, `disable`, and transaction requests. Holds the account address that owns the balance.
- **Device (factor 2).** Signs EIP-712 messages only: `Enroll`, `SecureTransfer`, `SetAuthenticator`, `SetGuardian`, `SetBackup`. Holds no tokens and submits nothing.
- **2FA console (dapp).** A static web page served from a pinned origin. It reads contract state, builds the typed data, asks the right account to sign, and submits transactions. It cannot move funds on its own.
- **TwoFactorToken contract.** Enforces every rule. The console is untrusted for security; it is a convenience layer.
- **Guardian (multisig, e.g. a Safe).** Proposes recovery from its own interface. The console can show the state, but the guardian does not sign through MetaMask in this design.

## 4. Provider discovery and connection

1. Detect providers with **EIP-6963** (multi-provider discovery), not `window.ethereum`. This avoids a second wallet extension hijacking the injected provider.
2. Select the provider whose `info.rdns` is MetaMask's. Show the user which wallet was selected.
3. Put the wallet on the deployment chain first, then ask for the account. Check `eth_chainId`. If it differs, call `wallet_switchEthereumChain` (after `wallet_addEthereumChain` if the wallet does not know the chain), and stop if the user refuses. Then call `eth_requestAccounts`. MetaMask permits an account per chain, and adding a chain does not permit it: with the account asked for first, the page looks connected but its first transaction is refused with code 4100. If the page had to add the chain, or a transaction was refused with 4100, call `wallet_requestPermissions` for `eth_accounts` before `eth_requestAccounts`, and name the chain in it (`endowment:permitted-chains`). Then check the chain again: when the permission leaves out the site's chain, MetaMask changes network. MetaMask reports a switch (`chainChanged`) shortly after it answers, so ignore an event for the site's own chain.
4. For the device, ask the user to connect it: a hardware account already added to MetaMask, or a WalletConnect session to a phone. Read its address and confirm it with the user.
5. Pin the contract address and chain ID in the console build. Do not accept them from a URL parameter.

## 5. Flows

### 5.1 Enrollment (Locked to Enrolled)

Two signatures, two signers, one contract call.

1. The console reads `authenticatorOf(account)`. If not zero, the account is already enrolled.
2. The console reads `nonces(account)` and builds the `Enroll` typed data with fields: account, authenticator (device address), guardian, backup, nonce, deadline.
3. The device signs the typed data (`eth_signTypedData_v4`). The user confirms the fields on the device.
4. The console builds `enroll(authenticator, guardian, backup, nonce, deadline, deviceSig)` and sends it from the wallet account (`eth_sendTransaction`). MetaMask shows the transaction; the user confirms it.
5. The console reads back `authenticatorOf`, `guardianOf`, `backupOf`, and `nonces` to confirm the result.

Ordering matters: the device signature must be created **before** the transaction, because the signature is part of the call. If the transaction fails, the signature is simply not used; no state changes.

### 5.2 Sending from an enrolled account

1. The console reads `nonces(from)`, builds the `SecureTransfer` payload (from, to, amount, nonce, deadline), and shows the payload to the user in plain text from its own copy of the values.
2. The device signs the typed data. The user checks recipient and amount on the device.
3. The console submits `secureTransfer(from, to, amount, nonce, deadline, sig)`. Submission can come from the wallet account (which pays gas) or any other account. The signature is the authorization, not the submitter.
4. The console waits for the receipt and re-reads balances.

A relayer or a second browser holding the signed payload can submit it, which allows offline signing and a gas-sponsor model.

### 5.3 Disabling 2FA (Enrolled to Locked)

The device signs `SetAuthenticator(account, 0, nonce, deadline)`. The console submits it. Guardian and backup stay set; the account is Locked. Warn the user that spending stops until re-enrollment.

### 5.4 Replacing a working device (rotation)

The current device signs `SetAuthenticator(account, newDevice, nonce, deadline)`. The new device's address is checked against the collision rules before signing. The wallet key cannot rotate the device alone.

### 5.5 Recovering a lost device

1. The guardian (a multisig) proposes recovery with `proposeRecovery(account, newDevice)`. This happens outside the console's normal flow; the console displays the pending state and the `executeAfter` time.
2. The owner sees `RecoveryProposed` events. The console shows a prominent alert and a **Veto** button. Veto calls `cancelRecovery` from the wallet account (at most 3 times per cycle). The backup key vetoes from its own account.
3. After the wait, anyone can call `executeRecovery`. The console offers the button and reads back the new device.

## 6. Sequence (enrollment and send)

```mermaid
sequenceDiagram
    participant U as User
    participant M as MetaMask (wallet key)
    participant D as Device (factor 2)
    participant C as 2FA console (dapp)
    participant T as TwoFactorToken

    U->>C: Open console (pinned origin)
    C->>M: EIP-6963 discovery
    C->>M: eth_chainId, and wallet_switchEthereumChain if it differs
    C->>M: eth_requestAccounts
    C->>T: authenticatorOf(account), nonces(account)
    Note over C,D: Enrollment
    C->>D: eth_signTypedData_v4 Enroll(account, device, guardian, backup, nonce, deadline)
    D-->>U: shows fields, user confirms on device
    D-->>C: deviceSig
    C->>M: eth_sendTransaction enroll(...)
    M-->>U: confirm transaction
    M->>T: enroll(authenticator, guardian, backup, nonce, deadline, deviceSig)
    T-->>C: Enrolled (read back)
    Note over C,D: Later: send 40 tokens
    C->>T: nonces(account)
    C->>D: eth_signTypedData_v4 SecureTransfer(from, to, 40, nonce, deadline)
    D-->>U: shows recipient and amount, user confirms on device
    D-->>C: sig
    C->>M: eth_sendTransaction secureTransfer(...)
    M->>T: secureTransfer(from, to, 40, nonce, deadline, sig)
    T-->>C: balances updated (read back)
```

## 7. Security requirements

1. **Never sign generic typed data.** The device and the console must only ever sign the five typed-data types in this design. Check the `domain` (name, version, chainId, verifyingContract) equals the pinned values before requesting a signature.
2. **Display from the chain, not from the dapp.** Recipient and amount shown to the user come from the console's own copy of the payload, which the device then confirms. The console must not show a summary that differs from the bytes it asks the device to sign.
3. **Clear-signing.** A device that cannot show EIP-712 fields is blind-signing a hash. Do not accept that as a second factor for spending. Use it only if the console refuses to sign unless the device confirms the fields.
4. **Phishing resistance.** The console is served from one pinned origin with HTTPS, and it is the only place that builds these payloads. Warn users that MetaMask's transaction screen is not the same as the device confirmation.
5. **No secrets in the console.** It holds no keys, no seed phrases, no device tokens. Session data (WalletConnect pairing) is not a key.
6. **Replay and freshness.** Nonce and deadline are enforced on chain. The console should keep deadlines short (minutes, not days) for transfers.
7. **Chain and contract pinning.** Chain ID and contract address are compiled into the console. A mismatch stops the flow.

## 8. Failure and edge cases

| Situation | Behaviour |
|---|---|
| MetaMask not installed | Show install guidance; no fallback provider |
| Two wallets installed | Use EIP-6963 `rdns`; show the selected wallet |
| Wrong chain | Request switch; refuse to continue if declined |
| MetaMask refuses a transaction with code 4100 | Tell the user to connect again; ask for the permission again on that connect (section 4, step 3) |
| Device disconnected mid-flow | Abort; no transaction is sent; nonce is unchanged |
| User rejects transaction in MetaMask | Abort; device signature is discarded; nothing on chain changed |
| Transaction fails (for example nonce moved) | Re-read nonce, rebuild, ask device to sign again |
| Device signature used after nonce change | Contract rejects it (BadNonce); the console must not retry the old signature |
| Lost device | Guardian recovery (section 5.5); tokens stay Locked if no enrolled device and no guardian exists |
| Lost MetaMask seed phrase | The wallet key is lost; the balance is lost unless the account has another way to sign. Back up the seed phrase |

## 9. What MetaMask does not provide (and what to build)

- **No native 2FA.** MetaMask has no concept of a second signer for one account. The console and the device do the work.
- **No passkey signing.** Passkeys sign P-256, not secp256k1. Supporting them needs a contract change (for example an ERC-1271 or P-256 verifier path) and is out of scope here.
- **Smart-contract wallets as device.** Not supported by the current contract (no ERC-1271 path).
- **Guardian through MetaMask.** Not included. The guardian uses its own multisig interface.

## 10. Open questions for discussion

1. Should the console be a plain web app, or packaged as a MetaMask Snap so that it runs inside the wallet? A Snap keeps the UI in the wallet, but the device still signs outside it.
2. Which hardware wallets clear-sign EIP-712 for this typed-data shape? This must be checked per device before it is recommended.
3. Should the console offer offline signing and relayer submission in v1, or only online flows?
4. Who runs the guardian multisig, and how is its recovery UI integrated?
5. What default deadline and recovery delay should the console show?

## 11. Next steps if approved

1. Prototype the console against a local chain (ganache or anvil) with MetaMask and a hardware wallet simulator.
2. Confirm clear-signing behaviour on two target devices.
3. Add console end-to-end tests for each flow in section 5, including the failure cases in section 8.
4. Security review of the console before any public release.

---

*This document is an outline design for discussion. The contract and the console have not been audited. Do not use this design to hold real value without an independent audit.*
