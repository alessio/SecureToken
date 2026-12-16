# TwoFactorToken: Development Flow

A four-stage workflow for taking TwoFactorToken from research code to an Ethereum standard proposal. TwoFactorToken is an ERC20 where spending requires a second factor: a device signature over the recipient, amount, nonce, and deadline. Plain transfers are disabled, receiving is open to all, and a guardian can recover a lost device after a delay.

```mermaid
flowchart TD
  start(["TwoFactorToken research design"]) --> contract["Stage 1: Build and deploy the smart contract on testnet"]
  contract --> app["Stage 2: Build and deploy the independent mobile app"]
  app --> feedback["Stage 3: Get community feedback"]
  feedback --> decision{"Feedback supports the design?"}
  decision -- "Yes" --> eip["Stage 4: Submit an EIP proposal"]
  decision -- "No: iterate" --> contract
  eip --> done(["Standardization track"])
```

## Stage 1: Build and deploy the smart contract on testnet

**Goal.** Turn the outlined design into a working contract and prove the flows end to end on a public testnet.

**Scope.**

- Implement the ERC20 core with `transfer` and `transferFrom` always reverting, and `secureTransfer` as the only spend path.
- Implement `enroll`, `setAuthenticator` (rotate or disable with 0), `setGuardian`, and `setBackup`, each requiring the current device signature.
- Implement guardian recovery: `proposeRecovery`, `cancelRecovery` (wallet key, max 3 vetoes per cycle; backup key, unlimited), `executeRecovery` after a delay that doubles with each owner veto, capped at 8 times the base.
- Enforce the signature checks: EIP-712 digest, per-address nonce, deadline, recovery to the enrolled device, rejection of high-s signatures.

**Testnet deployment.**

- Deploy to Sepolia (or Holesky) with a recovery delay of at least 2 days.
- Publish verified source on Etherscan and a reference testnet address.
- Script the walkthrough from the flow guide: Bob sends to Locked Alice, Alice enrolls with a device signature, Alice sends to unenrolled Clare, Clare enrolls later and her whole balance becomes spendable.

**Exit criteria.**

- All state transitions (Locked, Enrolled, Recovering) covered by tests on testnet.
- Replay, deadline, and collision cases revert as designed.
- Clear in-repo notice: research code, not audited, testnet only.

## Stage 2: Build and deploy the independent app (mobile)

**Goal.** Ship the second factor as a standalone mobile app that holds the device key and signs actions, so the token works with ordinary wallets.

**Scope.**

- Generate and store the device key on-device only; share only its address, as the design requires.
- Enroll flow: pair with the user's wallet address, sign the enrollment message (account, authenticator, guardian, backup, nonce, deadline), and hand the payload to the wallet key transaction.
- Signing flows: sign `secureTransfer` payloads and role changes as EIP-712 digests; display recipient, amount, and deadline for approval.
- Submission: send signed payloads to a relayer, a dApp, or back to the wallet. The app never pays gas.
- Recovery UX: show pending recoveries and the current wait (base delay times 2 to the power of vetoes), and let the device veto or rotate.

**Deployment.**

- Publish to the Apple App Store and Google Play as a test build first, then general release.
- Support at least one hardware-device key path alongside the phone.

**Exit criteria.**

- A user can enroll, spend, disable, and recover without ever exporting the device key.
- The app and contract agree on the exact signed message layouts.

## Stage 3: Get community feedback

**Goal.** Stress the design in public before standardizing it, especially on the known limits.

**Channels.**

- Ethereum Magicians thread with the flow guide and testnet addresses.
- Testnet demo for wallet and security researchers.
- Targeted review from multisig and recovery-focused teams.

**Questions to answer.**

- Is the 2-day minimum recovery delay with doubling vetoes the right default?
- How should custodial exchange addresses be handled, given they stay Locked until operators enroll?
- Is there a safe rescue path for a device lost before enrollment, or should permanent lock be accepted?
- Should an ERC-1271 path exist so a contract wallet can be the authenticator?

**Exit criteria.** A written summary of feedback, accepted changes applied to the contract and app, and rejected points documented with reasons.

## Stage 4: Submit an EIP proposal

**Goal.** Formalize the design as an EIP so the signed-transfer and 2FA enrollment pattern can be standardized across tokens.

**Steps.**

1. Draft an EIP (Standards Track, ERC) separating the must-have core (disabled plain transfers, device-signed `secureTransfer`, enrollment state) from optional roles (backup key, guardian recovery).
2. Reference the reference implementation, testnet deployments, test suites, and the community feedback summary.
3. Submit as a pull request to ethereum/EIPs, post the Ethereum Magicians link, and present the draft at an EIP editors' review.
4. Iterate through Draft, Review, and Last Call, incorporating editor and community input.

**Exit criteria.** The EIP has a reference implementation, a security considerations section covering the unenrolled-enrollment theft window and lock-in limits, and moves through the review process.

## Risks carried through every stage

- The code is unaudited: nothing here should hold real value without an independent security audit.
- A wallet-key thief acting before the owner enrolls can enroll their own device; the app should push enrollment right after first receipt.
- A device lost before enrollment means tokens stay Locked permanently under the current design.
- The authenticator must be an ordinary key unless an ERC-1271 path is added.