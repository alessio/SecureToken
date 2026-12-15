'use strict';
// Unit tests for startAnvil against a fake anvil (S1.5a, #48). Cases 1 to 10.
const nodeTest = require('node:test');
const T = 15000; // a lifecycle bug fails the test instead of hanging the suite
const test = (name, fn) => nodeTest(name, { timeout: T }, fn);
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { pathToFileURL } = require('node:url');
const { startAnvil } = require('../index.cjs');
const { FAKE, INDEX, BASE, pidFile, readPid, alive, waitGone, withEnv } = require('./helpers.cjs');

const start = (extra = {}) => startAnvil({ ...BASE, bin: FAKE, ...extra });

test('1 arguments: exact flag list', async () => {
  const chain = await start({ accounts: 6, balance: 1000 });
  try {
    const argv = await chain.request({ method: 'fake_argv' });
    assert.deepEqual(argv, ['--host', '127.0.0.1', '--port', '0', '--chain-id', '1337',
      '--hardfork', 'shanghai', '--accounts', '6', '--balance', '1000']);
  } finally { await chain.stop(); }
});

test('1 arguments: mnemonic added only when given', async () => {
  const chain = await start({ mnemonic: 'test test test' });
  try {
    const argv = await chain.request({ method: 'fake_argv' });
    assert.deepEqual(argv.slice(-2), ['--mnemonic', 'test test test']);
  } finally { await chain.stop(); }
});

test('1 arguments: accounts and balance default to 10 and 1000', async () => {
  const chain = await start();
  try {
    const argv = await chain.request({ method: 'fake_argv' });
    assert.deepEqual(argv.slice(-4), ['--accounts', '10', '--balance', '1000']);
    assert.equal(argv.includes('--mnemonic'), false);
  } finally { await chain.stop(); }
});

test('2 validation: bad options throw TypeError and start nothing', async () => {
  const pf = pidFile();
  const bad = [
    ['no chainId', { hardfork: 'shanghai' }],
    ['no hardfork', { chainId: 1337 }],
    ['chainId string', { ...BASE, chainId: '1337' }],
    ['chainId 0', { ...BASE, chainId: 0 }],
    ['chainId 1.5', { ...BASE, chainId: 1.5 }],
    ['empty hardfork', { ...BASE, hardfork: '' }],
    ['accounts 0', { ...BASE, accounts: 0 }],
    ['balance -1', { ...BASE, balance: -1 }],
    ['port 70000', { ...BASE, port: 70000 }],
    ['empty mnemonic', { ...BASE, mnemonic: '' }],
    ['readyTimeoutMs 0', { ...BASE, readyTimeoutMs: 0 }],
    ['unknown key chainid', { ...BASE, chainid: 1337 }],
  ];
  await withEnv({ FAKE_PIDFILE: pf }, async () => {
    for (const [name, opts] of bad) {
      await assert.rejects(startAnvil({ bin: FAKE, ...opts }), TypeError, name);
    }
    await assert.rejects(startAnvil({ bin: FAKE, ...BASE, chainid: 1 }), /"chainid"/, 'names the bad key');
    await assert.rejects(startAnvil({ bin: FAKE, ...BASE, port: 70000 }), /"port"/, 'names the bad option');
    await assert.rejects(startAnvil(undefined), TypeError, 'no options');
  });
  assert.equal(require('node:fs').existsSync(pf), false, 'nothing was started');
});

test('3 ready: rpcUrl and port come from the Listening line', async () => {
  const chain = await start({ port: 0 });
  try {
    assert.equal(typeof chain.port, 'number');
    assert.ok(chain.port > 0);
    assert.equal(chain.rpcUrl, `http://127.0.0.1:${chain.port}`);
    assert.equal(await chain.request({ method: 'eth_chainId' }), '0x539');
  } finally { await chain.stop(); }
});

test('3 ready: another server on the port is not taken for the chain', async () => {
  // A squatter answers eth_chainId with 0x539. The fake never prints its line, so only a
  // launcher that waits for its own Listening line rejects (the fake exits on EADDRINUSE, as anvil does).
  const http = require('node:http');
  const squatter = http.createServer((req, res) => {
    req.resume();
    req.on('end', () => res.end(JSON.stringify({ jsonrpc: '2.0', id: 1, result: '0x539' })));
  }).listen(0, '127.0.0.1');
  await new Promise((r) => squatter.once('listening', r));
  try {
    await withEnv({ FAKE_MODE: 'noline' }, () =>
      assert.rejects(start({ port: squatter.address().port, readyTimeoutMs: 500 }), /ready/));
  } finally { squatter.close(); }
});

test('4 start failures: missing bin names bin and Foundry', async () => {
  await assert.rejects(startAnvil({ ...BASE, bin: '/nonexistent/anvil-xyz' }),
    (e) => /anvil-xyz/.test(e.message) && /Foundry/.test(e.message));
});

for (const [name, env, pattern, opts] of [
  ['exits 1', { FAKE_MODE: 'exit1' }, /exit(ed)?.*\b1\b|code 1/i, {}],
  ['never prints the line', { FAKE_MODE: 'noline' }, /timed out|timeout|ready/i, { readyTimeoutMs: 500 }],
  ['reports chain id 1', { FAKE_CHAIN_ID: '1' }, /chain ?id/i, {}],
]) {
  test(`4 start failures: fake ${name}, no process left`, async () => {
    const pf = pidFile();
    await withEnv({ ...env, FAKE_PIDFILE: pf }, () => assert.rejects(start(opts), pattern));
    assert.equal(alive(readPid(pf)), false, 'fake anvil is gone when the promise rejects');
  });
}

test('4 start failures: line printed but eth_chainId never answered, rejects within readyTimeoutMs', async () => {
  const pf = pidFile();
  const t0 = Date.now();
  await withEnv({ FAKE_MODE: 'nochainid', FAKE_PIDFILE: pf }, () =>
    assert.rejects(start({ readyTimeoutMs: 500 }), /not ready within 500 ms/));
  assert.ok(Date.now() - t0 < 5000);
  assert.equal(alive(readPid(pf)), false, 'fake anvil is gone');
});

test('5 redaction: only the last 20 lines are kept', async () => {
  let err;
  await withEnv({ FAKE_MODE: 'manylines' }, async () => { try { await start(); } catch (e) { err = e; } });
  assert.ok(err);
  assert.match(err.message, /line-30\b/);
  assert.match(err.message, /line-11\b/);
  assert.doesNotMatch(err.message, /line-10\b/);
});

test('5 redaction: error has no key-shaped text and shows 0x<redacted>', async () => {
  let err;
  await withEnv({ FAKE_MODE: 'exit1' }, async () => { try { await start(); } catch (e) { err = e; } });
  assert.ok(err, 'rejected');
  assert.doesNotMatch(err.message, /0x[0-9a-fA-F]{64}/);
  assert.match(err.message, /0x<redacted>/);
  assert.match(err.message, /fake anvil failing on purpose/);
});

function runChild(code) {
  return spawnSync(process.execPath, ['-e', code], {
    encoding: 'utf8', timeout: 20000,
    env: { ...process.env, FAKE_PIDFILE: pidFile() },
  });
}

test('6 silence: nothing from anvil reaches stdout or stderr', () => {
  const r = runChild(`
    const { startAnvil } = require(${JSON.stringify(INDEX)});
    (async () => {
      const c = await startAnvil({ chainId: 1337, hardfork: 'shanghai', bin: ${JSON.stringify(FAKE)} });
      await c.request({ method: 'eth_chainId' });
      await c.request({ method: 'fake_argv' });
      await c.stop();
      console.log('MARKER');
    })().catch((e) => { console.error(e); process.exit(1); });
  `);
  assert.equal(r.status, 0, r.stderr);
  assert.equal(r.stdout, 'MARKER\n');
  assert.equal(r.stderr, '');
});

test('7 request: result, default params, rpc error, http error, garbage', async () => {
  const chain = await start();
  try {
    assert.equal(await chain.request({ method: 'eth_chainId' }), '0x539');
    assert.deepEqual(await chain.request({ method: 'fake_params' }), []);
    assert.deepEqual(await chain.request({ method: 'fake_params', params: [1, 'a'] }), [1, 'a']);
    await assert.rejects(chain.request({ method: 'fake_revert' }), (e) => {
      assert.ok(e instanceof Error);
      assert.equal(e.code, 3);
      assert.equal(e.message, 'execution reverted');
      assert.match(e.data, /^0x08c379a0/);
      return true;
    });
    await assert.rejects(chain.request({ method: 'nope' }), (e) => e.code === -32601 && !('data' in e));
    await assert.rejects(chain.request({ method: 'fake_http500' }), /HTTP 500/);
    await assert.rejects(chain.request({ method: 'fake_garbage' }));
    await assert.rejects(chain.request({ method: 'fake_notrpc' }), /not a JSON-RPC response/);
  } finally { await chain.stop(); }
});

for (const name of ['stop', 'disconnect']) {
  test(`8 ${name}: resolves after exit, is idempotent, request rejects after`, async () => {
    const pf = pidFile();
    const chain = await withEnv({ FAKE_PIDFILE: pf }, () => start());
    const pid = readPid(pf);
    await chain[name]();
    assert.equal(alive(pid), false);
    await chain[name]();
    await assert.rejects(chain.request({ method: 'eth_chainId' }));
  });
}

test('8 stop: SIGKILL follows when SIGTERM is ignored (within 6 s)', async () => {
  const pf = pidFile();
  const chain = await withEnv({ FAKE_MODE: 'ignoreterm', FAKE_PIDFILE: pf }, () => start());
  const pid = readPid(pf);
  const t0 = Date.now();
  await chain.stop();
  assert.ok(Date.now() - t0 < 6000);
  assert.equal(alive(pid), false);
});

test('9 no leak: a caller that forgets stop() exits, and anvil is killed', () => {
  const pf = pidFile();
  const t0 = Date.now();
  const r = spawnSync(process.execPath, ['-e', `
    const { startAnvil } = require(${JSON.stringify(INDEX)});
    startAnvil({ chainId: 1337, hardfork: 'shanghai', bin: ${JSON.stringify(FAKE)} })
      .then((c) => c.request({ method: 'eth_chainId' }));
  `], { encoding: 'utf8', timeout: 5000, env: { ...process.env, FAKE_PIDFILE: pf, FAKE_MODE: 'ignoreterm' } });
  assert.equal(r.error, undefined, 'child exited by itself');
  assert.equal(r.status, 0, r.stderr);
  assert.ok(Date.now() - t0 < 5000);
  return waitGone(readPid(pf)).then((gone) => assert.ok(gone, 'fake anvil is gone'));
});

test('10 formats: require and ESM import give the same function', async () => {
  const esm = await import(pathToFileURL(INDEX).href);
  assert.equal(typeof startAnvil, 'function');
  assert.equal(esm.startAnvil, startAnvil);
  assert.equal(esm.default.startAnvil, startAnvil);
});
