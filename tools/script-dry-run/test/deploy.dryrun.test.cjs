'use strict';
// Dry-run tests 14 to 22 of spec #65 (D1.1): the Deploy script against a real local anvil chain,
// run through runForgeScript. Skipped when anvil, cast or forge is not on PATH (CI installs
// Foundry v1.9.0, and the baseline counts skips).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'test-chain', 'index.cjs'));
const { runForgeScript } = require('../index.cjs');

const CONTRACTS = path.join(__dirname, '..', '..', '..', 'contracts');
const TARGET = 'script/Deploy.s.sol:Deploy';
const have = (bin) => spawnSync(bin, ['--version'], { encoding: 'utf8' }).status === 0;
const missing = ['anvil', 'cast', 'forge'].filter((b) => !have(b));
const opts = { skip: missing.length ? `${missing.join(', ')} not on PATH` : false, timeout: 400000 };
const CHAIN = { chainId: 31337, hardfork: 'osaka', accounts: 2, balance: 1000 };
const ENV = {
  TOKEN_NAME: 'Two Factor Token Dry Run',
  TOKEN_SYMBOL: 'TFTDRY',
  TOKEN_SUPPLY: '1000000000000000000000000',
  RECOVERY_DELAY: '172800',
  TARGET_CHAIN_ID: '31337',
};
const DEAD = '0x000000000000000000000000000000000000dEaD';

const chains = [];
async function chain(o = CHAIN) {
  const c = await startAnvil(o);
  chains.push(c);
  const [sender] = await c.request({ method: 'eth_accounts' });
  return { c, sender };
}
test.after(async () => { await Promise.all(chains.map((c) => c.stop())); });

const nonce = async (c, a) => BigInt(await c.request({ method: 'eth_getTransactionCount', params: [a, 'latest'] }));
const cast = (rpcUrl, args) => spawnSync('cast', [...args, '--rpc-url', rpcUrl], { encoding: 'utf8' });
const read = (rpcUrl, to, sig, ...a) => {
  const r = cast(rpcUrl, ['call', to, sig, ...a]);
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
const deploy = (c, sender, extra = {}) =>
  runForgeScript({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env: ENV, ...extra });
const out = (r) => `${r.stdout}\n${r.stderr}`;
function listing(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { recursive: true }).map(String).sort();
}

test('14 happy path: one CREATE, the token is Locked with the supply on the sender', opts, async () => {
  const { c, sender } = await chain();
  const r = await deploy(c, sender);
  assert.equal(r.code, 0, out(r));
  assert.equal(r.run.transactions.length, 1);
  const tx = r.run.transactions[0];
  assert.equal(tx.transactionType, 'CREATE');
  assert.equal(tx.contractName, 'TwoFactorToken');
  assert.deepEqual(tx.arguments, ['Two Factor Token Dry Run', 'TFTDRY', '1000000000000000000000000', '172800']);
  assert.equal(tx.transaction.from.toLowerCase(), sender.toLowerCase());
  assert.equal(r.run.receipts[0].status, '0x1');
  const token = tx.contractAddress;
  assert.equal(read(c.rpcUrl, token, 'name()(string)'), '"Two Factor Token Dry Run"');
  assert.equal(read(c.rpcUrl, token, 'symbol()(string)'), '"TFTDRY"');
  assert.match(read(c.rpcUrl, token, 'totalSupply()(uint256)'), /^1000000000000000000000000\b/);
  assert.match(read(c.rpcUrl, token, 'recoveryDelay()(uint256)'), /^172800\b/);
  assert.match(read(c.rpcUrl, token, 'balanceOf(address)(uint256)', sender), /^1000000000000000000000000\b/);
  assert.match(read(c.rpcUrl, token, 'authenticatorOf(address)(address)', sender), /^0x0{40}$/);
  const t = cast(c.rpcUrl, ['call', token, 'transfer(address,uint256)(bool)', DEAD, '1', '--from', sender]);
  assert.notEqual(t.status, 0);
  const selector = spawnSync('cast', ['sig', 'Locked()'], { encoding: 'utf8' }).stdout.trim();
  assert.ok(out(t).includes(selector) || out(t).includes('Locked'), out(t));
  assert.match(r.stdout, /TwoFactorToken 0x[0-9a-fA-F]{40} chain 31337 deployer 0x[0-9a-fA-F]{40} name "Two Factor Token Dry Run" symbol "TFTDRY" supply 1000000000000000000000000 recoveryDelay 172800/);
});

test('15 each variable is required', opts, async () => {
  const { c, sender } = await chain();
  for (const name of Object.keys(ENV)) {
    const env = { ...ENV };
    delete env[name];
    const r = await runForgeScript({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env });
    assert.notEqual(r.code, 0, name);
    assert.ok(out(r).includes(name), `${name}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 0n, name);
  }
});

test('16 delay bounds', opts, async () => {
  const { c, sender } = await chain();
  for (const [delay, error] of [['172799', 'DelayTooShort'], ['2592001', 'DelayTooLong'], ['172800000', 'DelayTooLong']]) {
    const r = await runForgeScript({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env: { ...ENV, RECOVERY_DELAY: delay } });
    assert.notEqual(r.code, 0, delay);
    assert.ok(out(r).includes(error), `${delay}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 0n, delay);
  }
});

test('17 chain guards', opts, async () => {
  const a = await chain();
  const r1 = await runForgeScript({ target: TARGET, rpcUrl: a.c.rpcUrl, sender: a.sender, broadcast: true, env: { ...ENV, TARGET_CHAIN_ID: '11155111' } });
  assert.notEqual(r1.code, 0);
  assert.ok(out(r1).includes('ChainMismatch'), out(r1));
  assert.equal(await nonce(a.c, a.sender), 0n);
  const b = await chain({ ...CHAIN, chainId: 1 });
  const r2 = await runForgeScript({ target: TARGET, rpcUrl: b.c.rpcUrl, sender: b.sender, broadcast: true, env: { ...ENV, TARGET_CHAIN_ID: '1' } });
  assert.notEqual(r2.code, 0);
  assert.ok(out(r2).includes('ChainNotAllowed'), out(r2));
  assert.equal(await nonce(b.c, b.sender), 0n);
});

test('18 the Foundry default sender is refused', opts, async () => {
  const { c, sender } = await chain();
  const r = await runForgeScript({ target: TARGET, rpcUrl: c.rpcUrl, broadcast: true, env: ENV });
  assert.notEqual(r.code, 0);
  assert.ok(out(r).includes('DefaultSender'), out(r));
  assert.equal(await nonce(c, sender), 0n);
});

test('19 output goes under broadcastDir, not contracts/broadcast', opts, async () => {
  const before = listing(path.join(CONTRACTS, 'broadcast'));
  const { c, sender } = await chain();
  const r = await deploy(c, sender);
  assert.equal(r.code, 0, out(r));
  assert.ok(fs.existsSync(path.join(r.broadcastDir, 'Deploy.s.sol', '31337', 'run-latest.json')));
  assert.deepEqual(listing(path.join(CONTRACTS, 'broadcast')), before);
});

test('20 local only: a public or private-network RPC URL throws before any process starts', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const marker = path.join(dir, 'started');
    const bin = path.join(dir, 'forge');
    fs.writeFileSync(bin, `#!/bin/sh\ntouch '${marker}'\n`, { mode: 0o755 });
    for (const rpcUrl of ['https://rpc.sepolia.org', 'http://10.0.0.1:8545']) {
      await assert.rejects(runForgeScript({ target: TARGET, rpcUrl, bin }), TypeError);
    }
    assert.equal(fs.existsSync(marker), false);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('21 clean environment: the child sees only PATH, HOME, FOUNDRY_BROADCAST and the given env', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  const secret = {
    ETHERSCAN_API_KEY: 'k', SEPOLIA_RPC_URL: 'u', ETH_RPC_URL: 'u', WALKTHROUGH_MNEMONIC: 'm', FOUNDRY_PROFILE: 'p',
  };
  const old = {};
  for (const [k, v] of Object.entries(secret)) { old[k] = process.env[k]; process.env[k] = v; }
  try {
    const bin = path.join(dir, 'forge');
    fs.writeFileSync(bin, '#!/bin/sh\nenv | sed "s/=.*//"\n', { mode: 0o755 });
    const r = await runForgeScript({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, env: { TOKEN_NAME: 'x' } });
    const names = new Set(r.stdout.split('\n').filter(Boolean));
    for (const k of Object.keys(secret)) assert.equal(names.has(k), false, k);
    for (const k of ['PATH', 'HOME', 'FOUNDRY_BROADCAST', 'TOKEN_NAME']) assert.ok(names.has(k), k);
  } finally {
    for (const [k, v] of Object.entries(old)) { if (v === undefined) delete process.env[k]; else process.env[k] = v; }
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('22 refusals: an .env beside the project, and forbidden extra arguments', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const bin = path.join(dir, 'forge');
    fs.writeFileSync(bin, '#!/bin/sh\nexit 0\n', { mode: 0o755 });
    // The project directory is injectable so that no real .env file is ever created: an entry
    // named .env (here a directory) is enough for the refusal.
    const project = path.join(dir, 'project');
    fs.mkdirSync(path.join(project, '.env'), { recursive: true });
    await assert.rejects(runForgeScript({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, projectDir: project }), /\.env/);
    for (const extraArgs of [['--json'], ['--private-key', 'x'], ['--broadcast']]) {
      await assert.rejects(runForgeScript({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, extraArgs }), TypeError);
    }
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
