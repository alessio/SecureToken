# Mobile authenticator PoC

**PoC ONLY — NOT hardware Keystore/Secure Enclave; unaudited research code; testnet tokens only.**

A static phone web page (plan 0003, specs P3.B1 and P3.B2). It keeps a device key, shows its address, reads a
`twofa:req:1:` request, shows what it would sign, and after approval shows the `twofa:sig:1:` response. It signs
for one chain and one token, fixed when it is built. It holds no ETH, pays no gas and makes no network request
after loading.

| File | Holds |
|---|---|
| `vault.mjs` | the device key: created, stored encrypted, and used only inside this module |
| `policy.mjs` | the pinned allowlist, made from the build's config |
| `app.mjs`, `index.html` | the screens |
| `qr.mjs` | camera scan, paste and QR drawing (P3.B2) |
| `build.mjs` | `buildMobile(outDir, config)` |

## Build

Run `npm ci` at the repository root, then, from `apps/mobile-poc`, write the site into a folder that is missing or
empty. Take the token address from the deployment record in `deployments/sepolia/`.

```bash
node --input-type=module -e "
import { buildMobile } from './build.mjs';
buildMobile('../../artefacts/mobile-poc', {
  chainId: 11155111, chainName: 'Sepolia', rpcUrl: null, owner: null,
  token: '0x…',
  tokenMeta: { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 },
  gas: 900000n,
});
"
```

`tokenMeta.name` is the token's EIP-712 domain name: the phone refuses a request that names another. The
`config.js` in this folder is a placeholder, and the page does not run with it.

## Serve

WebCrypto and the camera need HTTPS or `localhost`. On plain HTTP the page says so and stops. On the same machine:

```bash
python3 -m http.server 8080 --bind 127.0.0.1 --directory ../../artefacts/mobile-poc
```

then open `http://localhost:8080/`. A phone needs the folder served over HTTPS.

## Test

From `apps/mobile-poc`:

- `node --test test/vault.test.mjs` (13 tests)
- `node --test test/qr.test.mjs` (10 tests)

## Limits

- **Browser storage, not a hardware keystore.** The key is AES-GCM encrypted under the passphrase (PBKDF2-SHA-256,
  600,000 iterations). Anyone who copies the record can guess passphrases offline, and code running in the page's
  origin can read an unlocked key. Serve the app on an origin that serves nothing else.
- **No zeroing.** JavaScript cannot erase a key or a passphrase from memory. Lock drops the reference only.
- **No backup and no export.** Clearing the browser's data loses the key. Set a guardian when you enroll.
- **Safari deletes stored data.** Safari removes what a site has stored after 7 days of Safari use without a visit,
  unless the page was added to the home screen ([WebKit](https://webkit.org/tracking-prevention/); not tested here).
  That loses the key. Add the page to the home screen before you create the key.
- **Offline.** The phone cannot see the chain, so it cannot warn about a pending recovery. Check the console.
