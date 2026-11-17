import { test } from 'node:test';
import assert from 'node:assert/strict';
import { discoverProviders, selectMetaMask, ANNOUNCE, REQUEST } from '../src/discovery.mjs';

/** A fake window that answers EIP-6963 requests with the given providers. */
function fakeWindow(wallets) {
  const target = new EventTarget();
  target.addEventListener(REQUEST, () => {
    for (const w of wallets) {
      target.dispatchEvent(new CustomEvent(ANNOUNCE, { detail: { info: w.info, provider: w.provider } }));
    }
  });
  return target;
}

const mm = { info: { uuid: 'a', name: 'MetaMask', icon: '', rdns: 'io.metamask' }, provider: { id: 'mm' } };
const other = { info: { uuid: 'b', name: 'Other', icon: '', rdns: 'com.example.wallet' }, provider: { id: 'other' } };

test('selects MetaMask even when another wallet also announces itself', async () => {
  const sel = await selectMetaMask(fakeWindow([other, mm]), 50);
  assert.equal(sel.provider.id, 'mm');
  assert.equal(sel.info.rdns, 'io.metamask');
});

test('does not fall back to another wallet when MetaMask is absent', async () => {
  await assert.rejects(selectMetaMask(fakeWindow([other]), 50), /MetaMask not found \(wallets announced: com\.example\.wallet\)/);
});

test('a duplicate announcement from the same wallet is counted once', async () => {
  const found = await discoverProviders(fakeWindow([mm, mm]), 50);
  assert.equal(found.length, 1);
});
