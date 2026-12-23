'use strict';
// Tests 1 to 11 of spec #82 (D1.3d): the Sepolia signing path (a Foundry keystore with --account,
// --password-file and --sender, no --unlocked) rehearsed on a local anvil chain. The only keys here
// are the public test mnemonic's (`abandon ... about`), anvil's own default accounts and a fixed test
// password: all public. The keystores and the password files are made in a fresh temporary folder
// and removed when the file is done; nothing is committed. Tests that need anvil, cast or forge skip
// as the other files do (the CI baseline counts skips, and CI has all three).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
const { spawn, spawnSync } = require('node:child_process');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'test-chain', 'index.cjs'));
const { runForgeScript, DEV_ADDRESSES } = require('../index.cjs');
const { secretNeedles, leaks, filesUnder } = require('./secrets.cjs');

const CONTRACTS = path.join(__dirname, '..', '..', '..', 'contracts');
const DEPLOY = 'script/Deploy.s.sol:Deploy';
const WALK = 'script/Walkthrough.s.sol:Walkthrough';
const CHECKS = 'script/Checks.s.sol:Checks';
const have = (bin) => spawnSync(bin, ['--version'], { encoding: 'utf8' }).status === 0;
const missing = ['anvil', 'cast', 'forge'].filter((b) => !have(b));
const opts = { skip: missing.length ? `${missing.join(', ')} not on PATH` : false, timeout: 900000 };
const MNEMONIC = 'abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about';
const JUNK = 'test test test test test test test test test test test junk'; // anvil's default mnemonic: public, not a dev account here
const PASSWORD = 'dry-run-test-password-7f3a9c'; // a fixed, public test value
const DEV7 = '0x593814d3309e2dF31D112824F0bb5aa7Cb0D7d47';
const HOLDER_INDEX = 7;
const DEPLOY_ENV = {
  TOKEN_NAME: 'Two Factor Token Dry Run',
  TOKEN_SYMBOL: 'TFTDRY',
  TOKEN_SUPPLY: '1000000000000000000000000',
  RECOVERY_DELAY: '172800',
  TARGET_CHAIN_ID: '31337',
};
const FIRST = ['holder-enroll', 'holder-to-alice', 'fund-alice', 'alice-enroll', 'alice-to-clare', 'fund-clare', 'clare-enroll',
  'clare-spends-all', 'fund-guardian', 'recovery-propose', 'recovery-veto', 'recovery-repropose'];
const SECOND = ['recovery-execute', 'alice-spends-new-device'];
const IDX = { holderDevice: 0, alice: 1, aliceDevice: 2, newDevice: 3, guardian: 4, clare: 5, clareDevice: 6 };
const SENDER_OF = {
  'holder-enroll': 'holder', 'holder-to-alice': 'holder', 'fund-alice': 'holder', 'alice-enroll': IDX.alice,
  'alice-to-clare': 'holder', 'fund-clare': 'holder', 'clare-enroll': IDX.clare, 'clare-spends-all': 'holder',
  'fund-guardian': 'holder', 'recovery-propose': IDX.guardian, 'recovery-veto': IDX.alice,
  'recovery-repropose': IDX.guardian, 'recovery-execute': 'holder', 'alice-spends-new-device': 'holder',
};
const WAITING = ['locked-transfer', 'two-factor-required', 'replay', 'expired', 'collision-enroll', 'collision-recovery', 'early-execute'];
const COMPLETE = ['locked-transfer', 'two-factor-required', 'replay', 'expired', 'collision-enroll', 'collision-recovery', 'revoked-device'];

// ---- scratch space: one temporary folder for the whole file, removed in test.after -----------------
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'signer-dryrun-'));
let counter = 0;
const fresh = (name) => { counter += 1; return path.join(scratch, `${counter}-${name}`); };
const freshDir = (name) => { const d = fresh(name); fs.mkdirSync(d); return d; };

const chains = [];
const servers = [];
const children = new Set();
const tmpDirs = [];
const track = (r) => { tmpDirs.push(r.broadcastDir); return r; };
test.after(async () => {
  for (const ch of children) { try { process.kill(-ch.pid, 'SIGKILL'); } catch { /* gone */ } }
  await Promise.all(chains.map((c) => c.stop()));
  await Promise.all(servers.map((s) => new Promise((r) => { s.close(r); s.closeAllConnections(); })));
  for (const d of tmpDirs) fs.rmSync(d, { recursive: true, force: true });
  fs.rmSync(scratch, { recursive: true, force: true });
});

const cast = (args) => spawnSync('cast', args, { encoding: 'utf8' });
const castOk = (args) => {
  const r = cast(args);
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
const addressOf = (i) => castOk(['wallet', 'address', '--mnemonic', MNEMONIC, '--mnemonic-index', String(i)]);
const call = (rpcUrl, to, sig, ...a) => castOk(['call', to, sig, ...a, '--rpc-url', rpcUrl]);
const out = (r) => `${r.stdout}\n${r.stderr}`;
const lower = (a) => a.toLowerCase();
const nonce = async (c, a) => BigInt(await c.request({ method: 'eth_getTransactionCount', params: [a, 'latest'] }));

// A keystore for `mnemonic`'s account `index`, and a password file, in their own fresh folder.
function makeSigner(mnemonic = MNEMONIC, index = HOLDER_INDEX, password = PASSWORD) {
  const dir = freshDir('keystore');
  castOk(['wallet', 'import', 'signer', '--mnemonic', mnemonic, '--mnemonic-index', String(index),
    '--keystore-dir', dir, '--unsafe-password', PASSWORD]);
  const passwordFile = path.join(dir, 'password');
  fs.writeFileSync(passwordFile, `${password}\n`, { mode: 0o600 });
  return { keystore: path.join(dir, 'signer'), passwordFile };
}

// anvil with its own default accounts (not the walkthrough's mnemonic): it holds none of the keys
// the walkthrough signs with. The holder, dev account 7, is funded; the actors start at 0 ether.
async function chain(options = {}) {
  const c = await startAnvil({ chainId: 31337, hardfork: 'osaka', ...options });
  chains.push(c);
  await c.request({ method: 'anvil_setBalance', params: [DEV7, '0x3635C9ADC5DEA00000'] });
  for (let i = 0; i < 7; i += 1) {
    assert.equal(BigInt(await c.request({ method: 'eth_getBalance', params: [addressOf(i), 'latest'] })), 0n, `actor ${i} starts at 0 ether`);
  }
  return c;
}

// A one-method JSON-RPC stub: eth_chainId answers `result`.
async function stub(result) {
  const server = http.createServer((req, res) => {
    req.resume();
    req.on('end', () => {
      res.setHeader('content-type', 'application/json');
      res.end(JSON.stringify({ jsonrpc: '2.0', id: 1, result }));
    });
  });
  servers.push(server);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${server.address().port}`;
}
async function unusedPort() {
  const s = net.createServer();
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  const { port } = s.address();
  await new Promise((r) => s.close(r));
  return port;
}

// Fake executables that record their arguments (one per line) and exit 0. `body` runs after.
function fake(name, body = '') {
  const file = fresh(name);
  const record = `${file}.argv`;
  fs.writeFileSync(file, `#!/bin/sh\nprintf '%s\\n' "$@" > '${record}'\npwd > '${record}.pwd'\nenv | cut -d= -f1 | sort > '${record}.env'\nenv | sort > '${record}.envfull'\n${body}\n`, { mode: 0o700 });
  return { bin: file, record, argv: () => (fs.existsSync(record) ? fs.readFileSync(record, 'utf8').split('\n').slice(0, -1) : null) };
}
const fakeCast = (address = DEV7) => fake('cast', `echo ${address}`);

// Every run's output and broadcast directory, for the secret scans (tests 2 and 9).
const seen = [];
const DEPLOY_RUN = (c, signer, more = {}) => runForgeScript({
  target: DEPLOY, rpcUrl: c.rpcUrl, broadcast: true, signer, env: DEPLOY_ENV, ...more,
});
async function deploy(c, signer, more = {}) {
  const r = track(await DEPLOY_RUN(c, signer, more));
  seen.push(r);
  assert.equal(r.code, 0, out(r));
  return r.run.transactions[0].contractAddress;
}
const walkEnv = (token) => ({ TOKEN_ADDRESS: token, TARGET_CHAIN_ID: '31337', WALKTHROUGH_MNEMONIC: MNEMONIC });
async function walk(c, signer, token, extraArgs = []) {
  const r = track(await runForgeScript({ target: WALK, rpcUrl: c.rpcUrl, broadcast: true, signer, env: walkEnv(token), extraArgs }));
  seen.push(r);
  return r;
}
async function checks(c, token) {
  const r = track(await runForgeScript({ target: CHECKS, rpcUrl: c.rpcUrl, env: { ...walkEnv(token), HOLDER_ADDRESS: DEV7 } }));
  seen.push(r);
  assert.equal(r.code, 0, out(r));
  const m = r.stdout.match(/passed: string "([^"]*)"/);
  assert.ok(m, `passed is returned: ${r.stdout}`);
  return m[1].split(' ').filter(Boolean);
}
const stepsOf = (r) => r.run.returns.steps.value.split(' ').filter(Boolean);
const statusOf = (r) => r.run.returns.status.value;

async function latestTimestamp(c) {
  const b = await c.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  return Number(BigInt(b.timestamp));
}
async function waitOut(c, token) {
  const lines = call(c.rpcUrl, token, 'pendingRecovery(address)(address,uint64)', addressOf(IDX.alice)).split('\n');
  const secs = Number(lines[1].split(' ')[0]) - (await latestTimestamp(c));
  await c.request({ method: 'evm_increaseTime', params: [Math.max(secs, 0)] });
  await c.request({ method: 'evm_mine', params: [] });
}
function assertSentBy(r, ids) {
  assert.equal(r.run.transactions.length, ids.length);
  assert.equal(r.run.receipts.length, ids.length);
  ids.forEach((id, i) => {
    assert.equal(r.run.receipts[i].status, '0x1', id);
    const want = SENDER_OF[id] === 'holder' ? DEV7 : addressOf(SENDER_OF[id]);
    assert.equal(lower(r.run.transactions[i].transaction.from), lower(want), `${id} is sent by its actor`);
  });
}

// The needles of the secret scan: the dev key, the seven actor keys (hex and decimal), the mnemonic
// (text and hex) and the keystore password (text and hex).
function needles() {
  const keys = [];
  for (let i = 0; i <= HOLDER_INDEX; i += 1) keys.push(castOk(['wallet', 'private-key', MNEMONIC, String(i)]).replace(/^0x/i, ''));
  assert.ok(keys.every((k) => /^[0-9a-fA-F]{64}$/.test(k)));
  return [...secretNeedles(MNEMONIC, keys), lower(PASSWORD), Buffer.from(PASSWORD, 'utf8').toString('hex')];
}
function scan(runs) {
  const haystacks = [];
  for (const r of runs) {
    haystacks.push(['stdout', r.stdout ?? ''], ['stderr', r.stderr ?? '']);
    for (const f of filesUnder(r.broadcastDir)) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  }
  for (const s of ['Deploy.s.sol', 'Walkthrough.s.sol']) {
    for (const f of filesUnder(path.join(CONTRACTS, 'cache', s))) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  }
  assert.ok(haystacks.some(([name]) => name.endsWith('run-latest.json')), 'a broadcast file was scanned');
  assert.ok(haystacks.some(([name]) => name.includes(`${path.sep}cache${path.sep}`)), 'forge\'s cache was scanned');
  assert.deepEqual(leaks(haystacks, needles()), []);
}

const ARGV = (rpcUrl, signer, address = DEV7, target = DEPLOY) => ['script', target, '--rpc-url', rpcUrl, '--non-interactive',
  '--broadcast', '--slow', '--account', signer.keystore, '--password-file', signer.passwordFile, '--sender', address];

// ---------------------------------------------------------------------------------------------------

test('1 arguments: forge gets exactly the keystore argument list; the sender form is unchanged', async () => {
  const rpcUrl = await stub('0x7a69');
  const signer = { keystore: path.join(scratch, 'ks-1'), passwordFile: path.join(scratch, 'pw-1') };
  fs.writeFileSync(signer.keystore, '{}');
  fs.writeFileSync(signer.passwordFile, 'x');
  const forge = fake('forge');
  const cst = fakeCast();
  const r = track(await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin, castBin: cst.bin }));
  assert.equal(r.code, 0);
  assert.deepEqual(forge.argv(), ARGV(rpcUrl, signer));
  // the address is resolved by cast, in a clean environment, from the temporary folder
  assert.deepEqual(cst.argv(), ['wallet', 'address', '--account', signer.keystore, '--password-file', signer.passwordFile]);
  // cast runs in a fresh folder of its own under the temporary directory (not the shared folder itself), removed afterwards
  const castCwd = fs.readFileSync(`${cst.record}.pwd`, 'utf8').trim();
  assert.equal(path.dirname(fs.realpathSync(path.dirname(castCwd)) + path.sep + path.basename(castCwd)), fs.realpathSync(os.tmpdir()));
  assert.match(path.basename(castCwd), /^script-dry-run-cast-/);
  assert.equal(fs.existsSync(castCwd), false, 'the folder is removed when cast exits');
  const names = fs.readFileSync(`${cst.record}.env`, 'utf8').split('\n').filter(Boolean);
  assert.deepEqual(names.filter((n) => !['PATH', 'HOME', 'PWD', 'SHLVL', '_', 'OLDPWD'].includes(n)), []);

  const forge2 = fake('forge');
  track(await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge2.bin, castBin: cst.bin, extraArgs: ['-vvvv'] }));
  assert.deepEqual(forge2.argv(), [...ARGV(rpcUrl, signer), '-vvvv']);

  // regression: the --unlocked --sender form
  const forge3 = fake('forge');
  const cast3 = fakeCast();
  track(await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, sender: DEV7, bin: forge3.bin, castBin: cast3.bin }));
  assert.deepEqual(forge3.argv(), ['script', DEPLOY, '--rpc-url', rpcUrl, '--non-interactive', '--broadcast', '--slow', '--unlocked', '--sender', DEV7]);
  assert.equal(cast3.argv(), null, 'cast is not used without a signer');
});

test('2 full flow on the keystore path: Deploy, Walkthrough, Checks, with no secret in any output', opts, async () => {
  const signer = makeSigner();
  const c = await chain();
  const token = await deploy(c, signer); // default verbosity, the runbook's flags

  const r1 = await walk(c, signer, token);
  assert.equal(r1.code, 0, out(r1));
  assert.equal(statusOf(r1), 'waiting');
  assert.deepEqual(stepsOf(r1), FIRST);
  assertSentBy(r1, FIRST);
  assert.deepEqual(await checks(c, token), WAITING);
  for (const i of [IDX.holderDevice, IDX.aliceDevice, IDX.newDevice, IDX.clareDevice]) {
    assert.equal(await nonce(c, addressOf(i)), 0n, `device ${i} sent nothing`);
  }

  await waitOut(c, token);
  const r2 = await walk(c, signer, token, ['-vvvv']);
  assert.equal(r2.code, 0, out(r2));
  assert.equal(statusOf(r2), 'complete');
  assert.deepEqual(stepsOf(r2), SECOND);
  assertSentBy(r2, SECOND);
  assert.deepEqual(await checks(c, token), COMPLETE);
  assert.equal(lower(call(c.rpcUrl, token, 'authenticatorOf(address)(address)', addressOf(IDX.alice))), lower(addressOf(IDX.newDevice)));

  assert.ok(seen.length >= 5);
  scan(seen);
});

test('3 a keystore that is not one of the ten dev accounts is refused before forge starts', opts, async () => {
  const signer = makeSigner(JUNK, 0); // anvil's account 0: public, but not a dev account here
  const c = await chain();
  const forge = fake('forge');
  await assert.rejects(
    runForgeScript({ target: DEPLOY, rpcUrl: c.rpcUrl, broadcast: true, signer, bin: forge.bin }),
    /not one of the public dev accounts/,
  );
  assert.equal(forge.argv(), null, 'forge was never started');
});

test('4 chain guard: a fork-like chain id and a dead RPC are refused before forge starts', opts, async () => {
  const signer = makeSigner();
  const forge = fake('forge');
  const fork = await chain({ chainId: 11155111 });
  await assert.rejects(
    runForgeScript({ target: DEPLOY, rpcUrl: fork.rpcUrl, broadcast: true, signer, bin: forge.bin }),
    /11155111/,
  );
  const dead = `http://127.0.0.1:${await unusedPort()}`;
  await assert.rejects(
    runForgeScript({ target: DEPLOY, rpcUrl: dead, broadcast: true, signer, bin: forge.bin }),
    /did not answer/,
  );
  assert.equal(forge.argv(), null, 'forge was never started');
});

test('5 option refusals happen before any process; a wrong password is "cannot open the keystore"', opts, async () => {
  const rpcUrl = 'http://127.0.0.1:9';
  const dir = freshDir('refusals');
  const ks = path.join(dir, 'ks');
  const pw = path.join(dir, 'pw');
  fs.writeFileSync(ks, '{}');
  fs.writeFileSync(pw, 'x');
  const dirOnly = path.join(dir, 'a-directory');
  fs.mkdirSync(dirOnly);
  const linkKs = path.join(dir, 'link-ks');
  const linkPw = path.join(dir, 'link-pw');
  fs.symlinkSync(ks, linkKs);
  fs.symlinkSync(pw, linkPw);
  const forge = fake('forge');
  const cst = fakeCast();
  const run = (o) => runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, bin: forge.bin, castBin: cst.bin, ...o });
  const good = { keystore: ks, passwordFile: pw };

  await assert.rejects(run({ signer: good, sender: DEV7 }), TypeError);
  await assert.rejects(run({ signer: good, broadcast: false }), TypeError);
  for (const bad of [null, 'x', [], 5, { ...good, extra: 1 }, { ...good, account: 'x' }]) {
    await assert.rejects(run({ signer: bad }), TypeError, JSON.stringify(bad));
  }
  await assert.rejects(run({ signer: { passwordFile: pw } }), TypeError);
  await assert.rejects(run({ signer: { keystore: 'ks', passwordFile: pw } }), TypeError);
  await assert.rejects(run({ signer: { keystore: ks } }), TypeError);
  await assert.rejects(run({ signer: { keystore: ks, passwordFile: 'pw' } }), TypeError);
  await assert.rejects(run({ signer: { keystore: ks, passwordFile: 7 } }), TypeError);
  await assert.rejects(run({ signer: { keystore: ks, passwordFile: pw }, castBin: '' }), TypeError);
  for (const keystore of [path.join(dir, 'missing'), dirOnly, linkKs]) {
    await assert.rejects(run({ signer: { keystore, passwordFile: pw } }), /keystore/, keystore);
  }
  for (const passwordFile of [path.join(dir, 'missing'), dirOnly, linkPw]) {
    await assert.rejects(run({ signer: { keystore: ks, passwordFile } }), /passwordFile/, passwordFile);
  }
  assert.equal(forge.argv(), null, 'forge never started');
  assert.equal(cst.argv(), null, 'cast never started');

  // a wrong password (the real cast) is "cannot open the keystore", and forge never starts
  const real = makeSigner();
  const wrong = path.join(freshDir('wrong'), 'password');
  fs.writeFileSync(wrong, 'not the password\n');
  await assert.rejects(
    runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer: { keystore: real.keystore, passwordFile: wrong }, bin: forge.bin }),
    (e) => /cannot open the keystore/.test(e.message) && !e.message.includes(PASSWORD) && !e.message.includes('not the password'),
  );
  assert.equal(forge.argv(), null);
});

test('6 the allowlists still hold with a signer', async () => {
  const rpcUrl = await stub('0x7a69');
  const signer = { keystore: path.join(scratch, 'ks-6'), passwordFile: path.join(scratch, 'pw-6') };
  fs.writeFileSync(signer.keystore, '{}');
  fs.writeFileSync(signer.passwordFile, 'x');
  const forge = fake('forge');
  const cst = fakeCast();
  const run = (o) => runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin, castBin: cst.bin, ...o });
  const flags = ['--private-key', '--private-keys', '--mnemonic', '--mnemonics', '--mnemonic-passphrase', '--mnemonic-index',
    '--keystore', '--account', '--password', '--password-file', '--sender', '--unlocked', '--sig', '--ledger', '--trezor', '--aws', '--gcp',
    '--session-private-key', '--json', '--format-json', '--debug', '--dump', '--decode-internal'];
  for (const f of flags) {
    await assert.rejects(run({ extraArgs: [f] }), TypeError, f);
    await assert.rejects(run({ extraArgs: [`${f}=x`] }), TypeError, `${f}=x`);
    await assert.rejects(run({ extraArgs: [f, 'x'] }), TypeError, `${f} x`);
  }
  for (const name of ['ETH_KEYSTORE', 'ETH_KEYSTORE_ACCOUNT', 'ETH_PASSWORD', 'eth_keystore', 'Eth_Keystore_Account', 'eth_password']) {
    await assert.rejects(run({ env: { [name]: 'x' } }), TypeError, name);
  }
  assert.equal(forge.argv(), null);
  assert.equal(cst.argv(), null);
  await assert.rejects(run({ extraArgs: ['--start-fresh=x'] }), TypeError);
  assert.equal(forge.argv(), null);
  const r = track(await run({ extraArgs: ['--start-fresh'] }));
  assert.equal(r.code, 0);
  assert.deepEqual(forge.argv(), [...ARGV(rpcUrl, signer), '--start-fresh']);
});

test('7 without a password file and without a terminal, forge fails after the simulation and sends nothing', opts, async () => {
  const signer = makeSigner();
  const c = await chain();
  const before = await nonce(c, DEV7);
  const broadcastDir = freshDir('broadcast');
  const env = { PATH: process.env.PATH, HOME: process.env.HOME, FOUNDRY_BROADCAST: broadcastDir, ...DEPLOY_ENV };
  const r = spawnSync('forge', ['script', DEPLOY, '--rpc-url', c.rpcUrl, '--non-interactive', '--broadcast', '--slow',
    '--account', signer.keystore, '--sender', DEV7], { cwd: CONTRACTS, env, stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', timeout: 300000 });
  assert.notEqual(r.status, 0);
  assert.ok(out(r).includes('os error 6'), out(r));
  assert.equal(await nonce(c, DEV7), before, 'nothing was sent');
  scan([{ stdout: r.stdout, stderr: r.stderr, broadcastDir }]);
  // the failed run does not block the next one
  const token = await deploy(c, signer);
  assert.match(token, /^0x[0-9a-fA-F]{40}$/);
});

test('8 without a password file, in a terminal, forge waits at the keystore password prompt', { ...opts, skip: opts.skip || (have('script') ? false : 'script (util-linux) not on PATH') }, async () => {
  const signer = makeSigner();
  const c = await chain();
  const before = await nonce(c, DEV7);
  const broadcastDir = freshDir('broadcast');
  const q = (s) => `'${s.replace(/'/g, "'\\''")}'`;
  const cmd = ['forge', 'script', DEPLOY, '--rpc-url', c.rpcUrl, '--non-interactive', '--broadcast', '--slow',
    '--account', signer.keystore, '--sender', DEV7].map(q).join(' ');
  const env = { PATH: process.env.PATH, HOME: process.env.HOME, FOUNDRY_BROADCAST: broadcastDir, ...DEPLOY_ENV };
  const child = spawn('script', ['-qec', cmd, '/dev/null'], { cwd: CONTRACTS, env, stdio: ['pipe', 'pipe', 'pipe'], detached: true });
  children.add(child);
  let text = '';
  child.stdout.on('data', (d) => { text += d; });
  child.stderr.on('data', (d) => { text += d; });
  const exited = new Promise((r) => child.once('close', r));
  try {
    const deadline = Date.now() + 240000;
    while (!text.includes('Enter keystore password:') && Date.now() < deadline && child.exitCode === null) {
      await new Promise((r) => setTimeout(r, 100));
    }
    assert.ok(text.includes('Enter keystore password:'), text);
    assert.equal(await nonce(c, DEV7), before, 'nothing was sent while it waits');
  } finally {
    try { process.kill(-child.pid, 'SIGKILL'); } catch { /* gone */ }
    await exited;
    children.delete(child);
  }
  scan([{ stdout: text, stderr: '', broadcastDir }]);
});

test('9 interrupted on the keystore path: the killed run, the refusal, --start-fresh, then complete', opts, async () => {
  const signer = makeSigner();
  const c = await chain();
  const token = await deploy(c, signer);
  const recovery = path.join(CONTRACTS, 'cache', 'Walkthrough.s.sol', '31337', 'run-latest.json.recovery.json');
  const run = (extraArgs, timeoutMs) => runForgeScript({
    target: WALK, rpcUrl: c.rpcUrl, broadcast: true, signer, env: walkEnv(token), extraArgs, timeoutMs,
  });
  try {
    // With automine off forge sends the first transaction and waits for ever: the timeout kills it.
    await c.request({ method: 'evm_setAutomine', params: [false] });
    let killed;
    try { await run([], 60000); } catch (e) { killed = e; }
    assert.ok(killed instanceof Error && /did not finish/.test(killed.message), 'the run timed out');
    assert.equal(typeof killed.broadcastDir, 'string');
    tmpDirs.push(killed.broadcastDir);
    const file = path.join(killed.broadcastDir, 'Walkthrough.s.sol', '31337', 'run-latest.json');
    const left = JSON.parse(fs.readFileSync(file, 'utf8'));
    assert.equal(left.transactions.length, FIRST.length);
    assert.match(left.transactions[0].hash, /^0x[0-9a-f]{64}$/);
    assert.equal(lower(left.transactions[0].transaction.from), lower(DEV7));
    assert.equal(left.receipts.length, 0, 'no receipt');
    assert.ok(left.transactions.slice(1).every((t) => t.hash === null), 'the others were never sent');
    assert.deepEqual(left.pending, [left.transactions[0].hash]);
    seen.push({ stdout: '', stderr: '', broadcastDir: killed.broadcastDir });

    await c.request({ method: 'evm_mine', params: [] });
    await c.request({ method: 'evm_setAutomine', params: [true] });
    // any FOUNDRY_BROADCAST folder is refused, until --start-fresh
    const refused = track(await run([], 300000));
    seen.push(refused);
    assert.notEqual(refused.code, 0);
    assert.ok(out(refused).includes('unfinished operations'), out(refused));
    const r1 = track(await run(['--start-fresh'], 300000));
    seen.push(r1);
    assert.equal(r1.code, 0, out(r1));
    assert.equal(statusOf(r1), 'waiting');
    assert.equal(stepsOf(r1)[0], 'holder-to-alice');
    assert.equal(stepsOf(r1).at(-1), 'recovery-repropose');
    await waitOut(c, token);
    const r2 = track(await run(['-vvvv'], 300000));
    seen.push(r2);
    assert.equal(r2.code, 0, out(r2));
    assert.equal(statusOf(r2), 'complete');
    assert.deepEqual(stepsOf(r2), SECOND);
    // nothing unfinished is left behind: one more run is not refused, and sends nothing
    const r3 = track(await run([], 300000));
    seen.push(r3);
    assert.equal(r3.code, 0, out(r3));
    assert.match(r3.stdout, /status: string "complete"/);
    assert.equal(r3.run, null, 'no transaction sent');
    scan(seen);
  } finally {
    await c.request({ method: 'evm_setAutomine', params: [true] }).catch(() => {});
    fs.rmSync(recovery, { force: true });
  }
});

test('10 DEV_ADDRESSES is the ten addresses of the public mnemonic, in order, frozen', opts, () => {
  assert.equal(DEV_ADDRESSES.length, 10);
  assert.ok(Object.isFrozen(DEV_ADDRESSES));
  for (let i = 0; i < 10; i += 1) assert.equal(DEV_ADDRESSES[i], addressOf(i));
});

test('11 a timeout rejection carries broadcastDir, the folder exists and the child was killed', async () => {
  const pidFile = fresh('pid');
  const forge = fake('forge', `echo $$ > '${pidFile}'\nexec sleep 60`);
  let error;
  try {
    await runForgeScript({ target: DEPLOY, rpcUrl: 'http://127.0.0.1:9', bin: forge.bin, timeoutMs: 1500 });
  } catch (e) { error = e; }
  assert.ok(error instanceof Error);
  assert.match(error.message, /did not finish/);
  assert.equal(typeof error.broadcastDir, 'string');
  tmpDirs.push(error.broadcastDir);
  assert.ok(fs.statSync(error.broadcastDir).isDirectory());
  const pid = Number(fs.readFileSync(pidFile, 'utf8').trim());
  let alive = true;
  for (let i = 0; i < 40 && alive; i += 1) {
    try { process.kill(pid, 0); await new Promise((r) => setTimeout(r, 50)); } catch { alive = false; }
  }
  assert.equal(alive, false, 'the child is gone');
});

test('12 the checked options are copied: changing env, extraArgs and signer after the call changes nothing', async () => {
  const rpcUrl = await stub('0x7a69');
  const dir = freshDir('mutate');
  const signer = { keystore: path.join(dir, 'ks'), passwordFile: path.join(dir, 'pw') };
  const other = path.join(dir, 'other');
  for (const f of [signer.keystore, signer.passwordFile, other]) fs.writeFileSync(f, 'x');
  const forge = fake('forge');
  // the window: cast takes a moment, as decrypting a real keystore does
  const slowCast = fake('slowcast', `sleep 1\necho ${DEV7}`);
  const env = { ...DEPLOY_ENV };
  const extraArgs = ['-v'];
  const p = runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, env, extraArgs, bin: forge.bin, castBin: slowCast.bin });
  env.FOUNDRY_ETH_RPC_URL = 'http://127.0.0.1:1';
  env.TARGET_CHAIN_ID = '11155111';
  extraArgs.push('--json', '--private-key', `0x${'11'.repeat(32)}`);
  signer.keystore = other;
  signer.passwordFile = other;
  track(await p);
  assert.deepEqual(forge.argv(), [...ARGV(rpcUrl, { keystore: path.join(dir, 'ks'), passwordFile: path.join(dir, 'pw') }), '-v']);
  const seenEnv = fs.readFileSync(`${forge.record}.envfull`, 'utf8');
  assert.ok(!seenEnv.includes('FOUNDRY_ETH_RPC_URL'), 'the later variable never reached forge');
  assert.match(seenEnv, /^TARGET_CHAIN_ID=31337$/m);
  assert.ok(!seenEnv.includes('11111111'), 'no later key');
});

test('13 cast does not run from the shared temporary folder: a planted cast is not executed', opts, async () => {
  const tmp = freshDir('shared-tmp');
  const marker = path.join(tmp, 'planted-ran');
  fs.writeFileSync(path.join(tmp, 'cast'), `#!/bin/sh\ntouch '${marker}'\necho ${DEV7}\n`, { mode: 0o700 });
  fs.writeFileSync(path.join(tmp, '.env'), 'ETH_KEYSTORE=/nonexistent\n');
  const rpcUrl = await stub('0x7a69');
  const signer = makeSigner();
  const forge = fake('forge');
  const saved = { TMPDIR: process.env.TMPDIR, PATH: process.env.PATH };
  try {
    process.env.TMPDIR = tmp;
    process.env.PATH = `:${saved.PATH}`; // an empty PATH entry: the current directory
    const r = await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin });
    tmpDirs.push(r.broadcastDir);
    assert.equal(r.code, 0);
  } finally {
    for (const [k, v] of Object.entries(saved)) { if (v === undefined) delete process.env[k]; else process.env[k] = v; }
  }
  assert.equal(fs.existsSync(marker), false, 'the planted cast did not run');
  assert.deepEqual(forge.argv(), ARGV(rpcUrl, signer));
  assert.deepEqual(fs.readdirSync(tmp).filter((n) => n.startsWith('script-dry-run-cast-')), [], 'the cast folder is removed');
  // a relative castBin is refused before anything runs
  for (const castBin of ['./cast', 'bin/cast', '../cast']) {
    await assert.rejects(runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin, castBin }), TypeError, castBin);
  }
});

test('14 the defensive branches: chain-id shape, redirects, a silent RPC, cast failures, cast stderr, the .env order', { timeout: 30000 }, async () => {
  const dir = freshDir('defensive');
  const signer = { keystore: path.join(dir, 'ks'), passwordFile: path.join(dir, 'pw') };
  for (const f of Object.values(signer)) fs.writeFileSync(f, 'x');
  const forge = fake('forge');
  const cst = fakeCast();
  const go = (rpcUrl, extra = {}) => runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin, castBin: cst.bin, ...extra });

  // chain id of the wrong shape
  for (const result of ['nope', '0x', 5, null]) await assert.rejects(go(await stub(result)), /did not answer eth_chainId with a chain id/, String(result));
  // a redirect is not followed
  const target = await stub('0x7a69');
  const redirect = http.createServer((req, res) => { req.resume(); res.writeHead(307, { location: target }); res.end(); });
  servers.push(redirect);
  await new Promise((r) => redirect.listen(0, '127.0.0.1', r));
  await assert.rejects(go(`http://127.0.0.1:${redirect.address().port}`), /did not answer/);
  // an RPC that never answers: the 10 s timeout
  const silent = http.createServer((req) => { req.resume(); });
  servers.push(silent);
  await new Promise((r) => silent.listen(0, '127.0.0.1', r));
  const t0 = Date.now();
  await assert.rejects(go(`http://127.0.0.1:${silent.address().port}`), /did not answer/);
  const elapsed = Date.now() - t0;
  assert.ok(elapsed < 20000, `silent RPC took ${elapsed} ms, expected the 10 s fetch timeout`);
  assert.equal(forge.argv(), null, 'forge never started');

  // cast: a non-zero exit after printing a dev address, and output that is not an address
  const rpcUrl = await stub('0x7a69');
  await assert.rejects(go(rpcUrl, { castBin: fake('cast', `echo ${DEV7}\nexit 1`).bin }), /cannot open the keystore/);
  await assert.rejects(go(rpcUrl, { castBin: fake('cast', 'echo not-an-address').bin }), /cannot open the keystore/);
  await assert.rejects(go(rpcUrl, { castBin: fake('cast', `echo ${DEV7}extra`).bin }), /cannot open the keystore/);
  assert.equal(forge.argv(), null);

  // cast's stderr is never inherited: run in a child node so that its stderr can be read
  const noisy = fake('cast', `echo CAST-STDERR-MARKER >&2\nexit 1`);
  const code = `require(${JSON.stringify(path.join(__dirname, '..', 'index.cjs'))}).runForgeScript(${JSON.stringify({
    target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge.bin, castBin: noisy.bin,
  })}).catch((e) => console.log(e.message));`;
  const child = spawnSync(process.execPath, ['-e', code], { encoding: 'utf8', timeout: 60000 });
  assert.equal(child.status, 0, child.stderr);
  assert.ok(!`${child.stdout}${child.stderr}`.includes('CAST-STDERR-MARKER'), 'cast stderr did not reach the caller');
  assert.match(child.stdout, /cannot open the keystore/);

  // the signer checks come before the .env refusal, which comes before forge
  const project = freshDir('project');
  fs.writeFileSync(path.join(project, '.env'), '');
  const otherCast = fakeCast('0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266'); // anvil account 0
  await assert.rejects(go(rpcUrl, { projectDir: project, castBin: otherCast.bin }), /not one of the public dev accounts/);
  await assert.rejects(go(rpcUrl, { projectDir: project }), /\.env exists/);
  assert.equal(forge.argv(), null, 'forge never started');
});

test('15 hardening (#88): getters on extraArgs/signer cannot bypass checks; sync spawn error removes cast folder', async () => {
  const rpcUrl = await stub('0x7a69');
  const dir = freshDir('hardening');
  const signer = { keystore: path.join(dir, 'ks'), passwordFile: path.join(dir, 'pw') };
  const other = path.join(dir, 'other');
  for (const f of [signer.keystore, signer.passwordFile, other]) fs.writeFileSync(f, 'x');
  const cst = fakeCast();

  // 1a. A getter on extraArgs whose second read returns an object with a mutating toString must not pass --json.
  const forge1 = fake('forge1');
  let extraReads = 0;
  let toStrCalls = 0;
  const tricky = { toString() { toStrCalls += 1; return toStrCalls === 1 ? '-v' : '--json'; } };
  const extraArgs = [];
  Object.defineProperty(extraArgs, 0, {
    enumerable: true,
    get() { extraReads += 1; return extraReads === 1 ? '-v' : tricky; },
  });
  extraArgs.length = 1;
  track(await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, extraArgs, bin: forge1.bin, castBin: cst.bin }));
  assert.equal(extraReads, 1, 'extraArgs element was read only once');
  assert.equal(toStrCalls, 0, 'second-read object never reached check or spawn');
  assert.deepEqual(forge1.argv(), [...ARGV(rpcUrl, signer), '-v']);

  // 1b. A getter on signer.keystore changing after the first read must not swap the keystore path.
  const forge2 = fake('forge2');
  let ksReads = 0;
  const evilSigner = { passwordFile: signer.passwordFile };
  Object.defineProperty(evilSigner, 'keystore', {
    enumerable: true,
    get() { ksReads += 1; return ksReads <= 2 ? signer.keystore : other; },
  });
  track(await runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer: evilSigner, bin: forge2.bin, castBin: cst.bin }));
  assert.equal(ksReads, 1, 'signer.keystore was read only once');
  assert.deepEqual(forge2.argv(), ARGV(rpcUrl, signer));

  // 2. A synchronous throw from spawn (NUL byte in castBin) must reject cleanly and remove the cast temp folder.
  const forge3 = fake('forge3');
  const tmp = freshDir('sync-spawn');
  const savedTmp = process.env.TMPDIR;
  try {
    process.env.TMPDIR = tmp;
    await assert.rejects(
      runForgeScript({ target: DEPLOY, rpcUrl, broadcast: true, signer, bin: forge3.bin, castBin: '/nonexistent/cast\0' }),
      /cannot open the keystore/,
    );
  } finally {
    if (savedTmp === undefined) delete process.env.TMPDIR; else process.env.TMPDIR = savedTmp;
  }
  assert.equal(forge3.argv(), null, 'forge never started');
  assert.deepEqual(fs.readdirSync(tmp).filter((n) => n.startsWith('script-dry-run-cast-')), [], 'cast folder removed on sync spawn throw');
});
