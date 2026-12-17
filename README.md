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
