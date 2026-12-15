---
name: mobile-authenticator
description: Stage 2 of the TwoFactorToken flow - the standalone mobile authenticator app that holds the device key and signs enroll, secureTransfer and role-change payloads as EIP-712 digests, never pays gas, shows recovery state, and ships through store test builds. Covers the device-key rules, the signed message layouts the app must share with the contract, the shared signing core and ports, and the Stage 2 exit criteria. Use when working on apps/mobile, packages/authenticator-core, ports/, signing vectors, or app release planning.
---

# Mobile authenticator (Stage 2)

Read `tasks.md` in this folder first. The design is `docs/mobile_authenticator_design.md`, the current state is `apps/mobile/README.md`. Load `business-logic` for the signed types and `coding-standards-and-testing` for vectors.

## Device-key rules

- The device key is derived from a 24-word BIP-39 seed (plan #1, decision 3) and stored encrypted under a hardware-bound, biometric-gated wrapping key (`docs/mobile_authenticator_design.md` §1 and §3). Only its address is shared with the wallet and the contract.
- The one sanctioned export is the seed backup: shown once on the device for the user to write down offline, never sent anywhere (design §6). No other flow, debug path or log exports the seed or the key. Never memoize anything that sees them.
- Support at least one hardware-device key path alongside the phone (Stage 2 scope; blocked here, see #15).

## Flows

| Flow | The app signs | Then |
|---|---|---|
| Enroll | `Enroll(account, authenticator, guardian, backup, nonce, deadline)` | Hands the signature to the wallet, which submits `enroll` from the account key |
| Spend | `SecureTransfer(from, to, amount, nonce, deadline)` | Relayer, dApp or wallet submits; the app never pays gas |
| Rotate / disable | `SetAuthenticator` (0 disables 2FA) | As above |
| Set guardian / backup | `SetGuardian` / `SetBackup` | As above |
| Recovery | Nothing (shows state) | Shows the pending recovery and its wait, `recoveryDelay * 2^vetoCount`. A veto is a `cancelRecovery` sent by the wallet key or the backup key, not by the device; the device can instead rotate with `SetAuthenticator` (which also clears the pending recovery) |

Before signing, the app shows the recipient, amount and deadline in full and asks for approval.

## One source for message layouts

The contract's type strings are the spec. `packages/authenticator-core` and every port (`ports/kotlin`, `ports/swift`, `ports/rust`) must produce byte-identical digests for the shared vectors. A layout change is a breaking release and changes the contract, the core, every port and the vectors in one plan.

## What this environment cannot do

Native builds, devices, biometrics and store publishing are out of environment (#15). Here: the signing core, the ports that build on Linux, vectors, and the console web app. Store submission is the owner's action.

## Exit criteria

- A user can enroll, spend, disable and recover without ever exporting the device key (tested on real devices).
- App and contract agree on every signed layout (vectors in CI against the deployed testnet contract's domain).

## Keeping tasks.md current

- When the owner gives a new rule, lesson, decision or question for this stage, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
