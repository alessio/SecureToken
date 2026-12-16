'use strict';
// Dry-run tests 14 to 19 of spec #67 (D1.3a), plus tests 20 to 22 for the checks the spec lists but
// does not number: the Walkthrough script against a real local anvil chain, run through
// runForgeScript. Deploy runs first, as in D1.1 test 14. Skipped when anvil, cast or forge is not on
// PATH (CI installs Foundry v1.9.0, and the baseline counts skips). The mnemonic is the public
// BIP-39 test mnemonic, never a real one. Every walkthrough run here is at -vvvv.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'test-chain', 'index.cjs'));
const { runForgeScript } = require('../index.cjs');

const CONTRACTS = path.join(__dirname, '..', '..', '..', 'contracts');
const DEPLOY = 'script/Deploy.s.sol:Deploy';
const WALK = 'script/Walkthrough.s.sol:Walkthrough';
const have = (bin) => spawnSync(bin, ['--version'], { encoding: 'utf8' }).status === 0;
const missing = ['anvil', 'cast', 'forge'].filter((b) => !have(b));
const opts = { skip: missing.length ? `${missing.join(', ')} not on PATH` : false, timeout: 900000 };
const MNEMONIC = 'abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about';
// anvil is started with the walkthrough's own public test mnemonic and 8 accounts: forge's --unlocked
// sends every transaction through the RPC, so anvil must hold the keys of the derived actors
// (accounts 0 to 6, the same path m/44'/60'/0'/0/<index>) as well as the holder's (account 7, which is
// not an actor). Spec #67 says accounts: 2; with that anvil forge fails with "No Signer available".
const CHAIN = { chainId: 31337, hardfork: 'osaka', accounts: 8, balance: 1000, mnemonic: MNEMONIC };
const HOLDER_ACCOUNT = 7;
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
// The actors, by derivation index; the holder is the deployer and broadcast sender (anvil account 7, HOLDER_ACCOUNT).
const IDX = { holderDevice: 0, alice: 1, aliceDevice: 2, newDevice: 3, guardian: 4, clare: 5, clareDevice: 6 };
const SENDER_OF = {
  'holder-enroll': 'holder', 'holder-to-alice': 'holder', 'fund-alice': 'holder', 'alice-enroll': IDX.alice,
  'alice-to-clare': 'holder', 'fund-clare': 'holder', 'clare-enroll': IDX.clare, 'clare-spends-all': 'holder',
  'fund-guardian': 'holder', 'recovery-propose': IDX.guardian, 'recovery-veto': IDX.alice,
  'recovery-repropose': IDX.guardian, 'recovery-execute': 'holder', 'alice-spends-new-device': 'holder',
};

const chains = [];
async function chain() {
  const c = await startAnvil(CHAIN);
  chains.push(c);
  const accounts = await c.request({ method: 'eth_accounts' });
  const sender = accounts[HOLDER_ACCOUNT];
  // The actors start with no ether, as on Sepolia, so that the top-up steps are needed.
  for (let i = 0; i < 7; i += 1) await c.request({ method: 'anvil_setBalance', params: [accounts[i], '0x0'] });
  return { c, sender };
}
// Every run's broadcast directory, removed when the file is done (test 18 scans the walkthrough runs first).
const tmpDirs = [];
const track = (r) => { tmpDirs.push(r.broadcastDir); return r; };
test.after(async () => {
  await Promise.all(chains.map((c) => c.stop()));
  for (const d of tmpDirs) fs.rmSync(d, { recursive: true, force: true });
});

const cast = (args) => spawnSync('cast', args, { encoding: 'utf8' });
const castOk = (args) => {
  const r = cast(args);
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
const addressOf = (i) => castOk(['wallet', 'address', '--mnemonic', MNEMONIC, '--mnemonic-index', String(i)]);
const call = (rpcUrl, to, sig, ...a) => castOk(['call', to, sig, ...a, '--rpc-url', rpcUrl]);
const nonce = async (c, a) => BigInt(await c.request({ method: 'eth_getTransactionCount', params: [a, 'latest'] }));
const out = (r) => `${r.stdout}\n${r.stderr}`;
const lower = (a) => a.toLowerCase();

// Every walkthrough run's output and broadcast directory, for the secret scan (test 18).
const seen = [];

async function deploy(c, sender) {
  const r = track(await runForgeScript({ target: DEPLOY, rpcUrl: c.rpcUrl, sender, broadcast: true, env: DEPLOY_ENV }));
  assert.equal(r.code, 0, out(r));
  return r.run.transactions[0].contractAddress;
}

function walkEnv(token, extra = {}) {
  return { TOKEN_ADDRESS: token, TARGET_CHAIN_ID: '31337', WALKTHROUGH_MNEMONIC: MNEMONIC, ...extra };
}

async function walk(c, sender, token, extra = {}, more = {}) {
  const r = track(await runForgeScript({
    target: WALK, rpcUrl: c.rpcUrl, sender, broadcast: true, env: walkEnv(token, extra), extraArgs: ['-vvvv'], ...more,
  }));
  seen.push(r);
  return r;
}

const stepsOf = (r) => r.run.returns.steps.value.split(' ').filter(Boolean);
const statusOf = (r) => r.run.returns.status.value;

async function latestTimestamp(c) {
  const b = await c.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  return Number(BigInt(b.timestamp));
}
// The chain's pendingRecovery(alice).executeAfter: the simulation's clock runs a little behind the
// chain's, so the script's resumeAt can be a few seconds early; the chain is the authority.
function executeAfter(c, token) {
  const lines = call(c.rpcUrl, token, 'pendingRecovery(address)(address,uint64)', addressOf(IDX.alice)).split('\n');
  return Number(lines[1].split(' ')[0]);
}
async function waitOut(c, token) {
  const secs = executeAfter(c, token) - (await latestTimestamp(c));
  await c.request({ method: 'evm_increaseTime', params: [Math.max(secs, 0)] });
  await c.request({ method: 'evm_mine', params: [] });
}

async function counts(c, sender) {
  return Promise.all([sender, addressOf(IDX.alice), addressOf(IDX.clare), addressOf(IDX.guardian)].map((a) => nonce(c, a)));
}

async function assertDevicesNeverSend(c) {
  for (const i of [IDX.holderDevice, IDX.aliceDevice, IDX.newDevice, IDX.clareDevice]) {
    assert.equal(await nonce(c, addressOf(i)), 0n, `device ${i} sent nothing`);
    assert.equal(BigInt(await c.request({ method: 'eth_getBalance', params: [addressOf(i), 'latest'] })), 0n, `device ${i} was never funded`);
  }
}

// Every transaction of `r` is for the step ids in `ids`, in order, each sent by its actor, status 0x1.
function assertSentBy(r, ids, sender) {
  assert.equal(r.run.transactions.length, ids.length);
  assert.equal(r.run.receipts.length, ids.length);
  ids.forEach((id, i) => {
    assert.equal(r.run.receipts[i].status, '0x1', id);
    const want = SENDER_OF[id] === 'holder' ? sender : addressOf(SENDER_OF[id]);
    assert.equal(lower(r.run.transactions[i].transaction.from), lower(want), `${id} is sent by its actor`);
  });
}

function assertFirstRun(r, sender) {
  assert.equal(r.code, 0, out(r));
  assert.equal(statusOf(r), 'waiting');
  assert.deepEqual(stepsOf(r), FIRST);
  assertSentBy(r, FIRST, sender);
}

function assertFinalRoles(c, token, sender) {
  assert.equal(lower(call(c.rpcUrl, token, 'authenticatorOf(address)(address)', addressOf(IDX.alice))), lower(addressOf(IDX.newDevice)));
  assert.equal(lower(call(c.rpcUrl, token, 'authenticatorOf(address)(address)', sender)), lower(addressOf(IDX.holderDevice)));
  assert.equal(lower(call(c.rpcUrl, token, 'authenticatorOf(address)(address)', addressOf(IDX.clare))), lower(addressOf(IDX.clareDevice)));
  const bal = (a) => call(c.rpcUrl, token, 'balanceOf(address)(uint256)', a).split(' ')[0];
  assert.equal(bal(sender), '999901000000000000000000'); // supply - 99e18
  assert.equal(bal(addressOf(IDX.alice)), '99000000000000000000');
  assert.equal(bal(addressOf(IDX.clare)), '0');
  assert.equal(call(c.rpcUrl, token, 'vetoCount(address)(uint8)', addressOf(IDX.alice)), '0');
}

test('14 run 1: every step before the wait, each sent by its actor, every receipt status 0x1', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  const r = await walk(c, sender, token);
  assertFirstRun(r, sender);
  await assertDevicesNeverSend(c);
  // the default top-up is 0.01 ether
  const fund = r.run.transactions[FIRST.indexOf('fund-alice')].transaction;
  assert.equal(BigInt(fund.value), 10n ** 16n);
  assert.equal(call(c.rpcUrl, token, 'vetoCount(address)(uint8)', addressOf(IDX.alice)), '1');
  assert.match(r.stdout, /resume after \d+ \(\d+ s from now\)/);
});

test('15 run 2 before the wait: nothing is sent', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  assertFirstRun(await walk(c, sender, token), sender);
  const before = await counts(c, sender);
  const r = await walk(c, sender, token);
  assert.equal(r.code, 0, out(r));
  assert.match(r.stdout, /== Return ==[\s\S]*status: string "waiting"/);
  assert.equal(r.run, null, 'no transaction, so no run-latest.json');
  assert.deepEqual(await counts(c, sender), before);
});

test('16 run 3 after the wait: the second part, and Alice is on the new device', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  assertFirstRun(await walk(c, sender, token), sender);
  await waitOut(c, token);
  const r = await walk(c, sender, token);
  assert.equal(r.code, 0, out(r));
  assert.deepEqual(stepsOf(r), SECOND);
  assert.equal(statusOf(r), 'complete');
  assertSentBy(r, SECOND, sender);
  assert.equal(lower(call(c.rpcUrl, token, 'authenticatorOf(address)(address)', addressOf(IDX.alice))), lower(addressOf(IDX.newDevice)));
  assertFinalRoles(c, token, sender);
});

test('17 interrupted on chain: stopping after recovery-propose, then the rest, gives the same result', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  const r1 = await walk(c, sender, token, { WALKTHROUGH_STOP_AFTER: 'recovery-propose' });
  assert.equal(r1.code, 0, out(r1));
  assert.equal(statusOf(r1), 'stopped');
  assert.equal(stepsOf(r1).at(-1), 'recovery-propose');
  const r2 = await walk(c, sender, token);
  assert.equal(r2.code, 0, out(r2));
  assert.equal(statusOf(r2), 'waiting');
  await waitOut(c, token);
  const r3 = await walk(c, sender, token);
  assert.equal(r3.code, 0, out(r3));
  assert.equal(statusOf(r3), 'complete');
  assert.deepEqual([...stepsOf(r1), ...stepsOf(r2), ...stepsOf(r3)], [...FIRST, ...SECOND]);
  assertSentBy(r1, stepsOf(r1), sender);
  assertSentBy(r2, stepsOf(r2), sender);
  assertSentBy(r3, stepsOf(r3), sender);
  assertFinalRoles(c, token, sender);
});

function filesUnder(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile()).map((e) => path.join(e.parentPath ?? e.path, e.name));
}

test('18 no secret in any output: stdout, stderr, the broadcast files and forge\'s cache', opts, async () => {
  // its own flow, so that it holds when run alone; every run of tests 14 to 17 is in `seen` too
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  assertFirstRun(await walk(c, sender, token), sender);
  await walk(c, sender, token);
  await waitOut(c, token);
  assert.equal(statusOf(await walk(c, sender, token)), 'complete');

  const keys = [];
  for (let i = 0; i < 7; i += 1) keys.push(castOk(['wallet', 'private-key', MNEMONIC, String(i)]).replace(/^0x/i, ''));
  assert.ok(keys.every((k) => /^[0-9a-fA-F]{64}$/.test(k)));
  const needles = secretNeedles(keys);
  const haystacks = [];
  for (const r of seen) {
    haystacks.push(['stdout', r.stdout], ['stderr', r.stderr]);
    for (const f of filesUnder(r.broadcastDir)) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  }
  const cacheFiles = filesUnder(path.join(CONTRACTS, 'cache', 'Walkthrough.s.sol'));
  for (const f of cacheFiles) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  assert.ok(seen.length >= 3, 'the scan covers every run');
  assert.ok(haystacks.some(([name]) => name === 'stdout'));
  assert.ok(haystacks.some(([name]) => name.endsWith('run-latest.json')), 'a broadcast file was scanned');
  assert.deepEqual(leaks(haystacks, needles), []);
});

// The needles of test 18: the mnemonic as text and as hex, and each derived key in hex and in decimal
// (forge prints a uint256 in decimal, in console output and in traces).
function secretNeedles(keys) {
  const dec = keys.map((k) => BigInt(`0x${k}`).toString());
  return [MNEMONIC, Buffer.from(MNEMONIC, 'utf8').toString('hex'), ...keys, ...dec].map(lower);
}
// The names of the haystacks that hold a needle, bare or 0x-prefixed.
function leaks(haystacks, needles) {
  return haystacks.filter(([, text]) => {
    const h = lower(text);
    return needles.some((n) => h.includes(n) || h.includes(`0x${n}`));
  }).map(([name]) => name);
}

test('18b the secret scan catches a key in decimal, in hex and the mnemonic, and passes clean output', opts, () => {
  const keys = [0, 1].map((i) => castOk(['wallet', 'private-key', MNEMONIC, String(i)]).replace(/^0x/i, ''));
  const needles = secretNeedles(keys);
  const dec = BigInt(`0x${keys[1]}`).toString();
  assert.deepEqual(leaks([['clean', 'steps: holder-enroll 12345 0xabc']], needles), []);
  assert.deepEqual(leaks([['dec', `Logs:\n  ${dec}\n`]], needles), ['dec']);
  assert.deepEqual(leaks([['hex', `key 0x${keys[0]}`]], needles), ['hex']);
  assert.deepEqual(leaks([['mnemonic', `phrase ${MNEMONIC}`]], needles), ['mnemonic']);
});

test('19 --json is refused before forge starts, because its trace holds the mnemonic and the derived keys', async () => {
  // forge 1.9.0 prints the mnemonic (hex-encoded) and the derived private key in its JSON trace
  // (D1.3a, #67), so a walkthrough is never run with it.
  await assert.rejects(
    runForgeScript({ target: WALK, rpcUrl: 'http://127.0.0.1:8545', env: walkEnv('0x0000000000000000000000000000000000000001'), extraArgs: ['--json'] }),
    TypeError,
  );
});

test('20 each required variable is named when missing, and nothing is sent', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  for (const name of ['TOKEN_ADDRESS', 'TARGET_CHAIN_ID', 'WALKTHROUGH_MNEMONIC']) {
    const env = walkEnv(token);
    delete env[name];
    const r = track(await runForgeScript({ target: WALK, rpcUrl: c.rpcUrl, sender, broadcast: true, env }));
    assert.notEqual(r.code, 0, name);
    assert.ok(out(r).includes(name), `${name}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 1n, `${name}: only the deployment was sent`);
  }
});

test('21 optional variables: a custom top-up, an empty stop-after, and the refusals', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  const refused = async (extra, error) => {
    const r = await walk(c, sender, token, extra);
    assert.notEqual(r.code, 0, error);
    assert.ok(out(r).includes(error), `${error}: ${out(r)}`);
    assert.equal(await nonce(c, sender), 1n, `${error}: nothing was sent`);
  };
  await refused({ WALKTHROUGH_GAS_TOPUP: '100000000000000001' }, 'TopUpTooLarge');
  await refused({ WALKTHROUGH_STOP_AFTER: 'nope' }, 'UnknownStep');
  await refused({ WALKTHROUGH_STOP_AFTER: 'fund-alice' }, 'UnknownStep');
  await refused({ TARGET_CHAIN_ID: '11155111' }, 'ChainMismatch');
  const r = await walk(c, sender, token, { WALKTHROUGH_GAS_TOPUP: '5000000000000000', WALKTHROUGH_STOP_AFTER: '' });
  assertFirstRun(r, sender);
  assert.equal(BigInt(r.run.transactions[FIRST.indexOf('fund-alice')].transaction.value), 5n * 10n ** 15n);
});

test('22 the Foundry default sender is refused', opts, async () => {
  const { c, sender } = await chain();
  const token = await deploy(c, sender);
  const r = track(await runForgeScript({ target: WALK, rpcUrl: c.rpcUrl, broadcast: true, env: walkEnv(token), extraArgs: ['-vvvv'] }));
  assert.notEqual(r.code, 0);
  assert.ok(out(r).includes('DefaultSender'), out(r));
  assert.equal(await nonce(c, sender), 1n);
});
