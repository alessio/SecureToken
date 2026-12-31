// End to end: the console flows against the real v5 contract, a mock MetaMask, and a phone stand-in.
// Then P3.A2 (#124): the PoC flows on a token with another name, the wallet session, the camera scan and the page.
// Then P3.A3 (#138): what the flows do when the wallet cannot be read, and signatures the token does not take.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import { getAddress, recoverAddress, Signature, ZeroAddress, BrowserProvider } from 'ethers';
import { startChain, mockMetaMask, phoneFor, TOKEN_META, CHAIN_ID, DEVICE_KEY } from './helpers.mjs';
import { enroll, secureTransfer, disable, policyFor, chainNow, requestDeviceSignature } from '../src/flows.mjs';
import * as flows from '../src/flows.mjs';
import { reader, iface, accountState, sendThroughWallet } from '../src/contract.mjs';
import * as contract from '../src/contract.mjs';
import { encodeRequest, encodeResponse, decodeResponse, RESPONSE_PREFIX } from '../src/transport.mjs';
import { handleRequest } from '../src/device-app.mjs';

let chain, wallet, phone, policy;
let poc;   // a second chain, whose token has the Sepolia name
const GAS = 900000n;
const RECIPIENT = '0x00000000000000000000000000000000000000B0';
const GUARDIAN = '0x00000000000000000000000000000000000000E0';
const POC_META = { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 };
const DELAY = 2 * 86400;
const ONE = 10n ** 18n;

before(async () => {
  chain = await startChain();
  wallet = mockMetaMask(chain);
  const now = await chainNow(wallet);
  policy = policyFor({ now, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META });
  phone = phoneFor(policy);
  poc = await startChain({ name: POC_META.name });
});
after(async () => {
  await chain?.close();
  await poc?.close();
});

/** The same phone with its clock two minutes behind, as a real one can be: the deadlines must leave that margin. */
const slowPhone = () => ({
  address: phone.address,
  requestSignature: (text) => handleRequest(text,
    { privateKey: DEVICE_KEY, policy: { ...policy, now: Math.floor(Date.now() / 1000) - 120 }, approve: async () => true }),
});

test('enroll: the device signs the roles, the wallet key submits, the contract records the device', async () => {
  const { lines } = await enroll({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: slowPhone(), guardian: GUARDIAN, backup: null, gas: GAS });
  assert.equal(lines[0], `Enroll account ${getAddress(chain.owner)}`);
  assert.equal(lines[1], `Device ${phone.address}`);
  assert.equal(lines[2], `Guardian ${getAddress(GUARDIAN)}`);
  assert.equal(lines[3], 'Backup none');
  const onChain = await reader(wallet, chain.token).authenticatorOf(getAddress(chain.owner));
  assert.equal(getAddress(onChain), getAddress(phone.address));
});

test('secureTransfer: the device signs the payload, the tokens arrive, the nonce advances', async () => {
  const nonceBefore = await reader(wallet, chain.token).nonces(getAddress(chain.owner));
  const { lines } = await secureTransfer({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: slowPhone(), to: RECIPIENT, amount: 40n * 10n ** 18n, gas: GAS });
  assert.equal(lines[0], 'Send 40.0 T2F');
  assert.equal(lines[2], `To ${getAddress(RECIPIENT)}`);
  assert.equal(await reader(wallet, chain.token).balanceOf(getAddress(RECIPIENT)), 40n * 10n ** 18n);
  assert.equal(await reader(wallet, chain.token).nonces(getAddress(chain.owner)), nonceBefore + 1n);
});

test('a device signature from another key is refused by the console, before anything is sent', async () => {
  const impostor = phoneFor(policy, { privateKey: '0x' + '33'.repeat(32) });
  const before = await reader(wallet, chain.token).balanceOf(getAddress(RECIPIENT));
  await assert.rejects(secureTransfer({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: { address: phone.address, requestSignature: impostor.requestSignature },
    to: RECIPIENT, amount: 1n, gas: GAS }), /signature is from 0x[0-9a-fA-F]{40}, not the enrolled device/);
  assert.equal(await reader(wallet, chain.token).balanceOf(getAddress(RECIPIENT)), before);
});

test('a device that signs a different amount is refused: digest mismatch, nothing sent', async () => {
  const tampering = {
    address: phone.address,
    async requestSignature(text) {
      // The phone "approves" but signs 1000 tokens instead of the 1 the console asked for.
      const { request } = (await import('../src/transport.mjs')).decodeRequest(text);
      const tampered = { ...request, message: { ...request.message, amount: (1000n * 10n ** 18n).toString() } };
      const { encodeResponse } = await import('../src/transport.mjs');
      const { signRequest } = await import('../src/core.mjs');
      const s = signRequest(tampered, policy, DEVICE_KEY);
      return encodeResponse({ digest: s.digest, signature: s.signature });
    },
  };
  const before = await reader(wallet, chain.token).balanceOf(getAddress(RECIPIENT));
  await assert.rejects(secureTransfer({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: tampering, to: RECIPIENT, amount: 1n * 10n ** 18n, gas: GAS }),
    /device signed a different digest/);
  assert.equal(await reader(wallet, chain.token).balanceOf(getAddress(RECIPIENT)), before);
});

test('the user rejects on the phone: no signature, no transaction', async () => {
  const rejecting = phoneFor(policy, { approve: async () => false });
  await assert.rejects(secureTransfer({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: rejecting, to: RECIPIENT, amount: 1n, gas: GAS }), /user rejected/);
});

test('the phone refuses a request whose chain it does not know, using its own allowlist', async () => {
  const otherChainPolicy = policyFor({ now: policy.now, chainId: 1, token: chain.token, tokenMeta: TOKEN_META });
  const req = { domain: { name: 'TwoFactorToken', version: '1', chainId: 1, verifyingContract: chain.token },
    primaryType: 'SecureTransfer', message: { from: getAddress(chain.owner), to: RECIPIENT, amount: '1', nonce: '0', deadline: String(policy.now + 60) } };
  await assert.rejects(handleRequest(encodeRequest({ request: req, expectedDevice: phone.address }),
    { privateKey: DEVICE_KEY, policy, approve: async () => true }), /chainId 1 is not on the allowlist/);
});

test('disable: the device signs setAuthenticator(0), the account returns to Locked', async () => {
  await disable({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: slowPhone(), gas: GAS });
  assert.equal(await reader(wallet, chain.token).authenticatorOf(getAddress(chain.owner)), ZeroAddress);
});

test('after disable, a signed transfer is refused by the contract and the console reports the failure', async () => {
  await assert.rejects(secureTransfer({ eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, device: phone, to: RECIPIENT, amount: 1n, gas: GAS }), /transaction failed/);
});

// ---------- P3.A2 (#124) ----------

/** MetaMask holding `account` on the second chain. It records what it was asked to send; tests change its state. */
function walletOf(account) {
  const inner = mockMetaMask(poc);
  const w = {
    chainId: '0x' + CHAIN_ID.toString(16),
    accounts: [account.toLowerCase()],   // MetaMask gives lower-case addresses
    sent: [],
    beforeSend: null,
    async request({ method, params }) {
      if (method === 'eth_chainId') return w.chainId;
      if (method === 'eth_accounts' || method === 'eth_requestAccounts') return w.accounts;
      if (method === 'eth_sendTransaction') {
        w.sent.push(params[0]);
        w.beforeSend?.();
      }
      return inner.request({ method, params });
    },
  };
  return w;
}

/** A phone for the second chain, on chain time. `afterSigning` runs once it has signed, before the console gets the answer. */
function pocPhone({ privateKey = DEVICE_KEY, afterSigning } = {}) {
  const w = walletOf(poc.owner);
  const p = phoneFor(policyFor({ now: 0, chainId: CHAIN_ID, token: poc.token, tokenMeta: POC_META }),
    { privateKey, now: () => chainNow(w) });
  return {
    address: p.address,
    async requestSignature(text) {
      const response = await p.requestSignature(text);
      await afterSigning?.();
      return response;
    },
  };
}

const argsFor = (w, account, device) => ({ eip1193: w, chainId: CHAIN_ID, token: poc.token, tokenMeta: POC_META, account, device, gas: GAS });
const recoveryArgs = (w, account) => ({ eip1193: w, chainId: CHAIN_ID, token: poc.token, account, gas: GAS });
const stateOf = (account) => accountState(walletOf(account), poc.token, account);
const balanceOf = (account) => reader(walletOf(account), poc.token).balanceOf(account);
const NEW_DEVICE_KEY = '0x' + '55'.repeat(32);   // public test keys, never for real value
const NEW_DEVICE = getAddress('0x' + '66'.repeat(20));

/** Enrolls `account` with accounts[4] as its guardian. */
const enrollWithGuardian = (account) => enroll({ ...argsFor(walletOf(account), account, pocPhone()), guardian: poc.accounts[4], backup: null });
const propose = (account) => sendThroughWallet(walletOf(poc.accounts[4]), { from: poc.accounts[4], to: poc.token,
  data: iface.encodeFunctionData('proposeRecovery', [account, NEW_DEVICE]), gas: GAS, chainId: CHAIN_ID });
async function mineAt(timestamp) {
  await poc.provider.request({ method: 'evm_setNextBlockTimestamp', params: [timestamp] });
  await poc.provider.request({ method: 'evm_mine', params: [] });
}
async function refused(w, promise, pattern) {
  await assert.rejects(promise, pattern);
  assert.deepEqual(w.sent, [], 'nothing is sent');
}

test('on a token named E202FA Token, enroll and send succeed', async () => {
  const w = walletOf(poc.owner);
  const args = argsFor(w, poc.owner, pocPhone());
  await enroll({ ...args, guardian: poc.accounts[4], backup: null });
  assert.equal((await stateOf(poc.owner)).authenticator, args.device.address);
  const { lines } = await secureTransfer({ ...args, to: poc.accounts[2], amount: 100n * ONE });
  assert.equal(lines[0], 'Send 100.0 E202FA');
  assert.equal(await balanceOf(poc.accounts[2]), 100n * ONE);
});

test('rotate: the new device signs a transfer, and the old one is refused', async () => {
  const account = poc.accounts[2];
  const w = walletOf(account);
  const [oldPhone, newPhone] = [pocPhone(), pocPhone({ privateKey: NEW_DEVICE_KEY })];
  await enroll({ ...argsFor(w, account, oldPhone), guardian: null, backup: null });

  const { receipt, lines } = await flows.rotate({ ...argsFor(w, account, oldPhone), newDevice: newPhone.address });
  assert.equal(receipt.status, 1);
  assert.deepEqual(lines, [`Change device for ${account}`, `New device ${newPhone.address}`]);
  assert.equal((await stateOf(account)).authenticator, newPhone.address);

  await secureTransfer({ ...argsFor(w, account, newPhone), to: RECIPIENT, amount: ONE });
  assert.equal(await balanceOf(RECIPIENT), ONE);
  await assert.rejects(secureTransfer({ ...argsFor(w, account, oldPhone), to: RECIPIENT, amount: ONE }), /transaction failed/);
  assert.equal(await balanceOf(RECIPIENT), ONE);
});

test('rotate to the zero address is refused before the phone is asked: nothing sent', async () => {
  const w = walletOf(poc.owner);
  let asked = false;
  const device = pocPhone({ afterSigning: () => { asked = true; } });
  await refused(w, flows.rotate({ ...argsFor(w, poc.owner, device), newDevice: ZeroAddress }), /zero address/);
  assert.equal(asked, false);
  assert.equal((await stateOf(poc.owner)).authenticator, device.address);
});

test('cancelRecovery clears the pending recovery and uses one veto', async () => {
  const account = poc.accounts[3];
  await enrollWithGuardian(account);
  await propose(account);
  assert.equal((await stateOf(account)).status, 'Recovering');

  const elsewhere = walletOf(account);
  elsewhere.chainId = '0x1';
  await refused(elsewhere, flows.cancelRecovery(recoveryArgs(elsewhere, account)), /chain/);

  const { receipt } = await flows.cancelRecovery(recoveryArgs(walletOf(account), account));
  assert.equal(receipt.status, 1);
  const state = await stateOf(account);
  assert.equal(state.pending, null);
  assert.equal(state.vetoCount, 1);
  assert.equal(state.status, 'Enrolled');
});

test('cancelRecovery with nothing pending, or with no veto left, sends nothing', async () => {
  const account = poc.accounts[3];   // one veto used, in the test above
  const w = walletOf(account);
  await refused(w, flows.cancelRecovery(recoveryArgs(w, account)), /no recovery is pending/);
  for (let used = 1; used < 3; used++) {
    await propose(account);
    await flows.cancelRecovery(recoveryArgs(walletOf(account), account));
  }
  await propose(account);
  assert.equal((await stateOf(account)).vetoCount, 3);
  await refused(w, flows.cancelRecovery(recoveryArgs(w, account)), /no veto left/);
  assert.equal((await stateOf(account)).status, 'Recovering');
});

test('executeRecovery waits for executeAfter by block time, then installs the new device', async () => {
  const account = poc.accounts[5];
  await enrollWithGuardian(account);
  const w = walletOf(account);
  await refused(w, flows.executeRecovery(recoveryArgs(w, account)), /no recovery is pending/);
  await propose(account);
  await flows.cancelRecovery(recoveryArgs(walletOf(account), account));
  await propose(account);   // after one veto, so the wait is doubled and vetoCount has something to reset

  const { pending, blockTime, vetoCount } = await stateOf(account);
  assert.equal(pending.executeAfter, blockTime + 2 * DELAY);
  assert.equal(vetoCount, 1);
  await refused(w, flows.executeRecovery({ ...recoveryArgs(w, account), expectedDevice: pending.newAuthenticator }), /cannot execute before/);
  await mineAt(pending.executeAfter - 1);
  await refused(w, flows.executeRecovery({ ...recoveryArgs(w, account), expectedDevice: pending.newAuthenticator }), /cannot execute before/);

  await mineAt(pending.executeAfter);
  const { receipt } = await flows.executeRecovery(recoveryArgs(w, account));
  assert.equal(receipt.status, 1);
  const state = await stateOf(account);
  assert.equal(state.authenticator, NEW_DEVICE);
  assert.equal(state.pending, null);
  assert.equal(state.vetoCount, 0);
});

/** Every device-signed flow, on the enrolled owner; enroll is on accounts[0], which is Locked. */
const signedFlows = () => [
  ['enroll', poc.accounts[0], (a) => enroll({ ...a, guardian: null, backup: null })],
  ['secureTransfer', poc.owner, (a) => secureTransfer({ ...a, to: RECIPIENT, amount: ONE })],
  ['rotate', poc.owner, (a) => flows.rotate({ ...a, newDevice: NEW_DEVICE })],
  ['disable', poc.owner, (a) => disable(a)],
];

test('the chain changes while the phone signs: nothing sent', async () => {
  for (const [name, account, flow] of signedFlows()) {
    const w = walletOf(account);
    let signed = false;
    const device = pocPhone({ afterSigning: () => { signed = true; w.chainId = '0x1'; } });
    await refused(w, flow(argsFor(w, account, device)), /wallet is on chain 1, not 1337/);
    assert.equal(signed, true, name);
  }
});

test('the account changes while the phone signs: nothing sent', async () => {
  for (const [name, account, flow] of signedFlows()) {
    for (const accounts of [[poc.accounts[3].toLowerCase()], []]) {
      const w = walletOf(account);
      let signed = false;
      const device = pocPhone({ afterSigning: () => { signed = true; w.accounts = accounts; } });
      await refused(w, flow(argsFor(w, account, device)), /no longer/);
      assert.equal(signed, true, name);
    }
  }
});

test('the wallet rejects the send (4001): the state is unchanged, and the same flow then succeeds', async () => {
  const w = walletOf(poc.owner);
  const send = () => secureTransfer({ ...argsFor(w, poc.owner, pocPhone()), to: RECIPIENT, amount: ONE });
  const before = [await stateOf(poc.owner), await balanceOf(RECIPIENT)];
  w.beforeSend = () => { throw Object.assign(new Error('MetaMask Tx Signature: User denied'), { code: 4001 }); };
  await assert.rejects(send(), (e) => e.code === 4001);
  assert.deepEqual([await stateOf(poc.owner), await balanceOf(RECIPIENT)], before);

  w.beforeSend = null;
  await send();
  assert.equal(await balanceOf(RECIPIENT), before[1] + ONE);
  assert.equal((await stateOf(poc.owner)).nonce, before[0].nonce + 1n);
});

test('a transfer to oneself succeeds', async () => {
  const before = await stateOf(poc.owner);
  const { receipt } = await secureTransfer({ ...argsFor(walletOf(poc.owner), poc.owner, pocPhone()),
    to: poc.owner.toLowerCase(), amount: 5n * ONE });
  assert.equal(receipt.status, 1);
  const after = await stateOf(poc.owner);
  assert.equal(after.balance, before.balance);
  assert.equal(after.nonce, before.nonce + 1n);
});

/** A wallet on chain 1 that knows the chains in `known`. `log` lists every method but eth_chainId. */
function chainWallet({ at = 1, known = [], unknown = { code: 4902 }, reject, stuck = false } = {}) {
  const log = [];
  let current = at;
  return { log, async request({ method, params }) {
    if (method === 'eth_chainId') return '0x' + current.toString(16);
    log.push(method);
    if (method === reject) throw Object.assign(new Error('User rejected the request.'), { code: 4001 });
    const id = Number(params[0].chainId);
    if (method === 'wallet_addEthereumChain') {
      assert.deepEqual(params[0].rpcUrls, ['http://127.0.0.1:8545']);
      known.push(id);
    } else if (!known.includes(id)) {
      throw Object.assign(new Error('Unrecognized chain ID'), unknown);
    } else if (!stuck) {
      current = id;
    }
    return null;
  } };
}

test('ensureChain switches, adds an unknown chain, and checks where the wallet ended up', async () => {
  const { ensureChain, walletError } = await import('../src/session.mjs');
  const config = { chainId: CHAIN_ID, chainName: 'Local 2FA test chain', rpcUrl: 'http://127.0.0.1:8545' };
  const [SWITCH, ADD] = ['wallet_switchEthereumChain', 'wallet_addEthereumChain'];
  const nested = { code: -32603, data: { originalError: { code: 4902 } } };
  for (const [options, expected] of [
    [{ at: CHAIN_ID }, []],
    [{ known: [CHAIN_ID] }, [SWITCH]],
    [{}, [SWITCH, ADD, SWITCH]],
    [{ unknown: nested }, [SWITCH, ADD, SWITCH]],
  ]) {
    const w = chainWallet(options);
    assert.equal(await ensureChain(w, config), expected.includes(ADD), 'true when it added the chain');
    assert.deepEqual(w.log, expected);
  }

  for (const unknown of [{ code: 4902 }, nested]) {
    const w = chainWallet({ unknown });
    await assert.rejects(ensureChain(w, { chainId: 11155111, chainName: 'Sepolia', rpcUrl: null }), /enable Sepolia in MetaMask/i);
    assert.deepEqual(w.log, [SWITCH]);
  }
  for (const reject of [SWITCH, ADD]) {
    const w = chainWallet({ reject });
    await assert.rejects(ensureChain(w, config), (e) => walletError(e) === 'rejected in the wallet');
    assert.equal(w.log.at(-1), reject);
  }
  await assert.rejects(ensureChain(chainWallet({ known: [CHAIN_ID], stuck: true }), config), /wallet is on chain 1, not 1337/);
  await assert.rejects(ensureChain(chainWallet({ unknown: { code: -32002 } }), config), (e) => e.code === -32002);

  assert.equal(walletError(new Error('some other failure')), 'some other failure');
  assert.equal(walletError('text'), 'text');
  assert.equal(walletError(undefined), 'unknown error');
});

test('watchWallet reports both events, and none after unsubscribing', async () => {
  const { watchWallet } = await import('../src/session.mjs');
  const provider = new EventEmitter();
  const seen = [];
  const stop = watchWallet(provider, (event) => seen.push(event));
  provider.emit('accountsChanged', []);
  provider.emit('chainChanged', '0x539');
  assert.deepEqual(seen, [{ kind: 'accounts' }, { kind: 'chain', chainId: 1337 }]);
  stop();
  provider.emit('accountsChanged', []);
  provider.emit('chainChanged', '0x1');
  assert.equal(seen.length, 2);
  assert.equal(provider.listenerCount('accountsChanged') + provider.listenerCount('chainChanged'), 0);

  // The test wallet has no events.
  watchWallet({ request: async () => null }, () => assert.fail('no event'))();
});

/** A camera whose detector sees `frames` in turn, then nothing. `running()` counts its live tracks. */
function fakeCamera(frames, { refuse, prompt } = {}) {
  const tracks = [1, 2].map(() => ({ live: false, stop() { this.live = false; } }));
  let detects = 0;
  return {
    running: () => tracks.filter((t) => t.live).length,
    detects: () => detects,
    video: { srcObject: null, async play() { assert.ok(this.srcObject, 'the stream is attached before play'); } },
    mediaDevices: { async getUserMedia() {
      await prompt;
      if (refuse) throw Object.assign(new Error('Permission denied'), { name: 'NotAllowedError' });
      for (const t of tracks) t.live = true;
      return { getTracks: () => tracks };
    } },
    Detector: class {
      constructor(options) { assert.deepEqual(options, { formats: ['qr_code'] }); }
      async detect() {
        detects++;
        const frame = frames.shift() ?? [];
        if (frame instanceof Error) throw frame;
        return frame.map((rawValue) => ({ rawValue }));
      }
    },
  };
}
const until = async (condition) => { while (!condition()) await new Promise((r) => setTimeout(r, 5)); };

test('scanQr returns the first response code, and always stops the camera', async () => {
  const { scanQr } = await import('../src/scan.mjs');
  const response = RESPONSE_PREFIX + 'abc';
  const scan = ({ video, mediaDevices, Detector }, signal = new AbortController().signal) =>
    scanQr({ video, prefix: RESPONSE_PREFIX, signal, mediaDevices, Detector });
  const stopped = (camera) => {
    assert.equal(camera.running(), 0);
    assert.equal(camera.video.srcObject, null);
  };

  const good = fakeCamera([[], ['https://other.app/x'], ['twofa:req:1:abc', response, RESPONSE_PREFIX + 'later']]);
  assert.equal(await scan(good), response);
  assert.equal(good.detects(), 3);
  stopped(good);

  const aborted = fakeCamera([]);
  const user = new AbortController();
  const pending = scan(aborted, user.signal);
  await until(() => aborted.detects() > 0);
  assert.equal(aborted.running(), 2);
  user.abort(new Error('cancelled'));
  await assert.rejects(pending, /cancelled/);
  stopped(aborted);

  // Aborted while the browser still asks for permission: the camera it then opens is stopped.
  let allow;
  const slow = fakeCamera([], { prompt: new Promise((r) => { allow = r; }) });
  const asking = new AbortController();
  const waiting = scan(slow, asking.signal);
  asking.abort(new Error('cancelled'));
  await assert.rejects(waiting, /cancelled/);
  allow();
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(slow.running(), 0);
  assert.equal(slow.detects(), 0);

  const denied = fakeCamera([], { refuse: true });
  await assert.rejects(scan(denied), /Permission denied/);
  stopped(denied);
  const broken = fakeCamera([new Error('detector failed')]);
  await assert.rejects(scan(broken), /detector failed/);
  stopped(broken);
});

test('the page: the notice, no innerHTML, and a test wallet only on a local chain', async () => {
  const read = (name) => fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8');
  const [html, app] = [read('index.html'), read('app.mjs')];
  assert.match(html, /Research code, not audited, testnet only/);
  assert.match(html, /id="rotate"[^]*class="warn"[^]*no guardian[^]*id="disable"/, 'a warning beside Rotate');
  assert.doesNotMatch(app + html, /innerHTML|outerHTML|insertAdjacentHTML|document\.write/);

  const { usesTestWallet } = await import('../src/session.mjs');
  for (const id of [1337, 31337]) assert.equal(usesTestWallet('?testwallet=1', id), true);
  for (const [search, id] of [['?testwallet=1', 11155111], ['?testwallet=1', 1], ['', 1337], ['?testwallet=0', 1337], ['?testwallet', 1337]]) {
    assert.equal(usesTestWallet(search, id), false, `${search} on ${id}`);
  }
  // The one place that loads it is behind that check.
  assert.equal((app + html).match(/test-wallet\.mjs/g).length, 1);
  assert.match(html, /if \(usesTestWallet\(location\.search, CONFIG\.chainId\)\) await import\('\.\/test-wallet\.mjs'\)/);
});

// ---------- P3.A3 (#138) ----------

const SENT = '0x' + 'ab'.repeat(32);
const NO_ANSWER = () => new Promise(() => {});
const FAILS = () => { throw new Error('the node did not answer'); };
const MINED = { transactionHash: SENT, blockNumber: '0x1', status: '0x1' };

/** Puts accounts[5] in a recovery that its wallet can veto and that can also execute. */
async function dueRecovery() {
  const account = poc.accounts[5];
  if ((await stateOf(account)).pending) return;
  await sendThroughWallet(walletOf(poc.accounts[4]), { from: poc.accounts[4], to: poc.token,
    data: iface.encodeFunctionData('proposeRecovery', [account, getAddress('0x' + 'ab'.repeat(20))]), gas: GAS, chainId: CHAIN_ID });
  await mineAt((await stateOf(account)).pending.executeAfter);
}

/** Every flow, ready to run through a wallet that shares its account: [name, account, (wallet, options) => promise]. */
async function everyFlow() {
  await dueRecovery();
  const account = poc.accounts[5];
  return [
    ...signedFlows().map(([name, who, flow]) => [name, who, (w, options) => flow({ ...argsFor(w, who, pocPhone()), ...options })]),
    ['cancelRecovery', account, (w, options) => flows.cancelRecovery({ ...recoveryArgs(w, account), ...options })],
    ['executeRecovery', account, (w, options) => flows.executeRecovery({ ...recoveryArgs(w, account), ...options })],
  ];
}

/** A wallet that answers SENT without sending, then answers every request with `after(method)`, or as usual if that is undefined. */
function walletThenBroken(account, after) {
  const w = walletOf(account);
  const ask = w.request;
  w.asked = 0;   // requests after the send
  w.request = async (call) => {
    if (call.method === 'eth_sendTransaction') {
      w.sent.push(call.params[0]);
      w.sentAt = performance.now();
      return SENT;
    }
    if (w.sent.length === 0) return ask(call);
    w.asked++;
    const answer = await after(call.method);
    return answer === undefined ? ask(call) : answer;
  };
  return w;
}

/** The flow settles within 10 s of the send, says that the transaction was sent, and leaves nothing running. */
async function settlesUnconfirmed(label, flow, w, options) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(reject, 12000, new Error(`${label}: never settled`)); });
  const error = await Promise.race([flow(w, options).then(() => null, (e) => e), late]).finally(() => clearTimeout(timer));
  assert.ok(performance.now() - w.sentAt < 10000, `${label}: settled too late`);
  assert.ok(error instanceof contract.UnconfirmedTransaction, `${label}: ${error}`);
  assert.equal(error.hash, SENT);
  assert.match(error.message, new RegExp(`was sent.*${SENT}`), label);
  assert.doesNotMatch(error.message, /fail|revert|success|done/i, label);
  assert.equal(w.sent.length, 1, label);
  const { asked } = w;
  await new Promise((r) => setTimeout(r, 1200));
  assert.equal(w.asked, asked, `${label}: still asks the wallet`);
}

test('no readable receipt after the send: every flow settles within 10 s and says only that it was sent', async () => {
  const only = (method, answer) => (asked) => (asked === method ? answer() : undefined);
  const faults = {
    'receipt fails': only('eth_getTransactionReceipt', FAILS),
    'receipt never comes': only('eth_getTransactionReceipt', NO_ANSWER),
    'receipt undecodable': only('eth_getTransactionReceipt', () => '0x'),
    'every read fails': FAILS,
    'no read is answered': NO_ANSWER,
  };
  const all = await everyFlow();
  await Promise.all(Object.entries(faults).flatMap(([fault, after]) =>
    all.map(([name, account, flow]) => settlesUnconfirmed(`${name}, ${fault}`, flow, walletThenBroken(account, after)))));
});

test('not mined within the wait: every flow says only that the transaction was sent', async () => {
  const faults = [(m) => (m === 'eth_getTransactionReceipt' ? null : undefined),
    (m) => (m === 'eth_getTransactionReceipt' ? null : FAILS())];     // the block number cannot be read either
  const all = await everyFlow();
  await Promise.all(faults.flatMap((after) => all.map(([name, account, flow]) =>
    settlesUnconfirmed(name, flow, walletThenBroken(account, after), { receiptTimeout: 1000 }))));
});

test('every flow names the chain in its transaction', async () => {
  for (const [name, account, flow] of await everyFlow()) {
    const w = walletThenBroken(account, () => null);
    await assert.rejects(flow(w, { receiptTimeout: 0 }));
    assert.deepEqual(w.sent.map((tx) => tx.chainId), ['0x539'], name);
  }
});

test('mined, but the new state cannot be read: the flow settles and says only that it was sent', async () => {
  const signed = (await everyFlow()).slice(0, 4);   // the recovery flows read nothing after the receipt
  await Promise.all([FAILS, NO_ANSWER, () => '0x'].flatMap((answer) => signed.map(([name, account, flow]) =>
    settlesUnconfirmed(name, flow, walletThenBroken(account, (m) => (m === 'eth_getTransactionReceipt' ? MINED : answer()))))));
});

test('mined, and the new state is not the one signed: that is still reported as a failure', async () => {
  const signed = (await everyFlow()).slice(0, 4);
  const { number } = await poc.provider.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  for (const [name, account, flow] of signed) {   // the wallet sent nothing, so the state is the old one
    const w = walletThenBroken(account, (m) => (m === 'eth_getTransactionReceipt' ? { ...MINED, blockNumber: number } : undefined));
    await assert.rejects(flow(w), /did not (take effect|change by)/, name);
  }
});

/** A wallet that sends, but whose latest block stays the one before the send, as MetaMask's can for up to 20 s. */
function walletBehind(account) {
  const w = walletOf(account);
  const ask = w.request;
  let latest = null;
  w.request = async ({ method, params = [] }) => {
    if (method === 'eth_sendTransaction') latest = await ask({ method: 'eth_blockNumber' });
    return ask({ method, params: params.map((p) => (p === 'latest' && latest !== null ? latest : p)) });
  };
  return w;
}

test('mined, but the latest block of the wallet is still an older one: the flow succeeds', async () => {
  for (const [name, account, flow] of signedFlows()) {
    const snapshot = await poc.provider.request({ method: 'evm_snapshot', params: [] });
    const { receipt } = await flow(argsFor(walletBehind(account), account, pocPhone())).catch((e) => assert.fail(`${name}: ${e.message}`));
    assert.equal(receipt.status, 1, name);
    await poc.provider.request({ method: 'evm_revert', params: [snapshot] });
  }
});

test('a latest block that cannot be decoded: no flow sends anything', async () => {
  const { number, timestamp } = await poc.provider.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  for (const [name, account, flow] of await everyFlow()) {
    for (const block of [null, '0x', {}, { number }, { timestamp }, { number, timestamp: null }, { number, timestamp: 'soon' }, { number, timestamp: `${timestamp}zz` }]) {
      const w = walletOf(account);
      const ask = w.request;
      w.request = async (call) => (call.method === 'eth_getBlockByNumber' ? block : ask(call));
      await assert.rejects(flow(w), /unreadable block/, `${name}: ${JSON.stringify(block)}`);
      assert.deepEqual(w.sent, [], name);
    }
  }
});

test('a signature in a form the token does not take is refused: nothing sent', async () => {
  /** The same signature in 64 bytes (EIP-2098): v is the top bit of s. */
  const compact = (signature) => Signature.from(signature).compactSerialized;
  /** The same signature with v as 0 or 1. */
  const zeroV = (signature) => signature.slice(0, -2) + (signature.endsWith('1b') ? '00' : '01');
  for (const change of [compact, zeroV]) {
    for (const [name, account, flow] of signedFlows()) {
      const w = walletOf(account);
      const inner = pocPhone();
      const device = { address: inner.address, async requestSignature(text) {
        const { digest, signature } = decodeResponse(await inner.requestSignature(text));
        const changed = change(signature);
        assert.equal(recoverAddress(digest, changed), inner.address, 'it is the device that signed');
        return encodeResponse({ digest, signature: changed });
      } };
      await assert.rejects(flow(argsFor(w, account, device)), /not a 65-byte signature/, `${name}, ${change.name}`);
      assert.deepEqual(w.sent, [], name);
    }
  }
});

test('the page does not call an unconfirmed transaction failed, and shows it before it reads the state again', async () => {
  const { flowProblem } = await import('../src/session.mjs');
  const text = flowProblem('Veto', new contract.UnconfirmedTransaction(SENT));
  assert.match(text, new RegExp(`^Veto: .*was sent.*${SENT}`));
  assert.doesNotMatch(text, /fail|success|done/i);
  assert.equal(flowProblem('Veto', new Error('no')), 'Veto failed: no');
  assert.equal(flowProblem('Veto', { code: 4001 }), 'Veto failed: rejected in the wallet');

  const app = fs.readFileSync(new URL('../web/app.mjs', import.meta.url), 'utf8');
  const run = app.slice(app.indexOf('function run('), app.indexOf('function parseAmount('));
  assert.match(run, /flowProblem\(label, e\)/);
  assert.match(run, /UnconfirmedTransaction\) status\(\.\.\.outcome\);[^]*await refresh\(\)/);
  // While it waits for the wallet's block the buttons are disabled, so it does not say "done" yet.
  assert.match(run, /await flow\(args\);\s*status\(`\$\{label\} mined\. [^`]*\$\{receipt\.hash\}[^`]*`\);\s*await caughtUp\(provider, receipt\.blockNumber\);[^]*await refresh\(\)/);
});

// ---------- P3.A6 (#137) ----------

test('executeRecovery refuses when the pending device is not the one the user saw', async () => {
  await dueRecovery();
  const account = poc.accounts[5];
  const w = walletOf(account);
  const shown = getAddress('0x' + '99'.repeat(20));
  const { newAuthenticator } = (await stateOf(account)).pending;
  await refused(w, flows.executeRecovery({ ...recoveryArgs(w, account), expectedDevice: shown }),
    (e) => e.message.includes(`the pending device is now ${newAuthenticator}, not ${shown}`));

  const snapshot = await poc.provider.request({ method: 'evm_snapshot', params: [] });
  await flows.executeRecovery({ ...recoveryArgs(w, account), expectedDevice: newAuthenticator.toLowerCase() });
  assert.equal((await stateOf(account)).authenticator, newAuthenticator);
  await poc.provider.request({ method: 'evm_revert', params: [snapshot] });
});

test('another account is selected in the wallet: the connected one still sends', async () => {
  const w = walletOf(poc.owner);
  w.accounts = [poc.accounts[3].toLowerCase(), poc.owner.toLowerCase()];
  const before = await balanceOf(RECIPIENT);
  await secureTransfer({ ...argsFor(w, poc.owner, pocPhone()), to: RECIPIENT, amount: ONE });
  assert.equal(w.sent.length, 1);
  assert.equal(getAddress(w.sent[0].from), getAddress(poc.owner));
  assert.equal(await balanceOf(RECIPIENT), before + ONE);
});

test('someone else pays the same recipient while the phone signs: the transfer still succeeds', async () => {
  const snapshot = await poc.provider.request({ method: 'evm_snapshot', params: [] });
  const payer = poc.accounts[0];
  await enroll({ ...argsFor(walletOf(payer), payer, pocPhone()), guardian: null, backup: null });
  await secureTransfer({ ...argsFor(walletOf(poc.owner), poc.owner, pocPhone()), to: payer, amount: 2n * ONE });
  const before = await balanceOf(RECIPIENT);
  const pay = () => secureTransfer({ ...argsFor(walletOf(payer), payer, pocPhone()), to: RECIPIENT, amount: 2n * ONE });
  const { receipt } = await secureTransfer({ ...argsFor(walletOf(poc.owner), poc.owner, pocPhone({ afterSigning: pay })), to: RECIPIENT, amount: ONE });
  assert.equal(receipt.status, 1);
  assert.equal(await balanceOf(RECIPIENT), before + 3n * ONE);
  await poc.provider.request({ method: 'evm_revert', params: [snapshot] });
});

test('the wallet fails after a send: every flow says how to find out whether the transaction went out', async () => {
  for (const [name, account, flow] of await everyFlow()) {
    const nonce = (await stateOf(account)).nonce;
    const w = walletThenBroken(account, () => undefined);
    const ask = w.request;
    w.request = (call) => (call.method === 'eth_sendTransaction' ? Promise.reject(new Error('Request timed out')) : ask(call));
    const unsentIf = name.endsWith('Recovery') ? 'the recovery is still pending' : `the nonce is still ${nonce}`;
    await assert.rejects(flow(w), (e) => e.message.endsWith(`and send again only if ${unsentIf}`), name);
  }
});
