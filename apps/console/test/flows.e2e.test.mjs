// End to end: the console flows against the real v5 contract, a mock MetaMask, and a phone stand-in.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { getAddress, ZeroAddress, BrowserProvider } from 'ethers';
import { startChain, mockMetaMask, phoneFor, TOKEN_META, CHAIN_ID, DEVICE_KEY } from './helpers.mjs';
import { enroll, secureTransfer, disable, policyFor, chainNow, requestDeviceSignature } from '../src/flows.mjs';
import { reader } from '../src/contract.mjs';
import { encodeRequest } from '../src/transport.mjs';
import { handleRequest } from '../src/device-app.mjs';

let chain, wallet, phone, policy;
const GAS = 900000n;
const RECIPIENT = '0x00000000000000000000000000000000000000B0';
const GUARDIAN = '0x00000000000000000000000000000000000000E0';

before(async () => {
  chain = await startChain();
  wallet = mockMetaMask(chain);
  const now = await chainNow(wallet);
  policy = policyFor({ now, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META });
  phone = phoneFor(policy);
});
after(() => chain?.close());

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
