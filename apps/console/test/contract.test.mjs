// node --test test/contract.test.mjs # 2 tests
// The harness that Wave 1 builds on: the mock wallet's accounts, and a phone that reads chain time.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { getAddress } from 'ethers';
import { startChain, mockMetaMask, phoneFor, TOKEN_META, CHAIN_ID } from './helpers.mjs';
import { enroll, policyFor, chainNow } from '../src/flows.mjs';
import { reader } from '../src/contract.mjs';

let chain, wallet, policy;
before(async () => {
  chain = await startChain();
  wallet = mockMetaMask(chain);
  policy = policyFor({ now: await chainNow(wallet), chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META });
});
after(() => chain?.close());

test('the mock wallet answers with the owner account', async () => {
  assert.deepEqual(await wallet.request({ method: 'eth_accounts' }), [chain.owner]);
  assert.deepEqual(await wallet.request({ method: 'eth_requestAccounts' }), [chain.owner]);
});

test('two days ahead of the wall clock, only a phone on chain time signs', async () => {
  await chain.provider.request({ method: 'evm_increaseTime', params: [2 * 86400] });
  await chain.provider.request({ method: 'evm_mine', params: [] });
  const args = { eip1193: wallet, chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
    account: chain.owner, guardian: null, backup: null, gas: 900000n };

  await assert.rejects(enroll({ ...args, device: phoneFor(policy) }), /app refused the request: deadline is more than/);

  const device = phoneFor(policy, { now: () => chainNow(wallet) });
  await enroll({ ...args, device });
  const onChain = await reader(wallet, chain.token).authenticatorOf(getAddress(chain.owner));
  assert.equal(getAddress(onChain), device.address);
});
