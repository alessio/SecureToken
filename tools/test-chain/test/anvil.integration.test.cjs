'use strict';
// Integration tests against the real anvil (S1.5a, #48). Cases 11 to 15.
// Skipped when anvil is not on PATH. CI installs it, and the baseline counts skips.
const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { startAnvil } = require('../index.cjs');

const haveAnvil = spawnSync('anvil', ['--version'], { encoding: 'utf8' }).status === 0;
const opts = { skip: haveAnvil ? false : 'anvil is not on PATH', timeout: 60000 };
const ETHER = 10n ** 18n;
const FORKS = { chainId: 1337, hardfork: 'shanghai', accounts: 6, balance: 1000 };

// Sends the creation code and returns its receipt. `request` answers a send once it is mined (case
// 15, #167), so the first read finds it; the loop only bounds a failure. A send error rejects.
async function deploy(chain, n) {
  const [from] = await chain.request({ method: 'eth_accounts' });
  const code = '0x61' + n.toString(16).padStart(4, '0') + '6000f3';
  const hash = await chain.request({ method: 'eth_sendTransaction', params: [{ from, data: code, gas: '0x989680' }] });
  for (let i = 0; i < 100; i++) {
    const receipt = await chain.request({ method: 'eth_getTransactionReceipt', params: [hash] });
    if (receipt) return receipt;
    await new Promise((r) => setTimeout(r, 50));
  }
  throw new Error('no receipt after 5 s');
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
    assert.equal(ok.status, '0x1', '24576 bytes deploys');
    assert.notEqual(await chain.request({ method: 'eth_getCode', params: [ok.contractAddress, 'latest'] }), '0x');
    // 24577 bytes: the send may be rejected, or mined with status 0 and no code.
    let big;
    try { big = await deploy(chain, 24577); } catch (e) { if (e.message === 'no receipt after 5 s') throw e; }
    if (big) {
      assert.equal(big.status, '0x0', '24577 bytes fails');
      const addr = big.contractAddress;
      if (addr) assert.equal(await chain.request({ method: 'eth_getCode', params: [addr, 'latest'] }), '0x');
    }
  } finally { await chain.stop(); }
});

// Runs PUSH0 PUSH0 PUSH0 MCOPY STOP through eth_call with the code set by a state override.
async function mcopyRuns(chain) {
  const to = '0x' + '11'.repeat(20);
  try {
    await chain.request({ method: 'eth_call', params: [{ to, data: '0x' }, 'latest', { [to]: { code: '0x5f5f5f5e00' } }] });
    return true;
  } catch (e) {
    // Only anvil's NotActivated error counts as "invalid opcode"; anything else is a failure.
    if (e.code === -32003 && /NotActivated/.test(e.message)) return false;
    throw e;
  }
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

test('15 a send is answered once its receipt exists, as ganache answered it', opts, async () => {
  const chain = await startAnvil(FORKS);
  try {
    const [from, to] = await chain.request({ method: 'eth_accounts' });
    for (let i = 1; i <= 100; i++) {
      const hash = await chain.request({ method: 'eth_sendTransaction', params: [{ from, to, value: '0x1', gas: '0x5208' }] });
      assert.notEqual(await chain.request({ method: 'eth_getTransactionReceipt', params: [hash] }), null, `send ${i}`);
    }
  } finally { await chain.stop(); }
});
