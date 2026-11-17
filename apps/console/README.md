# 2FA console: working browser app

A web app for a MetaMask user to enroll, send from, and disable 2FA on a TwoFactorToken account. MetaMask sends the wallet key's transactions. The phone holds the device key and signs over QR. The console never holds a key.

## Quick start (local test chain)

```bash
npm install
npm run web:build     # copies the browser dependencies into web/vendor
npm run dev           # starts a local chain (127.0.0.1:8545), deploys the token, serves the site on :8080
```

`npm run dev` prints the token address, the owner address, and a **public test key** for the owner. Then open:

- Console: `http://localhost:8080/?testwallet=1`
- Phone: `http://localhost:8080/phone.html`

`?testwallet=1` loads a **test wallet**, which is not MetaMask. It only works against the local chain. Without the flag, the console uses MetaMask (or any wallet that announces itself via EIP-6963).

### Using the console

1. **Connect wallet.** In the test wallet, the connected account is the token owner.
2. Copy the **phone device address** from the phone page into the console's *Phone device address* field.
3. **Enroll.** Enter an optional guardian and backup, click *Enroll with phone*. The console shows the lines to check and a QR code. On the phone page, paste the request (or the request text copied from the console), click *Read request*, check the lines, click *Approve*. Copy the response into the console and click *Use this response*.
4. **Send.** Enter a recipient and an amount (up to 18 decimal places), then repeat the phone steps.
5. **Disable.** Repeat the phone steps. The account returns to Locked.

Every flow checks the phone's response before the wallet sends a transaction. A response signed by a different key, or for a different amount, is refused and nothing is sent.

### Using real MetaMask on the local chain

1. Start `npm run dev`.
2. In MetaMask, import the **owner key** printed by `npm run dev`. This is a public test key. Use it on the local chain only.
3. Open `http://localhost:8080/` without `?testwallet=1`. The console asks MetaMask to add the chain (RPC `http://127.0.0.1:8545`, chain id 1337) if it is missing, then switches to it.
4. Run the flows as above.

Note: MetaMask needs the chain's RPC to be reachable from the browser. The local node allows that.

## Tests

```bash
npm test          # 16 unit and integration checks: transport, discovery, flows on a local chain
npm run e2e       # browser end-to-end: headless Chromium drives the console and the phone pages
```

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
| `src/` | Flows, transport, discovery, contract helpers, the phone's reference handler, generated core and ABI |
| `scripts/chain.mjs` | Local chain (ganache) with the contract deployed, using public test keys |
| `scripts/site.mjs` | Builds a runnable site folder for one deployment |
| `scripts/dev.mjs` | `npm run dev` |
| `scripts/e2e.mjs` | `npm run e2e` |
| `test/` | The unit and integration tests |

## Limits

- Pasting the phone's response is the only way to return the signature. Camera scanning is not implemented.
- The phone page is a test stand-in. The real phone app (Android or iOS) is not built.
- The device address is typed in on first use and is not checked against the phone's screen.
- Guardian and backup addresses are not confirmed on the phone before enrollment, beyond the phone's own summary.
- The public test keys in `scripts/chain.mjs` and `test/helpers.mjs` must never hold real value.
- The e2e test runs on Linux x64 with the bundled Chromium. It has not been run on other platforms.
- Security review has not been done. Do not use this with real value.
