// node --test test/contract.test.mjs # 23 tests
// The harness that Wave 1 builds on, then P3.A1 (#123): the console's config and an account's state.
// Then P3.A3 (#138): unreadable blocks, and receipts that are late or unreadable.
// Then P3.A7 (#162): a site for a testnet-only fast token, which has no record.
// The site tests need web/vendor (npm run web:build).
import { test, mock, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { getAddress, ZeroAddress } from 'ethers';
import { startChain, mockMetaMask, phoneFor, TOKEN_META, CHAIN_ID } from './helpers.mjs';
import { enroll, policyFor, chainNow } from '../src/flows.mjs';
import { reader, encode, iface, sendThroughWallet, accountState, checkDeployment } from '../src/contract.mjs';
import * as contract from '../src/contract.mjs';
import * as site from '../scripts/site.mjs';
import { buildSite, configFromRecord, configFromLocal, configText } from '../scripts/site.mjs';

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

const consoleDir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const DELAY = 2 * 86400;
const LOCAL_ONLY = ['phone.html', 'phone.mjs', 'test-wallet.mjs'];

const made = [];
const tmp = () => made[made.push(fs.mkdtempSync(path.join(os.tmpdir(), 'twofa-contract-'))) - 1];
after(() => made.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));
/** Every file under dir, as sorted relative paths. */
const filesIn = (dir) => fs.readdirSync(dir, { recursive: true })
  .filter((f) => fs.statSync(path.join(dir, f)).isFile()).sort();
const importText = async (text) => (await import(`data:text/javascript,${encodeURIComponent(text)}`)).CONFIG;
const importConfig = (siteDir) => importText(fs.readFileSync(path.join(siteDir, 'config.js'), 'utf8'));
const latestBlock = () => wallet.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
const send = (from, data) => sendThroughWallet(wallet, { from, to: chain.token, data, gas: 900000n, chainId: CHAIN_ID });

const SEPOLIA_ADDRESS = getAddress('0x' + 'ab'.repeat(20));
const sepoliaRecord = () => ({
  contract: 'TwoFactorToken', network: 'sepolia', chainId: 11155111, address: SEPOLIA_ADDRESS,
  txHash: '0x' + '11'.repeat(32), blockNumber: 1, deployer: getAddress('0x' + 'cd'.repeat(20)),
  constructorArgs: { name: 'E202FA Token', symbol: 'E202FA', supply: '1000000', recoveryDelay: DELAY },
  compiler: { solc: '0.8.24', optimizer: false, runs: 200, evmVersion: 'shanghai' },
  commit: 'a'.repeat(40), release: 'v0.1.0-testnet', verified: '', walkthrough: [], revertChecks: [],
});
const sepoliaConfig = () => ({
  chainId: 11155111, chainName: 'Sepolia', rpcUrl: null, owner: null, token: SEPOLIA_ADDRESS,
  tokenMeta: { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 }, gas: 900000n,
});
const localChain = () => ({ rpcUrl: 'http://127.0.0.1:8545', chainId: CHAIN_ID, owner: chain.owner, token: chain.token });

test('accountState of a new account is Locked, every role null, read at one block', async () => {
  const account = chain.accounts[3];
  const tags = [];
  const recording = { request: (a) => {
    if (a.method === 'eth_call') tags.push(a.params[1]);
    return wallet.request(a);
  } };
  const block = await latestBlock();
  assert.deepEqual(await accountState(recording, chain.token, account), {
    status: 'Locked', authenticator: null, guardian: null, backup: null, nonce: 0n, balance: 0n,
    vetoCount: 0, vetoesLeft: 3, pending: null, blockTime: Number(block.timestamp),
  });
  assert.ok(tags.length >= 7);
  assert.deepEqual([...new Set(tags)], [block.number]);
  assert.equal((await accountState(wallet, chain.token, chain.owner)).balance, 10n ** 24n);
});

/** The mock wallet shares only the owner; this one shares `account`. */
const walletOf = (account) => ({ request: async (a) => (a.method === 'eth_accounts' ? [account] : wallet.request(a)) });
const enrollArgs = () => ({ eip1193: walletOf(chain.accounts[3]), chainId: CHAIN_ID, token: chain.token, tokenMeta: TOKEN_META,
  account: chain.accounts[3], guardian: chain.accounts[4], backup: chain.accounts[5], gas: 900000n });

test('after enroll the account is Enrolled with its roles and nonce 1', async () => {
  const device = phoneFor(policy, { now: () => chainNow(wallet) });
  await enroll({ ...enrollArgs(), device });
  const state = await accountState(wallet, chain.token, chain.accounts[3]);
  assert.equal(state.status, 'Enrolled');
  assert.equal(state.authenticator, device.address);
  assert.equal(state.guardian, chain.accounts[4]);
  assert.equal(state.backup, chain.accounts[5]);
  assert.equal(state.nonce, 1n);
  assert.equal(state.pending, null);
});

test('a proposal shows Recovering; a wallet veto returns to Enrolled with 2 vetoes left', async () => {
  const account = chain.accounts[3];
  const newAuthenticator = getAddress('0x' + '33'.repeat(20));
  const data = iface.encodeFunctionData('proposeRecovery', [account, newAuthenticator]);
  const receipt = await send(chain.accounts[4], data);
  const proposedIn = await wallet.request({ method: 'eth_getBlockByNumber', params: ['0x' + receipt.blockNumber.toString(16), false] });

  const recovering = await accountState(wallet, chain.token, account);
  assert.equal(recovering.status, 'Recovering');
  assert.deepEqual(recovering.pending, { newAuthenticator, executeAfter: Number(proposedIn.timestamp) + DELAY });
  assert.equal(recovering.vetoCount, 0);

  await send(account, encode.cancelRecovery(account));
  const vetoed = await accountState(wallet, chain.token, account);
  assert.equal(vetoed.status, 'Enrolled');
  assert.equal(vetoed.pending, null);
  assert.equal(vetoed.vetoCount, 1);
  assert.equal(vetoed.vetoesLeft, 2);
});

test('the recovery encoders decode back to their function and account', () => {
  for (const name of ['cancelRecovery', 'executeRecovery']) {
    const parsed = iface.parseTransaction({ data: encode[name](chain.accounts[3]) });
    assert.equal(parsed.name, name);
    assert.deepEqual([...parsed.args], [chain.accounts[3]]);
  }
});

test('checkDeployment accepts the chain\'s token and refuses a different one', async () => {
  const config = configFromLocal(localChain());
  await checkDeployment(wallet, config);
  const named = { ...config, tokenMeta: { ...config.tokenMeta, name: 'E202FA Token' } };
  await assert.rejects(checkDeployment(wallet, named), /name/);
  await assert.rejects(checkDeployment(wallet, { ...config, chainId: 31337 }), /wrong chain/);
  await assert.rejects(checkDeployment(wallet, { ...config, token: SEPOLIA_ADDRESS }), /no code/);

  // A contract whose eip712Domain() disagrees with the pinned version, chain id or address.
  const domainSays = (change) => ({ request: async (a) => {
    const result = await wallet.request(a);
    if (a.method !== 'eth_call') return result;
    const d = iface.decodeFunctionResult('eip712Domain', result).toObject();
    const out = { ...d, extensions: [], ...change };
    return iface.encodeFunctionResult('eip712Domain',
      [out.fields, out.name, out.version, out.chainId, out.verifyingContract, out.salt, out.extensions]);
  } });
  await checkDeployment(domainSays({}), config);
  await assert.rejects(checkDeployment(domainSays({ version: '2' }), config), /version/);
  await assert.rejects(checkDeployment(domainSays({ chainId: 1n }), config), /chain/);
  await assert.rejects(checkDeployment(domainSays({ verifyingContract: SEPOLIA_ADDRESS }), config), /address/);
});

test('configFromRecord returns exactly the frozen shape for a Sepolia record', () => {
  assert.deepStrictEqual(configFromRecord(sepoliaRecord()), sepoliaConfig());
});

test('configFromRecord and configFromLocal refuse bad input, naming the field', () => {
  const lower = SEPOLIA_ADDRESS.toLowerCase();
  const swapped = SEPOLIA_ADDRESS.replace(/[a-f]/i, (c) => (c === c.toLowerCase() ? c.toUpperCase() : c.toLowerCase()));
  const args = (change) => ({ constructorArgs: { ...sepoliaRecord().constructorArgs, ...change } });
  const table = [
    ...['contract', 'network', 'chainId', 'address', 'constructorArgs'].map((f) => [{ [f]: undefined }, f]),
    [args({ name: undefined }), 'constructorArgs.name'],
    [args({ symbol: undefined }), 'constructorArgs.symbol'],
    [{ contract: 'Other' }, 'contract'],
    [{ network: 'mainnet' }, 'network'],
    [{ chainId: '11155111' }, 'chainId'],
    [{ chainId: 1 }, 'chainId'],
    [{ address: swapped }, 'address'],
    [{ address: lower }, 'address'],
    [{ address: ZeroAddress }, 'address'],
    [{ address: 7 }, 'address'],
    [{ address: null }, 'address'],
    [{ constructorArgs: null }, 'constructorArgs'],
    [{ constructorArgs: [] }, 'constructorArgs'],
    ...['name', 'symbol'].flatMap((f) => ['', 'x'.repeat(65), 'a\nb', 'a\u007f', 'é', 5]
      .map((bad) => [args({ [f]: bad }), `constructorArgs.${f}`])),
  ];
  for (const [change, field] of table) {
    assert.throws(() => configFromRecord({ ...sepoliaRecord(), ...change }),
      (e) => e.constructor === Error && e.message.includes(field), `${field}: ${JSON.stringify(change)}`);
  }
  for (const bad of [null, [], 'text', undefined]) {
    assert.throws(() => configFromRecord(bad), (e) => e.constructor === Error && e.message.includes('record'));
  }
  assert.equal(configFromRecord({ ...sepoliaRecord(), ...args({ name: 'x'.repeat(64) }) }).tokenMeta.name.length, 64);

  for (const [change, field] of [[{ chainId: 11155111 }, 'chainId'], [{ chainId: '1337' }, 'chainId'],
    [{ token: ZeroAddress }, 'token'], [{ owner: undefined }, 'owner'], [{ rpcUrl: null }, 'rpcUrl'],
    [{ owner: null }, 'owner'], [{ token: null }, 'token']]) {
    assert.throws(() => configFromLocal({ ...localChain(), ...change }), (e) => e.message.includes(field), field);
  }
  assert.equal(configFromLocal({ ...localChain(), chainId: 31337 }).chainId, 31337);
});

test('configText round-trips through import(), whatever the name and symbol hold', async () => {
  const config = sepoliaConfig();
  config.tokenMeta.symbol = config.tokenMeta.name = 'a"b\\c</script>`${x}';
  assert.deepStrictEqual(await importText(configText(config)), config);
  // Only a local chain may carry an RPC URL or an owner: a public RPC URL can hold a key.
  assert.throws(() => configText({ ...sepoliaConfig(), rpcUrl: 'https://rpc.invalid/key' }), /rpcUrl/);
  assert.throws(() => configText({ ...sepoliaConfig(), owner: chain.owner }), /owner/);
  assert.throws(() => configText({ ...sepoliaConfig(), chainId: '1; alert(1)' }), /chainId/);
});

test('a Sepolia site has the config and the console, and no test wallet or phone page', async () => {
  const local = buildSite(tmp(), localChain());
  // Built over a local site: buildSite replaces what was there, so no test wallet survives.
  const dir = buildSite(buildSite(tmp(), localChain()), configFromRecord(sepoliaRecord()));
  assert.deepEqual(filesIn(dir), filesIn(local).filter((f) => !LOCAL_ONLY.includes(f)));
  for (const f of ['config.js', 'index.html', 'app.mjs', path.join('vendor', 'console', 'flows.mjs')]) {
    assert.ok(filesIn(dir).includes(f), f);
  }
  const config = await importConfig(dir);
  assert.deepStrictEqual(config, sepoliaConfig());
  assert.doesNotMatch(fs.readFileSync(path.join(dir, 'config.js'), 'utf8'), /https?:/);
  // A bad config is refused before anything is deleted.
  assert.throws(() => buildSite(dir, { ...sepoliaConfig(), owner: chain.owner }), /owner/);
  assert.deepStrictEqual(await importConfig(dir), sepoliaConfig());
});

test('a local site has the same files as before, and the chain\'s values', async () => {
  const dir = buildSite(tmp(), localChain());
  const web = filesIn(path.join(consoleDir, 'web')).filter((f) => f !== 'build.mjs' && f !== 'serve.mjs');
  assert.deepEqual(filesIn(dir), web);
  for (const f of LOCAL_ONLY) assert.ok(filesIn(dir).includes(f), f);
  assert.deepStrictEqual(await importConfig(dir), {
    chainId: CHAIN_ID, chainName: 'Local 2FA test chain', rpcUrl: 'http://127.0.0.1:8545',
    owner: chain.owner, token: chain.token,
    tokenMeta: { name: 'TwoFactorToken', symbol: 'T2F', decimals: 18 }, gas: 900000n,
  });
});

test('the command line builds from a record, and refuses bad input', async () => {
  const work = tmp();
  const file = (name, text) => {
    const p = path.join(work, name);
    fs.writeFileSync(p, text);
    return p;
  };
  const good = file('good.json', JSON.stringify(sepoliaRecord()));
  const run = (...args) => spawnSync(process.execPath, ['scripts/site.mjs', ...args], { cwd: consoleDir, encoding: 'utf8' });
  const out = (name) => path.join(work, name);

  const ok = run('--record', good, '--out', out('site'));
  assert.equal(ok.status, 0, ok.stderr);
  assert.deepStrictEqual(await importConfig(out('site')), sepoliaConfig());
  fs.mkdirSync(out('empty'));
  assert.equal(run('--record', good, '--out', out('empty')).status, 0);

  for (const [name, text] of [['bad.json', JSON.stringify({ ...sepoliaRecord(), chainId: 1 })], ['broken.json', '{']]) {
    const bad = run('--record', file(name, text), '--out', out('never'));
    assert.equal(bad.status, 1, bad.stderr);
  }
  assert.match(run('--record', out('bad.json'), '--out', out('never')).stderr, /chainId/);

  for (const args of [['--record', out('missing.json'), '--out', out('never')], ['--record', good], ['--out', out('never')],
    ['--record', good, '--out', ''], ['--record', good, '--out', out('never'), '--rpc-url', 'x'], []]) {
    assert.equal(run(...args).status, 2, args.join(' '));
  }
  assert.equal(fs.existsSync(out('never')), false);

  fs.mkdirSync(out('full'));
  file(path.join('full', 'keep.txt'), 'keep');
  assert.equal(run('--record', good, '--out', out('full')).status, 2);
  assert.deepEqual(filesIn(out('full')), ['keep.txt']);
  assert.equal(run('--record', good, '--out', good).status, 2);
  assert.equal(fs.readFileSync(good, 'utf8'), JSON.stringify(sepoliaRecord()));
});

// ---------- P3.A7 (#162) ----------

const FAST = { address: SEPOLIA_ADDRESS, name: 'TEST My Token', symbol: 'TST' };
const pageOf = (dir) => fs.readFileSync(path.join(dir, 'index.html'), 'utf8');

test('configFromFastToken gives the frozen shape, and refuses bad values, naming the field', () => {
  assert.deepStrictEqual(site.configFromFastToken(FAST),
    { ...sepoliaConfig(), token: FAST.address, tokenMeta: { name: FAST.name, symbol: FAST.symbol, decimals: 18 } });
  const table = [
    ...[SEPOLIA_ADDRESS.toLowerCase(), ZeroAddress, '', undefined, 7].map((v) => ['address', v]),
    // DeployFast.s.sol: "TEST " and then more. The rest are a record's rules.
    ...['E202FA Token', 'TEST', 'TEST ', 'test My Token', 'TESTToken', ' TEST x', '', undefined, 5, 'TEST a\nb', 'TEST é',
      'TEST ' + 'x'.repeat(60)].map((v) => ['name', v]),
    ...['', undefined, 5, 'a\nb', 'x'.repeat(65)].map((v) => ['symbol', v]),
  ];
  for (const [field, value] of table) {
    assert.throws(() => site.configFromFastToken({ ...FAST, [field]: value }),
      (e) => e.constructor === Error && e.message.startsWith(`${field}: `), `${field}: ${JSON.stringify(value)}`);
  }
});

test('only the site of a fast token says so; a site from a record has the page unchanged', async () => {
  const source = fs.readFileSync(path.join(consoleDir, 'web', 'index.html'), 'utf8');
  const recorded = buildSite(tmp(), configFromRecord(sepoliaRecord()));
  assert.equal(pageOf(recorded), source);
  assert.equal(pageOf(buildSite(tmp(), localChain())), source);
  // A real token may have such a name: the option decides, not the name.
  assert.equal(pageOf(buildSite(tmp(), site.configFromFastToken(FAST))), source);

  const dir = buildSite(tmp(), site.configFromFastToken(FAST), { fastToken: true });
  const page = pageOf(dir);
  const notice = page.match(/  <p class="warn" id="fast-token">.*<\/p>\n/)[0];
  assert.match(notice, /Fast test token/);
  assert.match(notice, /minutes, not days/);
  assert.equal(page.replace(notice, ''), source, 'nothing else changes');
  assert.ok(page.indexOf(notice) < page.indexOf('<fieldset>'), 'above the first control');
  assert.deepEqual(filesIn(dir), filesIn(recorded));
  assert.throws(() => buildSite(dir, localChain(), { fastToken: true }), /fastToken/);
  assert.equal(pageOf(dir), page, 'refused before anything is deleted');
});

test('the command line builds for a fast token, and never mixes it with a record', async () => {
  const work = tmp();
  const out = (name) => path.join(work, name);
  const record = out('record.json');
  fs.writeFileSync(record, JSON.stringify(sepoliaRecord()));
  const run = (...args) => spawnSync(process.execPath, ['scripts/site.mjs', ...args], { cwd: consoleDir, encoding: 'utf8' });
  const fast = ['--fast-token', FAST.address, '--name', FAST.name, '--symbol', FAST.symbol];

  const ok = run(...fast, '--out', out('site'));
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /fast test token/);
  assert.match(pageOf(out('site')), /id="fast-token"/);
  assert.deepStrictEqual(await importConfig(out('site')), site.configFromFastToken(FAST));

  const never = ['--out', out('never')];
  const bad = run('--fast-token', FAST.address, '--name', 'E202FA Token', '--symbol', 'E202FA', ...never);
  assert.equal(bad.status, 1);
  assert.match(bad.stderr, /name: must start with "TEST "/);
  for (const args of [fast, [...fast.slice(0, 4), ...never], [...fast.slice(0, 2), ...fast.slice(4), ...never], [...fast.slice(2), ...never],
    ['--record', record, ...fast, ...never], ['--record', record, '--name', FAST.name, ...never],
    // An unset shell variable gives an empty option: never the other kind of site.
    ['--record', record, '--fast-token', '', ...never], [...fast, '--record', '', ...never]]) {
    assert.equal(run(...args).status, 2, args.join(' '));
  }
  assert.equal(fs.existsSync(out('never')), false);
});

// ---------- P3.A3 (#138) ----------

test('accountState refuses a block that it cannot decode', async () => {
  const good = await latestBlock();
  const withBlock = (block) => ({ request: async (a) => (a.method === 'eth_getBlockByNumber' ? block : wallet.request(a)) });
  await accountState(withBlock({ number: good.number, timestamp: good.timestamp }), chain.token, chain.owner);
  const bad = [undefined, null, '', '0x', 'soon', '0x12zz', 7, {}, '0x' + 'f'.repeat(16)];
  for (const block of [null, undefined, '0x', {}, [], ...bad.flatMap((v) => [{ ...good, timestamp: v }, { ...good, number: v }])]) {
    await assert.rejects(accountState(withBlock(block), chain.token, chain.owner), /unreadable block/, JSON.stringify(block));
  }
});

const HASH = '0x' + 'ab'.repeat(32);
const receiptOf = (change) => ({ transactionHash: HASH, blockNumber: '0x10', status: '0x1', ...change });
/** A wallet that sends nothing, answers HASH, then gives the `answers` to the receipt in turn, the last one for ever. */
function receiptWallet(answers) {
  const w = { sent: 0, asked: 0, async request({ method }) {
    if (method === 'eth_sendTransaction') { w.sent++; return HASH; }
    assert.equal(method, 'eth_getTransactionReceipt', 'the receipt is the only thing read after the send');
    const answer = answers[Math.min(w.asked++, answers.length - 1)];
    if (answer instanceof Error) throw answer;
    return answer;
  } };
  return w;
}
const sendFrom = (w, options) => sendThroughWallet(w, { from: SEPOLIA_ADDRESS, to: SEPOLIA_ADDRESS, data: '0x', chainId: CHAIN_ID, ...options });
const unconfirmed = (e) => e instanceof contract.UnconfirmedTransaction && e.hash === HASH && e.message.includes(HASH)
  && /was sent/.test(e.message) && !/fail|revert|success|done/i.test(e.message);

test('sendThroughWallet waits through late and unreadable receipts, and reports a revert', async () => {
  const down = new Error('the node did not answer');
  const w = receiptWallet([null, down, '0x', null, down, {}, receiptOf()]);
  assert.deepEqual(await sendFrom(w), { hash: HASH, status: 1, blockNumber: 16 });
  assert.equal(w.asked, 7);
  assert.equal(w.sent, 1);
  const upper = receiptWallet([receiptOf({ transactionHash: '0x' + 'AB'.repeat(32) })]);
  assert.equal((await sendFrom(upper)).hash, HASH);
  await assert.rejects(sendFrom(receiptWallet([receiptOf({ status: '0x0' })])), new RegExp(`transaction failed: ${HASH}`));
});

test('sendThroughWallet gives up on a receipt that stays unreadable, and says only that the transaction was sent', async () => {
  const unreadable = [new Error('down'), undefined, '0x', 7, {}, [], receiptOf({ transactionHash: '0x' + 'cd'.repeat(32) }),
    receiptOf({ transactionHash: undefined }), receiptOf({ status: undefined }), receiptOf({ status: '0x2' }), receiptOf({ status: 1 }),
    receiptOf({ blockNumber: null }), receiptOf({ blockNumber: '0x' })];
  await Promise.all(unreadable.map(async (answer) => {
    const w = receiptWallet([answer]);
    await assert.rejects(sendFrom(w), unconfirmed, JSON.stringify(answer));
    assert.equal(w.asked, 3);
    assert.equal(w.sent, 1);
  }));
});

test('sendThroughWallet waits up to 5 minutes for a transaction that is not mined yet', async () => {
  /** Passes `ms` of mocked time, a second at a time, letting each answer arrive. */
  const pass = async (ms) => {
    for (let t = 0; t < ms; t += 1000) {
      mock.timers.tick(1000);
      for (let turn = 0; turn < 3; turn++) await new Promise((r) => setImmediate(r));
    }
  };
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    const answers = [null];
    const mined = sendFrom(receiptWallet(answers));
    await pass(290_000);
    answers.push(receiptOf());
    await pass(2_000);
    assert.equal((await mined).status, 1);

    let settled = null;
    const stuck = sendFrom(receiptWallet([null])).catch((e) => { settled = e; });
    await pass(290_000);
    assert.equal(settled, null);
    await pass(15_000);
    await stuck;
    assert.ok(unconfirmed(settled), String(settled));
  } finally {
    mock.timers.reset();
  }
  await assert.rejects(sendFrom(receiptWallet([null]), { receiptTimeout: 0 }), unconfirmed);
});

test('caughtUp waits for the receipt\'s block, but not for ever', async () => {
  /** A wallet whose latest block is the next one of `numbers`; the last one repeats. */
  const blocks = (numbers) => ({ asked: 0, async request() {
    const number = numbers[Math.min(this.asked++, numbers.length - 1)];
    return { number, timestamp: '0x1' };
  } });
  const late = blocks(['0x5', '0x5', '0x6']);
  await contract.caughtUp(late, 6);
  assert.equal(late.asked, 3);
  const ahead = blocks(['0x7']);
  await contract.caughtUp(ahead, 6);
  assert.equal(ahead.asked, 1);
  const unreadable = blocks(['0x']);
  await contract.caughtUp(unreadable, 6);
  assert.equal(unreadable.asked, 1);

  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  try {
    let done = false;
    contract.caughtUp(blocks(['0x5']), 6).then(() => { done = true; });
    const pass = async (seconds) => {
      for (let t = 0; t < seconds * 2; t++) {
        mock.timers.tick(500);
        for (let turn = 0; turn < 3; turn++) await new Promise((r) => setImmediate(r));
      }
    };
    await pass(20);
    assert.equal(done, false);
    await pass(6);
    assert.equal(done, true);
  } finally {
    mock.timers.reset();
  }
});

test('sendThroughWallet names the chain, and anvil refuses another one', async () => {
  const data = encode.cancelRecovery(chain.accounts[3]);
  const tx = { from: chain.accounts[3], to: chain.token, data, gas: 900000n };
  const sent = [];
  const w = { request: (a) => {
    if (a.method === 'eth_sendTransaction') sent.push(a.params[0]);
    return wallet.request(a);
  } };
  const count = () => wallet.request({ method: 'eth_getTransactionCount', params: [tx.from, 'latest'] });
  const before = await count();
  await assert.rejects(sendThroughWallet(w, { ...tx, chainId: 1 }), /chain/i);
  assert.equal(sent[0].chainId, '0x1');
  await assert.rejects(sendThroughWallet(w, tx));       // no chain: nothing is sent
  assert.equal(sent.length, 1);
  assert.equal(await count(), before);
});

test('an error from the wallet says that the transaction may still go out, unless the wallet refused it', async () => {
  const failing = (error) => ({ request: async () => { throw error; } });
  for (const code of [4001, 4100]) {
    const refusal = Object.assign(new Error('no'), { code });
    await assert.rejects(sendFrom(failing(refusal)), (e) => e === refusal);
  }
  for (const error of [Object.assign(new Error('Request timed out.'), { code: -32603 }), new Error('Request timed out'), 'Request timed out']) {
    await assert.rejects(sendFrom(failing(error)), (e) => e instanceof Error && e.cause === error
      && e.message === "Request timed out. The transaction may still go out, even if the wallet shows it as failed: wait a minute, refresh the state, and send again only if it is not on the chain");
  }
});
