'use strict';
// Dry-run tests 8 to 11 of spec #71 (D1.3b), plus tests 12 to 14 for the checks the spec lists but
// does not number: the Checks script against a real local anvil chain, run through runForgeScript
// without --broadcast. Deploy and Walkthrough run first, as in D1.3a tests 14 and 16. Skipped when
// anvil, cast or forge is not on PATH (CI installs Foundry v1.9.0, and the baseline counts skips). The
// mnemonic is the public BIP-39 test mnemonic, never a real one.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'test-chain', 'index.cjs'));
const { runForgeScript } = require('../index.cjs');
const { secretNeedles, leaks, filesUnder } = require('./secrets.cjs');

const CONTRACTS = path.join(__dirname, '..', '..', '..', 'contracts');
const DEPLOY = 'script/Deploy.s.sol:Deploy';
const WALK = 'script/Walkthrough.s.sol:Walkthrough';
const CHECKS = 'script/Checks.s.sol:Checks';
const have = (bin) => spawnSync(bin, ['--version'], { encoding: 'utf8' }).status === 0;
const missing = ['anvil', 'cast', 'forge'].filter((b) => !have(b));
const opts = { skip: missing.length ? `${missing.join(', ')} not on PATH` : false, timeout: 900000 };
const MNEMONIC = 'abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about';
// As in the walkthrough tests: anvil holds the walkthrough's public test mnemonic and 8 accounts, and the
// holder is account 7 (D1.3a, accepted deviation 1). The Checks script sends nothing, so it needs no signer.
const CHAIN = { chainId: 31337, hardfork: 'osaka', accounts: 8, balance: 1000, mnemonic: MNEMONIC };
const HOLDER_ACCOUNT = 7;
const DEPLOY_ENV = {
  TOKEN_NAME: 'Two Factor Token Dry Run',
  TOKEN_SYMBOL: 'TFTDRY',
  TOKEN_SUPPLY: '1000000000000000000000000',
  RECOVERY_DELAY: '172800',
  TARGET_CHAIN_ID: '31337',
};
const IDX = { alice: 1 };
// The checks of the table in spec #71 and the error each must revert with, in the script's order.
const ERRORS = {
  'locked-transfer': 'Locked',
  'two-factor-required': 'TwoFactorRequired',
  replay: 'BadNonce',
  expired: 'Expired',
  'collision-enroll': 'InvalidAuthenticator',
  'collision-recovery': 'InvalidAuthenticator',
  'early-execute': 'RecoveryNotReady',
  'revoked-device': 'BadSignature',
};
const WAITING = ['locked-transfer', 'two-factor-required', 'replay', 'expired', 'collision-enroll', 'collision-recovery', 'early-execute'];
const COMPLETE = ['locked-transfer', 'two-factor-required', 'replay', 'expired', 'collision-enroll', 'collision-recovery', 'revoked-device'];

const chains = [];
async function chain() {
  const c = await startAnvil(CHAIN);
  chains.push(c);
  const accounts = await c.request({ method: 'eth_accounts' });
  // The actors start with no ether, as on Sepolia, so that the walkthrough's top-up steps are needed.
  for (let i = 0; i < 7; i += 1) await c.request({ method: 'anvil_setBalance', params: [accounts[i], '0x0'] });
  return { c, sender: accounts[HOLDER_ACCOUNT], accounts };
}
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
const out = (r) => `${r.stdout}\n${r.stderr}`;
const lower = (a) => a.toLowerCase();
const nonce = async (c, a) => BigInt(await c.request({ method: 'eth_getTransactionCount', params: [a, 'latest'] }));

// Every Walkthrough and Checks run, for the secret scan (test 11).
const seen = [];

async function deploy(c, sender) {
  const r = track(await runForgeScript({ target: DEPLOY, rpcUrl: c.rpcUrl, sender, broadcast: true, env: DEPLOY_ENV }));
  assert.equal(r.code, 0, out(r));
  return r.run.transactions[0].contractAddress;
}

function walkEnv(token) {
  return { TOKEN_ADDRESS: token, TARGET_CHAIN_ID: '31337', WALKTHROUGH_MNEMONIC: MNEMONIC };
}

async function walk(c, sender, token) {
  const r = track(await runForgeScript({ target: WALK, rpcUrl: c.rpcUrl, sender, broadcast: true, env: walkEnv(token) }));
  seen.push(r);
  assert.equal(r.code, 0, out(r));
  return r;
}

async function latestTimestamp(c) {
  const b = await c.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  return Number(BigInt(b.timestamp));
}
// The chain's pendingRecovery(alice).executeAfter (the chain is the authority, not the script's resumeAt).
async function waitOut(c, token) {
  const lines = call(c.rpcUrl, token, 'pendingRecovery(address)(address,uint64)', addressOf(IDX.alice)).split('\n');
  const secs = Number(lines[1].split(' ')[0]) - (await latestTimestamp(c));
  await c.request({ method: 'evm_increaseTime', params: [Math.max(secs, 0)] });
  await c.request({ method: 'evm_mine', params: [] });
}

// A deployed token after the first walkthrough run (Alice Recovering): the waiting state.
async function waiting() {
  const { c, sender, accounts } = await chain();
  const token = await deploy(c, sender);
  await walk(c, sender, token);
  return { c, sender, accounts, token };
}

async function runChecks(c, sender, token, extra = {}, more = {}) {
  const env = { ...walkEnv(token), HOLDER_ADDRESS: sender, ...extra };
  for (const k of Object.keys(env)) if (env[k] === undefined) delete env[k];
  const r = track(await runForgeScript({ target: CHECKS, rpcUrl: c.rpcUrl, env, ...more }));
  seen.push(r);
  return r;
}

const LINE = /^\s*(CHECK (\S+) (\S+) block=(\d+) from=(0x[0-9a-fA-F]{40}) to=(0x[0-9a-fA-F]{40}) data=(0x[0-9a-fA-F]*))\s*$/gm;
function linesOf(r) {
  return [...r.stdout.matchAll(LINE)].map((m) => ({
    text: m[1], id: m[2], error: m[3], block: m[4], from: m[5], to: m[6], data: m[7],
  }));
}
// `passed` and `skipped` in "== Return ==", as space-separated ids.
function returned(r, name) {
  const m = r.stdout.match(new RegExp(`${name}: string "([^"]*)"`));
  assert.ok(m, `${name} is returned: ${r.stdout}`);
  return m[1].split(' ').filter(Boolean);
}

// Every account that can send, and every derived actor: nothing may send a transaction.
async function counts(c, accounts) {
  const who = [...accounts, ...[0, 1, 2, 3, 4, 5, 6].map(addressOf)];
  return Promise.all(who.map((a) => nonce(c, a)));
}
const blockNumber = async (c) => BigInt(await c.request({ method: 'eth_blockNumber', params: [] }));

// Test 9: each CHECK line is an eth_call that reverts with its error, repeatable with cast.
async function assertLinesAreEthCalls(c, token, r, ids) {
  const lines = linesOf(r);
  assert.deepEqual(lines.map((l) => l.id), ids);
  assert.deepEqual(returned(r, 'passed'), ids);
  const block = String(await blockNumber(c));
  for (const l of lines) {
    assert.equal(l.error, ERRORS[l.id], l.id);
    assert.equal(lower(l.to), lower(token), `${l.id}: to is the token`);
    assert.equal(l.block, block, `${l.id}: block is the chain's latest block`);
    const selector = castOk(['sig', `${l.error}()`]);
    const e = cast(['call', '--from', l.from, l.to, l.data, '--block', l.block, '--rpc-url', c.rpcUrl]);
    assert.notEqual(e.status, 0, `${l.id}: the eth_call reverts`);
    // exactly the selector, as the script's own rule: the revert data is `0x<selector>` and nothing more
    assert.ok(out(e).includes(`data: "${selector}"`), `${l.id}: reverts with exactly ${l.error} (${selector}): ${out(e)}`);
  }
  assert.equal(new Set(lines.map((l) => l.from)).size > 1, true, 'the checks are sent from more than one address');
}

test('8 after run 1: the seven checks of the waiting state, and no transaction', opts, async () => {
  const { c, accounts, token, sender } = await waiting();
  const before = await counts(c, accounts);
  const head = await blockNumber(c);
  const r = await runChecks(c, sender, token);
  assert.equal(r.code, 0, out(r));
  assert.deepEqual(linesOf(r).map((l) => l.id), WAITING);
  assert.deepEqual(returned(r, 'passed'), WAITING);
  assert.deepEqual(returned(r, 'skipped'), ['revoked-device']);
  assert.equal(r.run, null, 'nothing was broadcast, so there is no run-latest.json');
  assert.deepEqual(await counts(c, accounts), before, 'every actor sent nothing');
  assert.equal(await blockNumber(c), head, 'no block was mined');
});

test('9 each CHECK line is a real eth_call that reverts with its error', opts, async () => {
  const { c, token, sender } = await waiting();
  const r = await runChecks(c, sender, token);
  assert.equal(r.code, 0, out(r));
  await assertLinesAreEthCalls(c, token, r, WAITING);
});

test('10 after run 3: revoked-device replaces early-execute, and every line is an eth_call', opts, async () => {
  const { c, token, sender, accounts } = await waiting();
  await waitOut(c, token);
  await walk(c, sender, token);
  const before = await counts(c, accounts);
  const r = await runChecks(c, sender, token);
  assert.equal(r.code, 0, out(r));
  assert.deepEqual(linesOf(r).map((l) => l.id), COMPLETE);
  assert.deepEqual(returned(r, 'skipped'), ['early-execute']);
  assert.deepEqual(await counts(c, accounts), before);
  await assertLinesAreEthCalls(c, token, r, COMPLETE);
});

test('11 no secret in any output: stdout, stderr, broadcast files and forge\'s cache, at default verbosity and -vvvv', opts, async () => {
  // its own flow, so that it holds when run alone; the walkthrough runs it makes are in `seen` too
  const { c, token, sender } = await waiting();
  assert.equal((await runChecks(c, sender, token)).code, 0);
  assert.equal((await runChecks(c, sender, token, {}, { extraArgs: ['-vvvv'] })).code, 0);
  await waitOut(c, token);
  await walk(c, sender, token);
  assert.equal((await runChecks(c, sender, token)).code, 0);
  const verbose = await runChecks(c, sender, token, {}, { extraArgs: ['-vvvv'] });
  assert.equal(verbose.code, 0, out(verbose));

  const keys = [];
  for (let i = 0; i < 7; i += 1) keys.push(castOk(['wallet', 'private-key', MNEMONIC, String(i)]).replace(/^0x/i, ''));
  assert.ok(keys.every((k) => /^[0-9a-fA-F]{64}$/.test(k)));
  const needles = secretNeedles(MNEMONIC, keys);
  const haystacks = [];
  for (const r of seen) {
    haystacks.push(['stdout', r.stdout], ['stderr', r.stderr]);
    for (const f of filesUnder(r.broadcastDir)) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  }
  for (const script of ['Checks.s.sol', 'Walkthrough.s.sol']) {
    for (const f of filesUnder(path.join(CONTRACTS, 'cache', script))) haystacks.push([f, fs.readFileSync(f, 'latin1')]);
  }
  assert.ok(seen.filter((r) => /CHECK /.test(r.stdout)).length >= 4, 'the scan covers the Checks runs');
  assert.ok(haystacks.some(([name]) => name.endsWith('run-latest.json')), 'a broadcast file was scanned');
  assert.deepEqual(leaks(haystacks, needles), []);
});

test('12 each required variable is named when missing, and nothing is sent', opts, async () => {
  const { c, accounts, token, sender } = await waiting();
  const before = await counts(c, accounts);
  for (const name of ['TOKEN_ADDRESS', 'TARGET_CHAIN_ID', 'WALKTHROUGH_MNEMONIC', 'HOLDER_ADDRESS']) {
    const r = await runChecks(c, sender, token, { [name]: undefined });
    assert.notEqual(r.code, 0, name);
    assert.ok(out(r).includes(name), `${name}: ${out(r)}`);
    assert.equal(linesOf(r).length, 0, `${name}: no check ran`);
  }
  assert.deepEqual(await counts(c, accounts), before);
});

test('13 the chain guard: a target chain that is not the connected one is refused before any check', opts, async () => {
  const { c, token, sender } = await waiting();
  const r = await runChecks(c, sender, token, { TARGET_CHAIN_ID: '11155111' });
  assert.notEqual(r.code, 0);
  assert.ok(out(r).includes('ChainMismatch'), out(r));
  assert.equal(linesOf(r).length, 0);
});

test('14 Checks.s.sol never broadcasts: no startBroadcast and no broadcast cheatcode in the source', () => {
  const src = fs.readFileSync(path.join(CONTRACTS, 'script', 'Checks.s.sol'), 'utf8');
  assert.doesNotMatch(src, /startBroadcast/);
  assert.doesNotMatch(src, /\bbroadcast\s*\(/);
  assert.doesNotMatch(src, /VM\.stopBroadcast|\.stopBroadcast/);
});

// Spec #160 (FT.A): the testnet-only fast token, with the unchanged Walkthrough and Checks scripts.
const DEPLOY_FAST = 'script/DeployFast.s.sol:DeployFast';
const FAST_ENV = { ...DEPLOY_ENV, TOKEN_NAME: 'TEST Dry Run', RECOVERY_DELAY: '600' };

test('fast token: the whole walkthrough and every check, with waits of minutes', opts, async () => {
  const { c, sender, accounts } = await chain();
  const d = track(await runForgeScript({ target: DEPLOY_FAST, rpcUrl: c.rpcUrl, sender, broadcast: true, env: FAST_ENV }));
  assert.equal(d.code, 0, out(d));
  assert.equal(d.run.transactions.length, 1);
  assert.equal(d.run.transactions[0].contractName, 'FastRecoveryToken');
  const token = d.run.transactions[0].contractAddress;

  assert.equal((await walk(c, sender, token)).run.returns.status.value, 'waiting');
  const pending = call(c.rpcUrl, token, 'pendingRecovery(address)(address,uint64)', addressOf(IDX.alice)).split('\n');
  const wait = Number(pending[1].split(' ')[0]) - (await latestTimestamp(c));
  assert.ok(wait > 0 && wait <= 1200, `twice the delay after one veto: ${wait} s`);
  await assertLinesAreEthCalls(c, token, await runChecks(c, sender, token), WAITING);

  await waitOut(c, token);
  assert.equal((await walk(c, sender, token)).run.returns.status.value, 'complete');
  await assertLinesAreEthCalls(c, token, await runChecks(c, sender, token), COMPLETE);
  assert.equal(await nonce(c, accounts[0]), 0n, 'a device key never sends');
});

test('fast token: each deploy script refuses the values of the other', opts, async () => {
  const { c, sender } = await chain();
  for (const [target, env, error] of [
    [DEPLOY_FAST, DEPLOY_ENV, 'NameMustStartWithTest'],
    [DEPLOY_FAST, { ...DEPLOY_ENV, TOKEN_NAME: FAST_ENV.TOKEN_NAME }, 'DelayTooLong'],
    [DEPLOY, FAST_ENV, 'DelayTooShort'],
  ]) {
    const r = track(await runForgeScript({ target, rpcUrl: c.rpcUrl, sender, broadcast: true, env }));
    assert.notEqual(r.code, 0, error);
    assert.ok(out(r).includes(error), `${error}: ${out(r)}`);
  }
  assert.equal(await nonce(c, sender), 0n, 'nothing was sent');
});
