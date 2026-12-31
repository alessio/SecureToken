# Smoke testing the PoC: a guide for a new developer

> **Research code, not audited, testnet only.** Never use an account, key or phrase that holds real value.

This guide takes a new machine to a finished smoke test of the two PoC pages:

- the **console** (`apps/console/`), which runs in a desktop browser with MetaMask, and
- the **phone page** (`apps/mobile-poc/`), which holds the device key and signs.

There are two ways to run the test. Start with the first.

| | A. Local chain | B. Sepolia |
|---|---|---|
| Needs test ETH | No | Yes, about 0.015 Sepolia ETH in all, from a faucet (4.1) |
| Needs a deployed token | No, it deploys its own | Yes, the project's |
| Can test Execute (end of a recovery) | Yes, by moving the chain's clock | Only on a fast test token (4.6). On the project's token it takes days |

No automated test uses real MetaMask, a real phone or a real camera. That is what this test is for, so expect to find problems and report them.

## 1. Set up your machine

Use macOS or Linux. On Windows, use WSL2 for the commands (this guide has not been tried there).

### 1.1 Tools

| Tool | Version | How to get it |
|---|---|---|
| Git | any recent | your package manager |
| Node.js | the one in `.nvmrc` (22.x) | [nvm](https://github.com/nvm-sh/nvm), see 1.2 |
| Python 3 | any recent | your package manager; used to serve the phone page |
| Foundry (`anvil`, `cast`) | v1.9.0 | see below |
| Desktop browser with the MetaMask extension | current | [metamask.io/download](https://metamask.io/download). Use Chrome. On macOS the console can scan with the camera. On Linux and Windows it cannot, so you paste the phone's response |
| `adb` (Android phone only) | any recent | macOS: `brew install android-platform-tools`; Ubuntu: `sudo apt install adb` |

Install Foundry:

```bash
curl -L https://foundry.paradigm.xyz | bash
```

Open a new terminal, then:

```bash
foundryup --install v1.9.0
```

### 1.2 Get the code

```bash
git clone https://github.com/alessio/SecureToken
```

```bash
cd SecureToken
```

With nvm installed, this installs and selects the Node version in `.nvmrc`:

```bash
nvm install
```

Run every command below from the repository root unless it says otherwise.

### 1.3 MetaMask

Create a **new wallet** in a separate browser profile, used for testing only. Do not import a phrase or key you use anywhere else.

### 1.4 Phone

- **Android (recommended):** use Chrome. Turn on Developer options and USB debugging, connect the cable, and accept the prompt on the phone. `adb devices` must list it as `device`.
- **iPhone:** no browser there can scan QR codes for this page, so you copy and paste the texts. You also need to serve the phone page over HTTPS (see 3.2).

## 2. Build the project

Install the pinned dependencies:

```bash
npm ci --ignore-scripts --no-audit
```

Copy the browser libraries into the console:

```bash
npm run -w apps/console web:build
```

Check your setup with the automated tests. All must pass:

```bash
(cd apps/console && npm test)
```

```bash
(cd apps/mobile-poc && node --test test/vault.test.mjs test/qr.test.mjs)
```

On Linux x86-64 you can also run the browser test of the two pages together. It uses its own headless Chromium, which does not run on macOS:

```bash
node --test apps/console/test/poc.e2e.test.mjs
```

## 3. Run the smoke test on a local chain

You need three terminals, all in the repository root.

### 3.1 Terminal 1: chain and console

```bash
npm run -w apps/console dev
```

It starts a chain on `127.0.0.1:8545`, deploys the token and serves the console on port 8080. Note the `token` address and the `owner key` it prints. Leave it running.

### 3.2 Terminal 2: chain clock and phone page

The local chain creates a block only when a transaction arrives, so its clock falls behind and the phone rejects requests as expired. Make it create a block every 5 seconds. **Do this again each time you restart terminal 1** (in terminal 3, because terminal 2 is busy by then).

```bash
cast rpc evm_setIntervalMining 5 --rpc-url http://127.0.0.1:8545
```

Set `TOKEN` to the address from terminal 1:

```bash
TOKEN=0xPasteTheTokenAddressHere
```

Build the phone page for this chain. The output folder must be missing or empty:

```bash
(cd apps/mobile-poc && TOKEN="$TOKEN" node --input-type=module -e "
import { buildMobile } from './build.mjs';
buildMobile('../../artefacts/smoke-local/mobile-poc', {
  chainId: 1337, chainName: 'Local 2FA test chain', rpcUrl: null, owner: null,
  token: process.env.TOKEN,
  tokenMeta: { name: 'TwoFactorToken', symbol: 'T2F', decimals: 18 },
  gas: 900000n,
});
")
```

Serve it:

```bash
python3 -m http.server 8081 --bind 127.0.0.1 --directory artefacts/smoke-local/mobile-poc
```

### 3.3 Terminal 3: connect the phone

**Android:**

```bash
adb reverse tcp:8081 tcp:8081
```

Then open `http://localhost:8081/` in Chrome on the phone.

**iPhone:** put the folder `artefacts/smoke-local/mobile-poc` on an HTTPS host or tunnel that serves nothing else on the same origin (all GitHub Pages projects of one account share an origin). Open it in Safari, add it to the home screen and use it only from there. A tunnel's provider can change the page, so use this key for the test only. A new address means a new, empty key store. A plain `http://` network address does not work.

### 3.4 MetaMask

Import the `owner key` from terminal 1 (in MetaMask: account menu, **Add wallet**, **Import an account**). It is a **public test key**, for the local chain only. This account holds 1,000,000 test tokens.

Open `http://localhost:8080/` in the same browser. Do not add `?testwallet=1`: that replaces MetaMask with a built-in test wallet.

After you restart terminal 1, clear MetaMask's data for this account, or its transactions can hang: select the imported account and the local network, then open **Settings**, **Developer tools**, **Delete activity and nonce data**. It clears only the selected account and network.

### 3.5 Test steps

To move texts between the computer and the phone, scan the QR code where a scan button is shown, or copy and paste (a Mac and an iPhone on one Apple ID share a clipboard).

The phone's **device address** has to reach the computer once. Send it to yourself, or read it from the QR code with any scanner.

**Connect both accounts.** In MetaMask's connect prompt, open the account list and tick both the imported account and your own account: step 7 needs both. MetaMask may prompt more than once.

After each transaction, wait for the buttons to come back (up to about 25 s).

| # | Do | Expect |
|---|---|---|
| 1 | With MetaMask on another network, click **Connect wallet** and accept MetaMask's prompts | MetaMask switches to the local chain. The account shows as Locked. One click is enough: report it if you needed two |
| 2 | On the phone, choose a passphrase (10 characters or more) and click **Create key** | The device address and its QR code |
| 3 | In the console, enter the device address, and the guardian `0x22d491Bde2303f2f43325b2108D26f1eAbA1e32b`. Click **Enroll with phone**. On the phone, scan or paste the request, compare the lines with the computer's, approve. Back in the console, scan or paste the response. Confirm in MetaMask | The state becomes Enrolled |
| 4 | Send `1` token to `0xE11BA2b4D45Eaed5996Cd0823791E0C93114882d` with **Send with phone** | "Send done"; the nonce goes up by 1 |
| 5 | Start a Send, **Reject** it on the phone, then **Cancel** in the console | No response and no transaction |
| 6 | Start a Send, approve it on the phone, then reject it in MetaMask | "rejected in the wallet"; the nonce does not change |
| 7 | Start a Send, then switch MetaMask to your other account while the request is open. Both accounts must be connected to the console | The request closes and the console asks you to connect again. Switch back and connect |
| 8 | Propose a recovery as the guardian (command below), wait 20 seconds, then click **Refresh state**. If nothing has changed, refresh again | Recovering; **Veto** is enabled, **Execute** is not |
| 9 | Click **Veto with wallet** | Enrolled again, 2 vetoes left |
| 10 | **Disable with phone** | Locked |

The command for step 8, run in terminal 3 (the key is the guardian's **public test key**). Set `TOKEN` there first, as in 3.2:

```bash
cast send "$TOKEN" "proposeRecovery(address,address)" 0xFFcf8FDEE72ac11b5c542428B35EEF5769C409f0 0x1111111111111111111111111111111111111111 --private-key 0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c --rpc-url http://127.0.0.1:8545
```

For steps 3 and 4, note whether the camera worked **in each direction**.

### 3.6 Execute a recovery (do this last)

This moves the chain's clock into the future, so the phone can sign nothing afterwards until you restart terminal 1.

1. Enroll again (step 3), then propose a recovery (step 8).
2. Move the clock past the wait:

   ```bash
   cast rpc evm_increaseTime 1500000 --rpc-url http://127.0.0.1:8545
   ```

3. Click **Refresh state** every few seconds until **Execute with wallet** is enabled (up to about 20 seconds), then click it. The account's device becomes `0x1111111111111111111111111111111111111111`.

The wait is 2 days at first and doubles with each veto, up to 16 days. The value above is more than 16 days.

### 3.7 Clean up

Stop terminals 1 and 2 with Ctrl-C. On the phone, click **Lock**, then **Delete stored key**. Remove the adb forward:

```bash
adb reverse --remove tcp:8081
```

## 4. Run the smoke test on Sepolia

Do this after the local test passes. It needs the project's token on Sepolia.

### 4.1 Accounts

- Two **new** MetaMask accounts: the owner and the guardian. Get Sepolia ETH for each from a faucet: **0.01 for the owner and 0.005 for the guardian**. Never use the account imported in section 3 here: its key is public, so anyone can take what it holds.
- Turn on test networks in MetaMask so that Sepolia is listed. The console does not add it.
- **Never** import the project's deployer key or walkthrough phrase. You do not need them.

**Why these amounts.** They cover 4.4 and 4.6 together, with room for retries. You will probably spend about 0.002 ETH in all and keep the rest. MetaMask adds a tip of 1.5 gwei to the network's base fee, and the tip is nearly all of the price: at the end of December 2026 the base fee was usually below 0.001 gwei. The highest base fee sampled in the 90 days before that was 1.4 gwei.

| Account | Transactions | Gas used | Usual cost | Cost at a base fee of 1.4 gwei |
|---|---|---|---|---|
| Owner, 4.4 | Enroll, Send, Veto, Disable | about 608,000 | 0.0009 ETH | 0.0018 ETH |
| Guardian, 4.4 | Propose a recovery | about 139,000 | 0.0002 ETH | 0.0004 ETH |
| Owner, 4.6 | Enroll, Execute | about 411,000 | 0.0006 ETH | 0.0012 ETH |
| Guardian, 4.6 | Propose a recovery | about 139,000 | 0.0002 ETH | 0.0004 ETH |

The owner must **hold** more than it spends. The console sets a gas limit of 900,000 on each transaction, and the account must have enough for the whole limit, although it pays only for the gas used. MetaMask shows the fee for the whole limit, so expect a **Network fee** of about 0.0014 ETH on each of the owner's transactions. If it is above 0.004 ETH, wait for a lower price or get more ETH.

The figures are from [issue #196](https://github.com/alessio/SecureToken/issues/196).

### 4.2 The deployment record

The build reads the token from a record. If `deployments/sepolia/TwoFactorToken.json` exists, use it:

```bash
RECORD=deployments/sepolia/TwoFactorToken.json
```

If it does not exist yet, ask the project owner for the token's address, name and symbol, and write a temporary record. Keep it in `artefacts/`, never in `deployments/`:

```bash
mkdir -p artefacts && cat > artefacts/smoke-record.json <<'EOF'
{
  "contract": "TwoFactorToken",
  "network": "sepolia",
  "chainId": 11155111,
  "address": "0xPasteTheChecksummedTokenAddressHere",
  "constructorArgs": { "name": "E202FA Token", "symbol": "E202FA" }
}
EOF
```

```bash
RECORD=artefacts/smoke-record.json
```

The name must match the token's exactly, or the console refuses to connect.

### 4.3 Build and serve

```bash
node apps/console/scripts/site.mjs --record "$RECORD" --out artefacts/smoke-sepolia/console
```

```bash
(cd apps/mobile-poc && RECORD="../../$RECORD" node --input-type=module -e "
import fs from 'node:fs';
import { configFromRecord } from '../console/scripts/site.mjs';
import { buildMobile } from './build.mjs';
buildMobile('../../artefacts/smoke-sepolia/mobile-poc', configFromRecord(JSON.parse(fs.readFileSync(process.env.RECORD))));
")
```

Serve them on ports of their own. On the local test's addresses, MetaMask would connect the imported test account again, and the phone page could keep the local chain's settings from the browser's cache. In two terminals:

```bash
python3 -m http.server 8082 --bind 127.0.0.1 --directory artefacts/smoke-sepolia/console
```

```bash
python3 -m http.server 8083 --bind 127.0.0.1 --directory artefacts/smoke-sepolia/mobile-poc
```

Select your owner account in MetaMask, then open `http://localhost:8082/`. Connect the phone as in 3.3, with port 8083 and the folder `artefacts/smoke-sepolia/mobile-poc`. For an iPhone, host the folder at a new address.

### 4.4 Test steps

Follow 3.5. In MetaMask's connect prompt, tick both the owner and the guardian account (step 7 needs both).

These are the other changes:

| Step | On Sepolia |
|---|---|
| 1 | The console asks to switch to Sepolia |
| 3 | The guardian is your second account. MetaMask must show Sepolia and the token's address |
| 4 | Send `0` tokens to any address: your account holds none, and 0 still tests both signatures and the transaction |
| 8 | From the guardian account, on the token's page on `sepolia.etherscan.io`, use **Contract, Write Contract**, `proposeRecovery(account, newDevice)`, with your owner account and an unused address. This needs the contract to be verified. Then switch MetaMask back to the owner account and click **Connect wallet** |
| Execute | Leave it out: it takes at least 2 days. To try it in minutes, do 4.6 afterwards |

A transaction can take longer than on the local chain. If the console says "sent, not yet confirmed", check MetaMask's activity before you try again. If it says that the transaction may still go out, do what that message says instead: MetaMask can list a transaction as failed although it went through.

### 4.5 Clean up

Stop both servers with Ctrl-C. On the phone, click **Lock**, then **Delete stored key**. If you hosted the phone page, take it down, or say in your report that it stays up. Remove the adb forward:

```bash
adb reverse --remove tcp:8083
```

### 4.6 Optional: try Execute on Sepolia

A recovery on the project's token takes at least 2 days. A **fast test token** is a testnet-only copy whose wait is minutes. It is a different contract, so a pass here does not replace 4.4.

The amounts in 4.1 cover this part too. The project owner pays for deploying the token, not you.

**Ask the project owner** for a fast token that is verified on Etherscan (`contracts/script/README.md`, "Sepolia: a fast run", steps 1, 6 and 7), and for its address, name, symbol and recovery delay. Set the first three, from the repository root:

```bash
export FAST_TOKEN=0xPasteTheChecksummedTokenAddressHere
export FAST_NAME='TEST My Token'
export FAST_SYMBOL=TST
```

Build both pages into new folders:

```bash
node apps/console/scripts/site.mjs --fast-token "$FAST_TOKEN" --name "$FAST_NAME" --symbol "$FAST_SYMBOL" --out artefacts/smoke-fast/console
```

```bash
(cd apps/mobile-poc && node --input-type=module -e "
import { configFromFastToken } from '../console/scripts/site.mjs';
import { buildMobile } from './build.mjs';
const { FAST_TOKEN: address, FAST_NAME: name, FAST_SYMBOL: symbol } = process.env;
buildMobile('../../artefacts/smoke-fast/mobile-poc', configFromFastToken({ address, name, symbol }));
")
```

Serve them on ports of their own, in two terminals:

```bash
python3 -m http.server 8084 --bind 127.0.0.1 --directory artefacts/smoke-fast/console
```

```bash
python3 -m http.server 8085 --bind 127.0.0.1 --directory artefacts/smoke-fast/mobile-poc
```

Use the owner and guardian accounts from 4.1. Select the owner account in MetaMask, then open `http://localhost:8084/`. Connect the phone as in 3.3, with port 8085 and the folder `artefacts/smoke-fast/mobile-poc`. For an iPhone, host the folder at a new address.

| # | Do | Expect |
|---|---|---|
| 1 | Open the console | Under the title: "Fast test token. Its recovery delay is minutes, not days." |
| 2 | Click **Connect wallet**, create a key on the phone, and enroll with your second account as the guardian (steps 1 to 3 of 3.5) | Enrolled |
| 3 | From the guardian account, propose a recovery to an unused address on `sepolia.etherscan.io` (step 8 of 4.4). Use the **fast** token's page. Then switch MetaMask back to the owner account and click **Connect wallet** | Recovering. **Execute** is not enabled, and **Pending device** shows the time from which it can execute |
| 4 | After that time, click **Refresh state** until **Execute with wallet** is enabled. With a delay of 600 seconds, this is about 10 minutes after the proposal | **Execute** is enabled |
| 5 | Click **Execute with wallet** and confirm in MetaMask | Enrolled. **Device** is the address from step 3 |

The account's device on this token is now an address without a key, so your phone cannot send for it. For another try, repeat steps 3 to 5: the same accounts and token work, and the wait is as short as before. If the guardian proposes your phone's device address, the phone can send again after step 5. Do not click **Veto** if you want the short wait: each veto doubles the next one, until a recovery is executed.

Clean up as in 4.5, with port 8085.

## 5. Report the results

Report on [issue #143](https://github.com/alessio/SecureToken/issues/143), or open a `type:bug` issue for each failure.

- Your operating system, phone, browser and MetaMask versions, and how you served the phone page.
- The commit you tested (`git rev-parse HEAD`), and whether it was the local chain, Sepolia or a fast token on Sepolia.
- Pass or fail for each step. On Sepolia, the transaction hashes.
- No screenshot that shows a key, a recovery phrase, a passphrase or an RPC URL.

This guide builds the pages from your checkout. The release test in #143 runs the released bundle in `releases/v0.2.0-poc/`, which does not exist yet; a pass here does not replace it.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Phone says the deadline has passed or is too far away | The local chain's clock differs from the phone's. Run the `evm_setIntervalMining` command in 3.2. After 3.6, restart terminal 1. Check that the phone's clock is set automatically |
| Phone page says it needs HTTPS or localhost | You opened it by a network address. Use `adb reverse` or HTTPS |
| Phone page shows only its title and a note, with nothing to fill in | You served `apps/mobile-poc/` itself. Serve the built folder under `artefacts/` |
| Phone refuses the request (token or chain) | The phone page was built for another token. Rebuild it with the address from terminal 1, into an empty folder |
| No scan button | That browser has no `BarcodeDetector`. Paste instead |
| MetaMask transaction stays pending on the local chain | Clear the activity data (3.4) |
| "the wallet has not authorized this account on this network" | Click **Connect wallet** again and accept each prompt |
| MetaMask shows a greyed-out **Review alert** instead of **Confirm**, and **Network fee** is red (Sepolia) | "Insufficient funds": the account must hold the whole gas limit times the maximum fee (4.1), not only what it will pay. Get more ETH, or wait for a lower gas price |
| Build says the folder is not empty | Delete the folder under `artefacts/` and build again |
| `npm run dev` cannot start `anvil` | Foundry is not on your `PATH`. Open a new terminal, then run `anvil --version` |
