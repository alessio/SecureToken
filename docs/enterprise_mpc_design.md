# Enterprise custody: M-of-N verification and MPC (design)

**Status:** design for discussion. The on-chain M-of-N policy is built and tested (`enterprise/`). Threshold ECDSA MPC is **not built**. It needs an audited protocol library and a dedicated security review, and it should not be written from scratch.

## 1. What the enterprise asks for

- No single person or device can move funds.
- Approval thresholds that depend on the amount.
- Cooling-off periods for large transfers and for changes to who controls the account.
- Keys that are never assembled in one place.
- An audit trail that can be checked on chain.

## 2. Two layers, both used

| Layer | What it does | Built? |
|---|---|---|
| Policy (on chain) | M-of-N approvals per amount tier, cooling-off delays, verifier-set changes only with approvals | Yes: `enterprise/src/MultiVerifier.sol` |
| Key protection (per verifier) | Each verifier's key is a phone app, a hardware wallet, or an MPC wallet | Phone app and hardware: design only. MPC: this document |

The policy does not need to know how a verifier protects its key. It only needs each verifier to sign the digest it was given.

## 3. Why the token needs no further change for MPC

A threshold ECDSA signing protocol produces an ordinary secp256k1 ECDSA signature, which the token already accepts from a single device. The token does not need to know that several parties produced it. So an MPC wallet can act as:

- **A single device.** In the 2FA design, the phone is replaced by an MPC wallet whose shares sit on separate servers or HSMs.
- **A verifier in the M-of-N policy.** Each verifier is an MPC wallet, so the policy's M-of-N applies on top of MPC.

Note: FROST (threshold Schnorr) produces Schnorr signatures, not ECDSA. The token cannot verify those without a new verifier, so do not choose FROST for this design without that change.

## 4. Options for threshold ECDSA

| Option | Basis | Notes |
|---|---|---|
| Commercial MPC custody provider | Provider's protocol and key management | Fastest. Adds a third party to the trust base. Check their audits and their key-share recovery model |
| Open-source threshold ECDSA library | Published protocols (for example CGGMP-family or GG-family protocols) | Has had serious implementation attacks published in the last few years. Only use a current, audited implementation |
| Build in-house | None | Not recommended |

## 5. Security requirements for any MPC option

1. **Audited implementation.** Recent, with published reports. Check the protocol version and the reported attacks against it.
2. **Share separation.** Shares on different machines, operators, and networks. No single operator should see two shares.
3. **Presigning and abort.** Signing must be able to abort safely, and the policy must not allow partial signatures to be combined outside the protocol.
4. **Key refresh and share recovery.** A documented procedure to rotate shares without changing the address, and a recovery path if a share operator leaves.
5. **Verifier-set changes.** As in the policy: changing the set needs current approvals and a delay.
6. **Monitoring.** Alerts on any proposal, approval, or switch.

## 6. What this document does not settle

- Which provider or library to use. That is a procurement and risk decision.
- Regulatory custody requirements in each jurisdiction.
- Insurance, key-loss policy, and incident response.
- Whether verifiers should also use devices, to keep a second factor against MPC compromise.

## 7. Recommended next steps

1. Decide between a commercial MPC provider and an audited open-source library.
2. Specify the verifier set and tiers for the enterprise (the numbers in `enterprise/README.md` are examples).
3. Run a testnet deployment of `MultiVerifier` with the chosen verifiers, and run the refusal tests in `enterprise/test/` against it with real keys.
4. Commission an independent review of the policy contract and of the MPC integration before any production value.
