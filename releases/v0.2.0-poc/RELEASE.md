# v0.2.0-poc

> **Research code, not audited, testnet only.** Do not hold real value with this contract.

A proof of concept of the whole flow on Sepolia: a console for MetaMask on a computer, and an authenticator page for a phone. Both are static pages, built for one token.

## Known risks (carried through every stage, `skills/development-flow`)

1. Unaudited code: testnet only until an independent audit (#15).
2. A wallet-key thief acting before the owner enrolls can enroll their own device (#13).
3. A device lost before enrollment leaves the tokens Locked for ever.
4. Contract authenticators (ERC-1271) and EIP-7702 delegation (#7, DF-001).
5. After enrollment the device key alone can spend and change roles, so the account is not two-factor after enrollment (P-008).

- Commit: the merge commit of the pull request that closes #142, tagged by the owner (#143)
- Tag: `v0.2.0-poc`, made by the owner after the smoke test below (#143)
- Stage: a proof of concept beside Stage 2 (`docs/plans/0003-poc-bundle.md`)
- Spec issues: #122, #123, #124, #125, #126, #127, #128, #137, #138, #141, #142, #147, #151

## Changes

- First release of the two pages, in `bundle/`:
  - `bundle/console/`: connects MetaMask, shows the account's state, and offers Enroll, Send, Rotate, Disable, Veto and Execute.
  - `bundle/mobile-poc/`: creates the device key on the phone, shows what a request would do, and signs it after approval.
- The contract is unchanged. It is the one released as `v0.1.0-testnet`, and its files are in `releases/v0.1.0-testnet/artefacts/`.
- The project is CC0-1.0. Each page's `licences/` folder has the repository's `LICENSE` and the MIT licences of the six packages whose code it ships.

## Deployments

| Network | Chain ID | Address | Record |
|---|---|---|---|
| sepolia | 11155111 | `0x2D348C6b6Fbf4c98e18229595761d6c97B97A856` | `deployments/sepolia/TwoFactorToken.json` |

The token is `E202FA Token` (`E202FA`), on [Etherscan](https://sepolia.etherscan.io/address/0x2D348C6b6Fbf4c98e18229595761d6c97B97A856#code). The pages work with this token and network only.

## Release checklist (`skills/best-practice`)

- [x] 1. Node, Foundry and Echidna suites pass (CI run: the checks of the pull request that closes #142; Echidna in the nightly run https://github.com/alessio/SecureToken/actions/runs/52943048454)
- [x] 2. Mutants killed or recorded (the `mutants` job of the same nightly run)
- [x] 3. `echidna_reach_*` reviewed (the `echidna` job of the same nightly run: the three expected results)
- [x] 4. Contract copies match, dependencies pinned (`python3 tools/deps/check_pins.py`, and the `deps` job of the pull request)
- [x] 5. README rules and limits match the code (`apps/mobile-poc/README.md` and the limits below)
- [ ] 6. Independent audit: none. This release is research only (#15)
- [x] 7. Deployment values chosen on purpose: as in `releases/v0.1.0-testnet/RELEASE.md`
- [x] 8. Source verified on the explorer; address and constructor arguments recorded: as in `releases/v0.1.0-testnet/RELEASE.md`

## Known limits

**The device key**

- It is in the browser's storage, not in a hardware keystore, and it has no backup.
- **Safari deletes a site's stored data after 7 days of Safari use without a visit, unless the page was added to the home screen** ([WebKit](https://webkit.org/tracking-prevention/); not tested here). That loses the device key. Add the page to the home screen before you create the key, and set a guardian when you enroll.
- The phone page stays unlocked until you click Lock, reload the page or close the tab (#135).

**Scanning**

- Safari on iPhone cannot scan here. Copy and paste the texts instead.
- A scan that reads nothing goes on without a message. Stop it and paste (#135).

**The console**

- After an action it can wait about 25 seconds for the wallet to see the new block. The buttons are disabled until then.
- After an error from the wallet, the transaction may still go out, and MetaMask can list it as failed even then. Do what the console's message says before you send again (#137).
- "Send failed" can be wrong if two payments to the same recipient are mined in the same block. Check the wallet's activity before you send again (#137).
- Execute is refused if the pending device was replaced, but the contract call itself names no device. A transaction that stays open in the wallet for 2 days or more could install a replacement (#158).

## Check the bundle

`bundle/SHA256SUMS` covers every other file in `bundle/`. From the repository root:

```sh
(cd releases/v0.2.0-poc/bundle && sha256sum --check --strict SHA256SUMS)
```

On macOS:

```sh
(cd releases/v0.2.0-poc/bundle && shasum -a 256 -c SHA256SUMS)
```

To rebuild it, use this release's commit and the Node version in `.nvmrc`. The output folder must be missing or empty, and `diff` must print nothing:

```sh
npm ci
node scripts/build-poc-bundle.mjs --record deployments/sepolia/TwoFactorToken.json --out artefacts/poc-bundle
diff -r artefacts/poc-bundle releases/v0.2.0-poc/bundle
```

## Smoke test (owner only)

**Every step here is the owner's (#143). A thread never hosts the pages, signs, sends a transaction, makes the tag or handles a key.** This is the first test with the real MetaMask and a real phone on Sepolia. `docs/smoke-testing.md` explains the setup in more detail.

### Before you start

1. Make two **new** MetaMask accounts, the owner and the guardian. Get 0.01 Sepolia ETH for the owner and 0.005 for the guardian. Never import the deployer's key or the walkthrough phrase.
2. In a clone at this release's commit, check the bundle as above.
3. Serve the console on your computer. Use the ports given here, not those of `docs/smoke-testing.md`. On an address that you used before, MetaMask connects without asking, and the browser can run the old files from its cache.

   ```sh
   python3 -m http.server 8086 --bind 127.0.0.1 --directory releases/v0.2.0-poc/bundle/console
   ```

4. Serve the phone page in one of these ways. It needs HTTPS, or `localhost` on the phone itself.
   - **Android with a USB cable.** Nothing is published. Run both commands, the second in another terminal, then open `http://localhost:8087/` in Chrome on the phone:

     ```sh
     adb reverse tcp:8087 tcp:8087
     ```

     ```sh
     python3 -m http.server 8087 --bind 127.0.0.1 --directory releases/v0.2.0-poc/bundle/mobile-poc
     ```

   - **A static host with HTTPS.** It works on any phone, and the page is public. Give it an origin that serves nothing else, because any other page on the same origin can read its storage. All GitHub Pages projects of one account share an origin, unless they have their own domain.
   - **A temporary HTTPS tunnel** to your computer. The tunnel's provider could change the page, and a new address means a new, empty key store.
5. Select the owner account in MetaMask, then open `http://localhost:8086/`.

### Steps

After each action, wait for the buttons to come back. If the console says "sent, not yet confirmed", look at the wallet's activity before you try again. If it says that the transaction may still go out, do what that message says instead: MetaMask can list a transaction as failed although it went through (#158).

| # | Do | Expect |
|---|---|---|
| 1 | Set MetaMask to another network, then click **Connect wallet**. Tick both accounts in MetaMask's prompt | It asks to switch to Sepolia, then shows the account as Locked. One click is enough: report it if you needed two |
| 2 | On the phone, enter a passphrase of 10 characters or more twice, then click **Create key**. iPhone: first add the page to the home screen, and use it only from there | The device address and its QR code |
| 3 | In the console, enter the device address and the guardian, then click **Enroll with phone**. Move the request to the phone, compare the lines on both screens, approve, move the response back, and confirm in MetaMask | MetaMask shows Sepolia and the token's address. The state becomes Enrolled |
| 4 | Send `0` tokens to any address with **Send with phone** | "Send done"; the nonce goes up by 1 |
| 5 | Start a Send and reject it on the phone, then click **Cancel** in the console | No response, no transaction |
| 6 | Start a Send, approve it on the phone, then reject it in MetaMask | "rejected in the wallet"; the nonce does not change |
| 7 | Start a Send, then change to the other account in MetaMask while the phone request is open | The request closes, and the console asks you to connect again. Change back and connect |
| 8 | From the guardian account, call `proposeRecovery(account, newDevice)` on the token's Etherscan page (**Contract**, **Write Contract**), with the owner account and an unused address. Change back to the owner account and click **Connect wallet** | Recovering, with that device. Veto is enabled and Execute is not |
| 9 | Click **Veto with wallet** | Enrolled again, 2 vetoes left |
| 10 | Click **Disable with phone** and approve it as in step 3 | Locked |

Execute is left out, because it needs a wait of at least 2 days. The Stage 1 walkthrough covers it on Sepolia, and `poc-e2e` covers it in a browser on a local chain.

### Afterwards

1. Report on #143: the phone, browser and MetaMask versions, how you served the phone page, pass or fail for each step, the transaction hashes, and whether the camera worked in each direction in steps 3 and 4. Never post a screenshot that shows a key, a recovery phrase, a passphrase or an RPC URL.
2. On the phone, click **Done** if a response is still on the screen, then **Lock**, then **Delete stored key**. Stop both servers with Ctrl-C. If you used a USB cable, also run `adb reverse --remove tcp:8087`. Take the phone page down, or say on #143 that it stays up.
3. If the steps pass, or you accept the failures on #143, tag this release's commit:

   ```sh
   git tag -a v0.2.0-poc <commit> -m "v0.2.0-poc"
   git push origin v0.2.0-poc
   ```
