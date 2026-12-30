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
const tmpDirs = [];
const removedDirs = [];
const track = (r) => { tmpDirs.push(r.broadcastDir); return r; };
async function run(o) {
  try {
    return track(await runForgeScript(o));
  } catch (e) {
    if (e && typeof e.broadcastDir === 'string') tmpDirs.push(e.broadcastDir);
    throw e;
  }
}
function cleanTmpDirs() {
  while (tmpDirs.length) {
    const d = tmpDirs.pop();
    fs.rmSync(d, { recursive: true, force: true });
    removedDirs.push(d);
  }
}
test.afterEach(cleanTmpDirs);
test.after(async () => {
  await Promise.all(chains.map((c) => c.stop()));
  cleanTmpDirs();
});

const nonce = async (c, a) => BigInt(await c.request({ method: 'eth_getTransactionCount', params: [a, 'latest'] }));
const cast = (rpcUrl, args) => spawnSync('cast', [...args, '--rpc-url', rpcUrl], { encoding: 'utf8' });
const read = (rpcUrl, to, sig, ...a) => {
  const r = cast(rpcUrl, ['call', to, sig, ...a]);
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
const deploy = (c, sender, extra = {}) =>
  run({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env: ENV, ...extra });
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
  const sig = spawnSync('cast', ['sig', 'Locked()'], { encoding: 'utf8' });
  assert.equal(sig.status, 0, sig.stderr);
  const selector = sig.stdout.trim();
  assert.match(selector, /^0x[0-9a-f]{8}$/);
  assert.ok(out(t).includes(selector) || out(t).includes('Locked'), out(t));
  assert.match(r.stdout, /TwoFactorToken 0x[0-9a-fA-F]{40} chain 31337 deployer 0x[0-9a-fA-F]{40} name "Two Factor Token Dry Run" symbol "TFTDRY" supply 1000000000000000000000000 recoveryDelay 172800/);
});

test('15 each variable is required', opts, async () => {
  const { c, sender } = await chain();
  for (const name of Object.keys(ENV)) {
    const env = { ...ENV };
    delete env[name];
    const r = await run({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env });
    assert.notEqual(r.code, 0, name);
    assert.ok(out(r).includes(name), `${name}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 0n, name);
  }
});

test('16 delay bounds', opts, async () => {
  const { c, sender } = await chain();
  for (const [delay, error] of [['172799', 'DelayTooShort'], ['2592001', 'DelayTooLong'], ['172800000', 'DelayTooLong']]) {
    const r = await run({ target: TARGET, rpcUrl: c.rpcUrl, sender, broadcast: true, env: { ...ENV, RECOVERY_DELAY: delay } });
    assert.notEqual(r.code, 0, delay);
    assert.ok(out(r).includes(error), `${delay}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 0n, delay);
  }
});

test('17 chain guards', opts, async () => {
  const a = await chain();
  const r1 = await run({ target: TARGET, rpcUrl: a.c.rpcUrl, sender: a.sender, broadcast: true, env: { ...ENV, TARGET_CHAIN_ID: '11155111' } });
  assert.notEqual(r1.code, 0);
  assert.ok(out(r1).includes('ChainMismatch'), out(r1));
  assert.equal(await nonce(a.c, a.sender), 0n);
  const b = await chain({ ...CHAIN, chainId: 1 });
  const r2 = await run({ target: TARGET, rpcUrl: b.c.rpcUrl, sender: b.sender, broadcast: true, env: { ...ENV, TARGET_CHAIN_ID: '1' } });
  assert.notEqual(r2.code, 0);
  assert.ok(out(r2).includes('ChainNotAllowed'), out(r2));
  assert.equal(await nonce(b.c, b.sender), 0n);
});

test('18 the Foundry default sender is refused', opts, async () => {
  const { c, sender } = await chain();
  const r = await run({ target: TARGET, rpcUrl: c.rpcUrl, broadcast: true, env: ENV });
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
      await assert.rejects(run({ target: TARGET, rpcUrl, bin }), TypeError);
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
    const r = await run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, env: { TOKEN_NAME: 'x' } });
    const names = new Set(r.stdout.split('\n').filter(Boolean));
    for (const k of Object.keys(secret)) assert.equal(names.has(k), false, k);
    for (const k of ['PATH', 'HOME', 'FOUNDRY_BROADCAST', 'TOKEN_NAME']) assert.ok(names.has(k), k);
  } finally {
    for (const [k, v] of Object.entries(old)) { if (v === undefined) delete process.env[k]; else process.env[k] = v; }
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// Every spelling forge 1.9.0 has (read from `forge script --help`, plus its hidden aliases) that
// would put a key, a remote chain, a broadcast or a leaky trace into a dry run.
const FORBIDDEN_LONG = [
  '--broadcast', '--rpc-url', '--fork-url', '--private-key', '--private-keys', '--account', '--accounts',
  '--password', '--password-file', '--interactive', '--interactives', '--json', '--format-json',
  '--debug', '--dump', '--decode-internal', '--ledger', '--trezor', '--aws', '--gcp', '--turnkey',
  '--browser', '--etherscan-api-key', '--verifier-api-key', '--verify', '--verify-external',
];
// Prefix families: each member must be refused, with and without a value.
const FORBIDDEN_FAMILIES = [
  '--mnemonic', '--mnemonics', '--mnemonic-passphrases', '--mnemonic-derivation-paths', '--mnemonic-indexes',
  '--keystore', '--keystore-x',
  '--session', '--session-private-key', '--session-mnemonic', '--session-mnemonic-passphrase',
  '--session-keystore', '--session-account', '--session-password', '--session-password-file',
  '--session-interactive', '--session-ledger', '--session-trezor',
  '--tempo', '--tempo.session', '--tempo.sponsor-signer', '--sponsor-url', '--hd-paths',
  '--browser-port', '--verifier', '--verifier-url',
];
const FORBIDDEN_SHORT = ['-r', '-rhttp://127.0.0.1:1', '-l', '-t', '-i', '-vi'];
const FORBIDDEN_ENV = [
  'FOUNDRY_BROADCAST', 'ETH_KEYSTORE', 'ETH_KEYSTORE_ACCOUNT', 'ETH_PASSWORD', 'ETHERSCAN_API_KEY', 'VERIFIER_API_KEY',
  'TEMPO_SPONSOR_URL',
  // forge reads FOUNDRY_<key> and DAPP_<key>, in any letter case, as config, and eth_rpc_url there
  // wins over --rpc-url (review round 2 on #73).
  'FOUNDRY_ETH_RPC_URL', 'DAPP_ETH_RPC_URL', 'DAPP_TEST_ETH_RPC_URL', 'foundry_eth_rpc_url', 'Foundry_Eth_Rpc_Url',
  'FOUNDRY_PROFILE', 'FOUNDRY_CONFIG',
];
const ALLOWED = [['-vvv'], ['--gas-price', '1'], ['--timeout=5'], ['-j', '2']];

test('22 refusals: an .env beside the project, every forbidden flag spelling and env name', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const marker = path.join(dir, 'started');
    const bin = path.join(dir, 'forge');
    fs.writeFileSync(bin, `#!/bin/sh\ntouch '${marker}'\n`, { mode: 0o755 });
    const base = { target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin };
    // The project directory is injectable so that no real .env file is ever created: an entry
    // named .env (here a directory) is enough for the refusal.
    const project = path.join(dir, 'project');
    fs.mkdirSync(path.join(project, '.env'), { recursive: true });
    await assert.rejects(run({ ...base, projectDir: project }), /\.env/);
    const refused = async (what, extra) => {
      await assert.rejects(run({ ...base, ...extra }), TypeError, what);
    };
    for (const f of [...FORBIDDEN_LONG, ...FORBIDDEN_FAMILIES]) {
      await refused(f, { extraArgs: [f] });
      await refused(`${f}=0x01`, { extraArgs: [`${f}=0x01`] });
      await refused(`${f} x`, { extraArgs: ['-vv', f, 'x'] });
    }
    for (const f of FORBIDDEN_SHORT) await refused(f, { extraArgs: [f] });
    for (const name of FORBIDDEN_ENV) await refused(`env ${name}`, { env: { [name]: 'x' } });
    assert.equal(fs.existsSync(marker), false, 'a refused call started no process');
    for (const extraArgs of ALLOWED) {
      const r = await run({ ...base, extraArgs });
      assert.equal(r.code, 0, extraArgs.join(' '));
    }
    assert.equal(fs.existsSync(marker), true);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

// D1.3a (#67): allowlists. Forge keeps adding key-bearing flags and config variables (1.9.0 added the
// --session-* family; FOUNDRY_ETH_RPC_URL overrode --rpc-url, review round 2 on #73), so a flag or an
// environment name is refused unless it is listed.
const ALLOWED_ENV = [
  'TOKEN_NAME', 'TOKEN_SYMBOL', 'TOKEN_SUPPLY', 'RECOVERY_DELAY', 'TARGET_CHAIN_ID', 'TOKEN_ADDRESS',
  'WALKTHROUGH_MNEMONIC', 'WALKTHROUGH_GAS_TOPUP', 'WALKTHROUGH_STOP_AFTER', 'HOLDER_ADDRESS',
];
const ALLOWED_ARGS = [
  ['-v'], ['-vv'], ['-vvv'], ['-vvvv'], ['-vvvvv'], ['--legacy'], ['--gas-price', '1'], ['--gas-price=1'],
  ['--priority-gas-price', '1'], ['--gas-limit', '30000000'], ['--timeout', '5'], ['--timeout=5'],
  ['-j', '2'], ['--threads', '2'], ['--gas-estimate-multiplier', '130'],
  ['-vvvv', '--legacy'],
];
// Not on the list: flags forge has today that are harmless or not, flags it may add tomorrow, and
// malformed uses of the listed ones.
// Raw calldata for a public function of the script that takes the mnemonic (selector, then ABI-encoded
// arguments): --sig would run it as the top-level call and the trace would print the mnemonic.
const RAW_CALLDATA = `0x${'12345678'}${'00'.repeat(64)}`;
const NOT_LISTED_ARGS = [
  ['--evm-version', 'cancun'], ['--some-flag-forge-adds-next-year'], ['--skip-simulation'], ['--with-gas-price', '1'],
  ['--chain', '1'], ['--chain-id', '1'], ['--sender', '0x0000000000000000000000000000000000000001'],
  ['--unlocked'], ['--slow'], ['--resume'], ['--non-interactive'], ['--offline'], ['--ffi'], ['--root', '/'],
  ['--config-path', '/x'], ['--out', '/x'], ['--cache-path', '/x'], ['-vvvvvv'], ['-V'], ['-vq'], ['-vv=1'],
  ['--legacy=true'], ['--gas-price'], ['--sig'], ['--sig', '--json'], ['--sig', 'run()'], ['--sig=run()'], ['-vvvv', '--sig', 'run()', '--legacy'], ['--gas-price', '-1'], ['--gas-price', '--json'],
  ['x'], ['--sig', 'run()', 'extra'], ['--sig', RAW_CALLDATA], ['-j2'], ['--THREADS', '2'], ['-J', '2'], ['--'], ['-'], [''],
];
const NOT_LISTED_ENV = [
  'PATH', 'HOME', 'LD_PRELOAD', 'LD_LIBRARY_PATH', 'NODE_OPTIONS', 'RUST_LOG', 'RPC_URL', 'ETH_RPC_URL', 'SEPOLIA_RPC_URL',
  'WALKTHROUGH_OTHER', 'WALKTHROUGH_PRIVATE_KEY', 'TOKEN_NAME_2', 'walkthrough_mnemonic', 'Token_Name', 'PRIVATE_KEY',
  'MNEMONIC', 'ETH_FROM', 'ETHERSCAN_API_KEY_2', 'FOO',
];

test('22b allowlists: only the listed flags and environment names get through', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const marker = path.join(dir, 'started');
    const bin = path.join(dir, 'forge');
    fs.writeFileSync(bin, `#!/bin/sh\ntouch '${marker}'\n`, { mode: 0o755 });
    const base = { target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin };
    for (const extraArgs of NOT_LISTED_ARGS) {
      await assert.rejects(run({ ...base, extraArgs }), TypeError, `extraArgs ${JSON.stringify(extraArgs)}`);
    }
    for (const name of NOT_LISTED_ENV) {
      await assert.rejects(run({ ...base, env: { [name]: 'x' } }), TypeError, `env ${name}`);
    }
    assert.equal(fs.existsSync(marker), false, 'a refused call started no process');
    for (const extraArgs of ALLOWED_ARGS) {
      const r = await run({ ...base, extraArgs });
      assert.equal(r.code, 0, extraArgs.join(' '));
    }
    const r = await run({ ...base, env: Object.fromEntries(ALLOWED_ENV.map((k) => [k, 'x'])) });
    assert.equal(r.code, 0);
    assert.equal(fs.existsSync(marker), true);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code !== 'ESRCH'; } };
async function waitFor(fn, ms = 5000) {
  const end = Date.now() + ms;
  while (!fn() && Date.now() < end) await new Promise((r) => setTimeout(r, 25));
  return fn();
}
// A fake forge that records its pid and sleeps.
function sleepingForge(dir) {
  const bin = path.join(dir, 'forge');
  const pidFile = path.join(dir, 'pid');
  fs.writeFileSync(bin, `#!/bin/sh\necho $$ > '${pidFile}'\nexec sleep 60\n`, { mode: 0o755 });
  return { bin, pidFile };
}

test('23 a timeout rejects and kills forge', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const { bin, pidFile } = sleepingForge(dir);
    await assert.rejects(run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, timeoutMs: 700 }), /did not finish/);
    const pid = Number(fs.readFileSync(pidFile, 'utf8'));
    assert.ok(await waitFor(() => !alive(pid)), 'forge was killed');
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('24 forge is killed when the caller exits', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-bin-'));
  try {
    const { bin, pidFile } = sleepingForge(dir);
    const r = spawnSync(
      process.execPath,
      [path.join(__dirname, 'fixtures', 'exit-caller.cjs'), bin, pidFile],
      { encoding: 'utf8', timeout: 30000, env: { ...process.env, TMPDIR: dir, TEMP: dir, TMP: dir } },
    );
    assert.equal(r.status, 0, r.stderr);
    const pid = Number(fs.readFileSync(pidFile, 'utf8'));
    assert.ok(await waitFor(() => !alive(pid)), 'forge was killed on exit');
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('25 broadcast: false simulates, sends nothing and reads dry-run/run-latest.json', opts, async () => {
  const { c, sender } = await chain();
  const r = await run({ target: TARGET, rpcUrl: c.rpcUrl, sender, env: ENV });
  assert.equal(r.code, 0, out(r));
  assert.ok(fs.existsSync(path.join(r.broadcastDir, 'Deploy.s.sol', '31337', 'dry-run', 'run-latest.json')));
  assert.equal(r.run.transactions.length, 1);
  assert.equal(r.run.transactions[0].transactionType, 'CREATE');
  assert.equal(await nonce(c, sender), 0n);
});

test('26 cleanup: no temporary folders remain after deploy dry-run tests', () => {
  for (const d of removedDirs) assert.equal(fs.existsSync(d), false, d);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-cleanup-'));
  const env = { ...process.env, TMPDIR: tmp, TEMP: tmp, TMP: tmp };
  delete env.NODE_TEST_CONTEXT;
  try {
    const r = spawnSync(
      process.execPath,
      ['--test', '--test-name-pattern', '^2[0-4]', __filename],
      { encoding: 'utf8', timeout: 60000, env },
    );
    assert.equal(r.status, 0, `${r.stdout}\n${r.stderr}`);
    assert.match(r.stdout, /# pass 6\b/, `${r.stdout}\n${r.stderr}`);
    assert.deepEqual(fs.readdirSync(tmp).sort(), []);
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
});

test('27 concurrent broadcasts refuse clearly; broadcast:false, other scripts, and stale-lock reclaim work (#97)', async () => {
  const crypto = require('node:crypto');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dry-run-lock-'));
  const project = path.join(dir, 'project');
  fs.mkdirSync(project, { recursive: true });
  const savedTmp = process.env.TMPDIR;
  let firstPid = null;
  let first = null;
  try {
    process.env.TMPDIR = dir;
    const { bin, pidFile } = sleepingForge(dir);
    const fast = path.join(dir, 'fast-forge');
    const marker = path.join(dir, 'second-started');
    fs.writeFileSync(fast, `#!/bin/sh\ntouch '${marker}'\n`, { mode: 0o755 });
    const otherBin = path.join(dir, 'other-forge');
    fs.writeFileSync(otherBin, '#!/bin/sh\nexit 0\n', { mode: 0o755 });

    first = run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin, projectDir: project, broadcast: true, timeoutMs: 30000 });
    assert.ok(await waitFor(() => fs.existsSync(pidFile) && fs.readFileSync(pidFile, 'utf8').trim() !== ''), 'first forge started');
    firstPid = Number(fs.readFileSync(pidFile, 'utf8').trim());

    // Same script, same projectDir, broadcast: true -> refused clearly without spawning forge.
    await assert.rejects(
      run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin: fast, projectDir: project, broadcast: true }),
      /already running.*recovery state/i,
    );
    assert.equal(fs.existsSync(marker), false, 'refused concurrent run never spawned forge');

    // Non-broadcast run of the same script is unaffected by the active broadcast lock.
    const sim = await run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin: otherBin, projectDir: project, broadcast: false });
    assert.equal(sim.code, 0);

    // Different script in the same projectDir is not blocked.
    const other = await run({ target: 'script/Walkthrough.s.sol:Walkthrough', rpcUrl: 'http://127.0.0.1:8545', bin: otherBin, projectDir: project, broadcast: true });
    assert.equal(other.code, 0);

    // Stop the first forge and wait for its promise to settle.
    process.kill(firstPid, 'SIGKILL');
    await first;
    first = null;

    // Once released, a subsequent broadcast of the same script succeeds.
    const after = await run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin: otherBin, projectDir: project, broadcast: true });
    assert.equal(after.code, 0);

    // Compute the lock path matching acquireBroadcastLock for stale & corrupt lock checks.
    const key = crypto.createHash('sha256').update(`${fs.realpathSync(project)}\0Deploy.s.sol`).digest('hex').slice(0, 16);
    const lockPath = path.join(dir, `script-dry-run-lock-${key}.lock`);

    // A stale lock from a guaranteed-dead PID is reclaimed and cleaned up.
    const dead = spawnSync(process.execPath, ['-e', ''], { encoding: 'utf8' });
    assert.ok(Number.isInteger(dead.pid) && dead.pid > 0 && !alive(dead.pid), 'dead pid is not alive');
    fs.writeFileSync(lockPath, `${dead.pid}:stale-token\n`);
    const reclaimed = await run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin: otherBin, projectDir: project, broadcast: true });
    assert.equal(reclaimed.code, 0);
    assert.deepEqual(fs.readdirSync(dir).filter((n) => n.startsWith('script-dry-run-lock-')), []);

    // An empty/corrupt lock file fails closed with PID unknown.
    fs.writeFileSync(lockPath, '');
    await assert.rejects(
      run({ target: TARGET, rpcUrl: 'http://127.0.0.1:8545', bin: fast, projectDir: project, broadcast: true }),
      /PID unknown.*recovery state/i,
    );
    fs.rmSync(lockPath, { force: true });

    // No lock or reclaim file left behind in TMPDIR.
    assert.deepEqual(fs.readdirSync(dir).filter((n) => n.startsWith('script-dry-run-lock-')), []);
  } finally {
    if (firstPid !== null && alive(firstPid)) { try { process.kill(firstPid, 'SIGKILL'); } catch { /* gone */ } }
    if (first !== null) await first.catch(() => {});
    if (savedTmp === undefined) delete process.env.TMPDIR; else process.env.TMPDIR = savedTmp;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
