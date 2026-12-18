# SecureToken

TwoFactorToken is an ERC20 token where every account starts Locked: it can receive tokens but not spend them, and it activates by enrolling a device key whose signature then authorises spending.

> **Research code, not audited, testnet only.** Do not hold real value with this contract.

## Known risks

1. Unaudited code: testnet only until an independent audit (#15).
2. A wallet-key thief acting before the owner enrolls can enroll their own device (#13).
3. A device lost before enrollment leaves the tokens Locked for ever.
4. Contract authenticators (ERC-1271) and EIP-7702 delegation (#7, DF-001).
5. After enrollment the device key alone can spend and change roles, so the account is not two-factor after enrollment (P-008).

## Read more

- [The design, rules and tests](docs/secure-erc20-README.md)
- [Its Limits](docs/secure-erc20-README.md#limits)
- [The path from testnet to an EIP](docs/plans/0002-development-flow.md)
- [How the work is organised](CLAUDE.md)

## Licence

The project's own code and documentation are dedicated to the public domain under CC0 1.0 Universal: see [LICENSE](LICENSE). Third-party code keeps its own licence. This covers OpenZeppelin Contracts (MIT, installed from npm), the copies of it under `tools/deploy/tests/fixtures/sources/openzeppelin/`, and every npm, Cargo and Swift dependency. The cover photo (`assets/hacker-workstation.jpg`, also on the first page of `docs/guide/TwoFactorToken_flow_guide.pdf`) is by Julio Lopez on Unsplash, under the Unsplash licence, and is not covered by CC0 (credit in [docs/secure-erc20-README.md](docs/secure-erc20-README.md#image-credit)).
