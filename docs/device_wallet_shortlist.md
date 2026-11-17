# Device wallet shortlist: hardware and phone wallets for the second factor

**Status:** shortlist for discussion and testing. Not verified on devices. Not audited.
**Purpose:** candidates for the device key (factor 2) for TwoFactorToken (v5). Each candidate must pass the test matrix in section 5 before it is recommended.

---

## 1. What a device must do

The contract accepts a spend only when `ecrecover` of an EIP-712 signature returns the enrolled device address. A candidate therefore needs all of the following:

1. **secp256k1 externally owned account.** Passkeys and smart-contract wallets fail this, because the contract has no ERC-1271 path.
2. **EIP-712 structured signing** (`eth_signTypedData_v4`) for the five typed-data types: `Enroll`, `SecureTransfer`, `SetAuthenticator`, `SetGuardian`, `SetBackup`.
3. **Shows what it signs.** Clear-signing of the typed-data fields. Blind signing of a hash does not count as a second factor for spending.
4. **Key stays on the device**, and the device is separate from the browser or the phone that runs the console.

## 2. Hardware wallets

| Candidate | Connection | Typed-data signing | Clear-signing status | Notes |
|---|---|---|---|---|
| **Ledger** (Nano X, Flex, and other current models) | USB; Bluetooth on Nano X and Flex | Yes, `signTypedData` through the Device Management Kit (DMK) | Partial coverage reported; full clear-signing needs an origin token from Ledger | LedgerJS (`hw-app-eth`) is deprecated from September 2026. New integrations must use DMK |
| **Trezor** (models on firmware 2.9.1 or later) | USB; desktop-oriented | Yes, full EIP-712 typed data through `base/usbwallet` v0.1.1 and later | Reported to show every typed-data field and ask the user to confirm the message hash | Firmware 2.9.1+ is the minimum reported. Confirm the model list before recommending |

**Known gap:** a hardware wallet connected through MetaMask may only receive `personal_sign` requests. One MetaMask document says Ledger and Trezor "only support signing data using personal_sign." If this holds, the device **cannot be used through MetaMask** for the typed data this design needs, and the device must be connected directly to the console instead. This needs testing before any recommendation (test T-3 in section 5).

**Other candidates considered and not shortlisted:**
- **Tangem-style cards.** No screen to verify a transaction, which removes most of the benefit for typed-data signing.

## 3. Phone wallets

| Candidate | Connection | Typed-data signing | Notes |
|---|---|---|---|
| **MetaMask Mobile** | WalletConnect v2 | `eth_signTypedData_v4` supported | An earlier WalletConnect bug sent `eth_signTypedData` without a version, and MetaMask defaulted to v3, which fails on array fields. Send the explicit v4 method name and test with an array field |
| **Coinbase Wallet** | WalletConnect v2, Mobile Wallet Protocol | Expected, not yet tested | Non-custodial, no KYC to set up. Test before use |
| **Rainbow** | WalletConnect v2 | Expected, not yet tested | Earlier WalletConnect issues were resolved in later releases. Test the version in use |
| **Trust Wallet** | WalletConnect v2 | Expected, not yet tested | Open source. Reported to default to v4 for typed data in one WalletConnect issue, which should be re-verified |

**Any WalletConnect v2 compatible wallet** can connect, but only the wallets above are shortlisted, because each needs the typed-data test before it is listed.

## 4. Recommended shortlist (for testing, not final)

1. **Primary: Ledger via DMK, with clear-signing.** Confirm the origin token route and clear-signing coverage for the five typed-data types before recommending.
2. **Second: Trezor on firmware 2.9.1+.** Confirm model list and that the device shows the typed-data fields.
3. **Phone: MetaMask Mobile over WalletConnect v2**, with an explicit v4 method and an array field in the test payload.
4. **Phone alternates: Coinbase Wallet, Rainbow, Trust Wallet**, after the matrix passes.

Hardware wallets are the stronger option. A phone wallet is a separate device, which is what makes it a second factor, but its clear-signing display must be checked before it is recommended.

## 5. Test matrix (must pass before listing)

| ID | Test | Pass condition |
|---|---|---|
| T-1 | `eth_signTypedData_v4` for each of the five types, with array fields | Signature recovers to the device address on chain |
| T-2 | Display check | Device or wallet screen shows recipient and amount (not only a hash) |
| T-3 | Connect the device through MetaMask | Confirm whether typed-data signing is available. If not, record it as "direct connection only" |
| T-4 | Replay and tamper | A signature with a changed amount or recipient is rejected by the contract |
| T-5 | Rejection path | Rejecting on the device aborts the flow; no transaction is sent |
| T-6 | Disconnect mid-flow | The flow aborts; the nonce is unchanged |
| T-7 | Firmware and app version | Record the version tested; re-run after updates |

## 6. Open questions

1. Does MetaMask route typed-data signing to Ledger and Trezor, or only `personal_sign`? (T-3)
2. Which Ledger and Trezor models clear-sign these five types, on which firmware and app versions?
3. Does the origin token cost or approval process block a small project?
4. Should the console require a specific device list, or accept any device that passes the matrix?

---

*Outline for discussion. Device behaviour changes with firmware and app updates, so every entry here must be verified on the device and version actually used. The contract and console have not been audited.*
