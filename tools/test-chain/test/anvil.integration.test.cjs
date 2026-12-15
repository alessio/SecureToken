'use strict';
// Integration tests against the real anvil (S1.5a, #48). Cases 11 to 14.
// Skipped when anvil is not on PATH. CI installs it, and the baseline counts skips.
const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { startAnvil } = require('../index.cjs');

const haveAnvil = spawnSync('anvil', ['--version'], { encoding: 'utf8' }).status === 0;
const opts = { skip: haveAnvil ? false : 'anvil is not on PATH' };
const ETHER = 10n ** 18n;
const FORKS = { chainId: 1337, hardfork: 'shanghai', accounts: 6, balance: 1000 };

async function deploy(chain, n) {
  const [from] = await chain.request({ method: 'eth_accounts' });
  const code = '0x61' + n.toString(16).padStart(4, '0') + '6000f3';
  let hash;
  try {
    hash = await chain.request({ method: 'eth_sendTransaction', params: [{ from, data: code, gas: '0x989680' }] });
  } catch { return null; }
  const receipt = await chain.request({ method: 'eth_getTransactionReceipt', params: [hash] });
  if (!receipt || receipt.status !== '0x1') return null;
  return receipt.contractAddress;
}

test('11 the chain: id, accounts, balances, time travel', opts, async () => {
  const chain = await startAnvil(FORKS);
  try {
    assert.equal(await chain.request({ method: 'eth_chainId' }), '0x539');
    const accounts = await chain.request({ method: 'eth_accounts' });
    assert.equal(accounts.length, 6);
    for (const a of accounts) {
      const bal = await chain.request({ method: 'eth_getBalance', params: [a, 'latest'] });
      assert.equal(BigInt(bal), 1000n * ETHER);
    }
    const ts = async () => BigInt((await chain.request({ method: 'eth_getBlockByNumber', params: ['latest', false] })).timestamp);
    const before = await ts();
    await chain.request({ method: 'evm_increaseTime', params: [86400] });
    await chain.request({ method: 'evm_mine' });
    assert.ok((await ts()) - before >= 86400n);
  } finally { await chain.stop(); }
});

test('12 EIP-170 is enforced', opts, async () => {
  const chain = await startAnvil(FORKS);
  try {
    const ok = await deploy(chain, 24576);
    assert.ok(ok, '24576 bytes deploys');
    assert.notEqual(await chain.request({ method: 'eth_getCode', params: [ok, 'latest'] }), '0x');
    assert.equal(await deploy(chain, 24577), null, '24577 bytes does not deploy');
  } finally { await chain.stop(); }
});

// Runs PUSH0 PUSH0 PUSH0 MCOPY STOP through eth_call with the code set by a state override.
async function mcopyRuns(chain) {
  const to = '0x' + '11'.repeat(20);
  try {
    await chain.request({ method: 'eth_call', params: [{ to, data: '0x' }, 'latest', { [to]: { code: '0x5f5f5f5e00' } }] });
    return true;
  } catch { return false; }
}

test('13 the hardfork is honoured', opts, async () => {
  const latest = (chain) => chain.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  const shanghai = await startAnvil(FORKS);
  try {
    const b = await latest(shanghai);
    assert.ok('withdrawalsRoot' in b, `block fields: ${Object.keys(b)}`);
    // anvil 1.9.0 reports blob fields on every block, so check the opcode set instead:
    // MCOPY (EIP-5656) arrived in Cancun and must be invalid under Shanghai.
    assert.equal(await mcopyRuns(shanghai), false, 'MCOPY is invalid under shanghai');
  } finally { await shanghai.stop(); }
  const prague = await startAnvil({ ...FORKS, hardfork: 'prague' });
  try {
    const b = await latest(prague);
    assert.ok('requestsHash' in b, `block fields: ${Object.keys(b)}`);
    assert.equal(await mcopyRuns(prague), true, 'MCOPY is valid under prague');
  } finally { await prague.stop(); }
});

test('14 stop: the old rpcUrl refuses connections', opts, async () => {
  const chain = await startAnvil(FORKS);
  const url = chain.rpcUrl;
  await chain.stop();
  await assert.rejects(fetch(url, { method: 'POST', body: '{}' }));
});
