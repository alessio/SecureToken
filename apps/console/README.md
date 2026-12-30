# 2FA console: working browser app

**Research code, not audited, testnet only.**

A web app for a MetaMask user to enroll, send from, change the device of, and disable 2FA on a TwoFactorToken account, and to veto or execute a recovery. MetaMask sends the wallet key's transactions. The phone holds the device key and signs over QR codes. The console never holds a key.

## Quick start (local test chain)

The local chain is `anvil`, so Foundry must be installed with `anvil` on `PATH`, at the version `.github/workflows/ci.yml` pins (`tools/test-chain/README.md` says how to install it). `npm run dev`, `npm test` and `npm run e2e` all need it.

```bash
npm install
npm run web:build     # copies the browser dependencies into web/vendor
npm run dev           # starts a local chain (127.0.0.1:8545), deploys the token, serves the site on :8080
```

`npm run dev` prints the token address, the owner address, and a **public test key** for the owner. Then open:

- Console: `http://localhost:8080/?testwallet=1`
- Phone: `http://localhost:8080/phone.html`

`?testwallet=1` loads a **test wallet**, which is not MetaMask. It loads only when the site is built for a local chain (id 1337 or 31337). Without the flag, the console uses MetaMask, found through EIP-6963 (`io.metamask`), and no other wallet.

### Using the console

1. **Connect wallet.** In the test wallet, the connected account is the token owner. The console switches the wallet to the site's chain, asks for the account, then checks that the token is there. If the check fails, no flow can start. The page then shows the account's state: status, device, guardian, backup, nonce, vetoes left, and any pending recovery. It refreshes after each flow and with *Refresh state*.
2. Copy the **phone device address** from the phone page into the console's *Phone device address* field.
3. **Enroll.** Enter an optional guardian and backup, click *Enroll with phone*. The console shows the lines to check and a QR code. On the phone page, paste the request (or the request text copied from the console), click *Read request*, check the lines, click *Approve*. Copy the response into the console and click *Use this response*, or click *Scan response* to read the phone's QR code with the camera.
4. **Send.** Enter a recipient and an amount (up to 18 decimal places), then repeat the phone steps.
5. **Rotate.** Enter the new phone's device address, then repeat the phone steps with the **current** phone. Check the address twice: if it is wrong and the account has no guardian, its tokens are locked for good. After it, put the new address in *Phone device address*.
6. **Disable.** Repeat the phone steps. The account returns to Locked.
7. **Veto** or **Execute** a recovery that the guardian proposed. The wallet alone sends these; the phone is not asked. The wallet key has 3 vetoes per cycle. *Execute* is available once the last block has reached the recovery's time. It refuses if the pending device is no longer the one the page shows. Proposing a recovery is the guardian's action and is not in this app.

Every phone flow checks the phone's response before the wallet sends a transaction. A response signed by a different key, or for a different amount, is refused and nothing is sent. So is a signature in a form that the token does not take. Every flow also checks, just before sending, that the wallet is still on the same chain and still shares the same account. It names the chain in the transaction too, but MetaMask may ignore that, so check the network it shows before you confirm.

After sending, the console waits up to 5 minutes for the transaction to be mined. If it is not mined by then, or if the wallet's answers cannot be read (this takes at most 10 seconds), the console says that the transaction was *sent, not yet confirmed*, and shows its hash. Look the hash up before you send again: the transaction may still succeed. If the wallet reports an error instead of a hash, the transaction may still go out too, and MetaMask can list it as failed even then. The console's message says how to find out: do that before you send again.

Once the transaction is mined, the buttons stay disabled until the wallet's latest block has caught up with it. This usually takes a second or two, and about 25 seconds at most.

If the account or the chain changes in MetaMask, the console cancels a waiting phone request, forgets the account, and asks you to connect again.

*Scan response* needs a camera, a secure context (HTTPS or `localhost`), and a browser with `BarcodeDetector` that reads QR codes. Where one is missing, the button is hidden and you paste the response.

### Using real MetaMask on the local chain

1. Start `npm run dev`.
2. In MetaMask, import the **owner key** printed by `npm run dev`. This is a public test key. Use it on the local chain only.
3. Open `http://localhost:8080/` without `?testwallet=1`. The console asks MetaMask to add the chain (RPC `http://127.0.0.1:8545`, chain id 1337) if it is missing, then switches to it.
4. Run the flows as above.

Note: MetaMask needs the chain's RPC to be reachable from the browser. The local node allows that.

### Building the site for Sepolia

```bash
npm run web:build
node scripts/site.mjs --record ../../deployments/sepolia/<record>.json --out <new or empty folder>
```

The chain, the token and its name come from the deployment record (`deployments/README.md`), never from the page's address. The build has no RPC URL, no test wallet and no phone page. Serve the folder over HTTPS or on `localhost` with any static server that sends `.mjs` files as JavaScript.

A testnet-only fast token (`contracts/script/README.md`, "Sepolia: a fast run") has no record. Give its values instead. The name must start with `TEST `, and the page then says that it is a fast test token:

```bash
node scripts/site.mjs --fast-token <address> --name 'TEST My Token' --symbol <symbol> --out <new or empty folder>
```

Sepolia must be enabled in MetaMask (show test networks). The console does not add it, because the site holds no RPC URL. The token's name (`E202FA Token` on Sepolia) is its EIP-712 domain name, so the phone app must pin the same name.

## Tests

```bash
npm test          # 43 unit and integration checks: transport, discovery, flows on a local chain, wallet session, camera scan, page
npm run e2e       # browser end-to-end: headless Chromium drives the console and the phone pages
```

Both need `anvil` (Foundry) on `PATH`. `npm test` covers every flow, including what must send nothing: a chain or account that changes while the phone signs, a veto or an execution that the contract would refuse, an unreadable block, a signature form that the token refuses, and a rejection in the wallet. It also covers what a flow reports when its receipt is late or unreadable.

`npm run e2e` runs the real pages in headless Chromium against the real contract. It checks the on-chain result, not only the page text. It covers:

- connecting to the owner account through EIP-6963 discovery;
- enrollment, a send of exactly 2.5 tokens, and disable;
- a send refused because the phone used a different key (nothing sent);
- a send rejected on the phone (nothing sent);
- a transfer after disable, refused by the contract.

The browser used is `@sparticuz/chromium` (a self-contained Chromium from npm). It runs on Linux x64. On macOS or Windows, point `puppeteer-core` at a local Chrome instead.

## Layout

| Path | What it is |
|---|---|
| `web/index.html`, `web/app.mjs` | The console page |
| `web/phone.html`, `web/phone.mjs` | The phone page (test stand-in for the authenticator app) |
| `web/test-wallet.mjs` | Test wallet, EIP-6963 announced as `io.metamask`, local chain only |
| `web/config.js` | Placeholder config; `scripts/site.mjs` writes the real one for each run |
| `web/build.mjs`, `web/serve.mjs` | Browser dependency build and a small static server |
| `src/flows.mjs` | The flows: `enroll`, `secureTransfer`, `rotate`, `disable`, `cancelRecovery`, `executeRecovery` |
| `src/session.mjs` | The wallet's chain, its events and its errors |
| `src/scan.mjs` | Camera scan of the phone's response |
| `src/` (the rest) | Transport, discovery, contract helpers, the phone's reference handler, generated core and ABI |
| `scripts/chain.mjs` | Local chain (anvil) with the contract deployed, using public test keys |
| `scripts/site.mjs` | Builds a runnable site folder for one deployment |
| `scripts/dev.mjs` | `npm run dev` |
| `scripts/e2e.mjs` | `npm run e2e` |
| `test/` | The unit and integration tests |

## Limits

- If you speed up or cancel a transaction in MetaMask, or change its chain after sending, the console does not find the replacement. It waits the 5 minutes, then reports *sent, not yet confirmed*.
- Camera scanning depends on the browser's `BarcodeDetector`, which many desktop browsers do not have. It is tested with a fake camera only.
- MetaMask itself is not in the automated tests: they use stand-ins for it.
- The check of the chain and account happens just before the wallet is asked to send. A change after that is up to the wallet.
- The phone page is a test stand-in. The real phone app (Android or iOS) is not built.
- The device address is typed in on first use and is not checked against the phone's screen.
- Guardian and backup addresses are not confirmed on the phone before enrollment, beyond the phone's own summary.
- The public test keys in `scripts/chain.mjs` and `test/helpers.mjs` must never hold real value.
- The e2e test runs on Linux x64 with the bundled Chromium. It has not been run on other platforms.
- Security review has not been done. Do not use this with real value.
