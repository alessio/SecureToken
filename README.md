<!-- SPDX-License-Identifier: CC0-1.0 -->

> **Research code, not audited, testnet only.** Do not hold real value with this contract.

<p align="center">
  <img src="assets/securetoken-logo.svg" alt="SecureToken — wallet and device verification shield" width="180">
</p>

<h1 align="center">SecureToken</h1>

<p align="center">
  <strong>ERC-20 transfers protected by a second, device-held signing key.</strong><br>
  A research implementation of account enrollment, device-authorised transfers, and delayed guardian recovery.
</p>

<p align="center">
  <a href="docs/secure-erc20-README.md">Design &amp; tests</a> ·
  <a href="docs/metamask_integration_design.md">Wallet integration</a> ·
  <a href="docs/guide/twofactortoken-flow.md">Development roadmap</a>
</p>

> [!WARNING]
> **Research code — unaudited, testnet only.** Do not use this implementation to hold or transfer real value. The contracts and supporting applications require independent security review before production use.

## What it is

SecureToken explores an ERC-20 model in which **receiving is open but spending is locked until the account enrolls a separate authenticator**. Enrollment is authorised by two keys: the account's wallet key submits the transaction, while a device-held key signs the EIP-712 enrollment message.

After enrollment, ordinary `transfer` and `transferFrom` are disabled. The account can spend only through `secureTransfer`, authorised by the enrolled device key. A guardian can propose a replacement device if the current one is lost; recovery is delayed and can be vetoed by the owner's wallet key or backup key.

The contract enforces the rules. The browser console is a convenience layer and is not a trusted security boundary.

## How it works

| Account state | Receive tokens | Spend tokens | Recovery |
|---|---:|---:|---|
| **Locked** (default) | Yes | No | Not available before enrollment |
| **Enrolled** | Yes | Device-signed `secureTransfer` only | Guardian can propose a replacement device |
| **Recovering** | Yes | Existing device remains authoritative until recovery executes | Delayed execution; wallet-key veto is bounded, backup veto is not |

### Enrollment and spending

1. A wallet submits `enroll` for its account.
2. The new authenticator signs the same enrollment roles using EIP-712.
3. The contract verifies both the submitting wallet and the device signature, then records the authenticator, optional guardian, and optional backup.
4. To spend, the device signs the recipient, amount, nonce, and deadline. Anyone may submit that signed payload through `secureTransfer`; the contract checks the signature and replay protections.

### Recovery

A configured guardian proposes a replacement authenticator. The waiting period starts at the deployment's `recoveryDelay` and doubles after each wallet-key veto, up to eight times the base delay. The wallet key may veto at most three times per recovery cycle; the backup key may veto without a limit.

## Security model and known limits

- **Separate signing authority:** the wallet key controls the account and submits transactions; the authenticator key approves the typed action. The authenticator is not a second wallet holding the token balance.
- **Typed, replay-protected authorisation:** EIP-712 messages bind actions to their fields; per-account nonces and deadlines prevent stale or replayed signatures.
- **No plain ERC-20 spending:** `transfer` and `transferFrom` revert for all accounts, including enrolled ones.
- **Enrollment race:** someone who steals the wallet key before enrollment can enroll their own device and recovery roles. Enroll promptly after receiving tokens.
- **Pre-enrollment device loss:** an account that loses access before enrolling remains Locked; the current design has no issuer rescue path.
- **Device authority after enrollment:** the enrolled device key authorises spending and role changes. This is not a claim that two independent keys must approve every later transfer.
- **Unaudited:** passing tests does not establish that the design or implementation is secure.

Read the full [design, rules, tests, and limitations](docs/secure-erc20-README.md), including its [Limits](docs/secure-erc20-README.md#limits), before experimenting. The security review scope and integration notes are maintained under [docs/](docs/).

## Known risks

1. Unaudited code: testnet only until an independent audit (#15).
2. A wallet-key thief acting before the owner enrolls can enroll their own device (#13).
3. A device lost before enrollment leaves the tokens Locked for ever.
4. Contract authenticators (ERC-1271) and EIP-7702 delegation (#7, DF-001).
5. After enrollment the device key alone can spend and change roles, so the account is not two-factor after enrollment (P-008).

## Repository map

| Path | Purpose |
|---|---|
| `contracts/src/TwoFactorToken.sol` | Main Solidity token contract |
| `contracts/` | Foundry tests, invariants, Echidna harness, and mutation runner |
| `packages/authenticator-core/` | Reference EIP-712 signing core and shared test vectors |
| `packages/e2e-js/` | Node-based end-to-end tests and model fuzzer |
| `apps/console/` | Browser console for wallet and device flows |
| `apps/mobile/` | Android and iOS key-vault platform files |
| `enterprise/` | M-of-N verification policy extension |
| `migration/` | Legacy ERC-20 migration contracts |
| `ports/` | Rust, Kotlin, and Swift signing-core ports |
| `diagrams/` | Architecture, lifecycle, enrollment, transfer, and recovery diagrams |
| `docs/` | Design decisions, guides, security notes, and project status |

## Development

The repository uses npm workspaces. Install the pinned JavaScript dependencies from the repository root:

```bash
npm ci
```

### Solidity contracts (Foundry)

Install Foundry (`https://getfoundry.sh/`), then:

```bash
cd contracts
forge build
forge test
```

The Foundry projects pin Solidity 0.8.24 and use OpenZeppelin Contracts 5.0.2 from the root npm installation.

### JavaScript end-to-end tests

```bash
cd packages/e2e-js
npm test
```

The test suite starts its own local anvil chain, so Foundry's `anvil` must be on `PATH`, at the version [tools/test-chain/README.md](tools/test-chain/README.md#install-foundry-locally) gives. See the [full testing guide](docs/secure-erc20-README.md#running-the-tests) for fuzzing, invariant, and Echidna commands.

### Browser console

See [apps/console/README.md](apps/console/README.md) for setup, the local-chain walkthrough, and the console's security boundaries.

## Project status

This is an experimental reference implementation, not a production-ready wallet, token, or audited security product. The broader development plan moves from testnet validation and an independent mobile authenticator toward community review and a possible Ethereum standard proposal. See the [development flow](docs/guide/twofactortoken-flow.md).

## Licence

The project's own code and documentation are dedicated to the public domain under CC0 1.0 Universal: see [LICENSE](LICENSE). Third-party code keeps its own licence. This covers OpenZeppelin Contracts (MIT, installed from npm), the copies of it under `tools/deploy/tests/fixtures/sources/openzeppelin/`, and every npm, Cargo and Swift dependency. The cover photo (`assets/hacker-workstation.jpg`, also on the first page of `docs/guide/TwoFactorToken_flow_guide.pdf`) is by Julio Lopez on Unsplash, under the Unsplash licence, and is not covered by CC0 (credit in [docs/secure-erc20-README.md](docs/secure-erc20-README.md#image-credit)).
