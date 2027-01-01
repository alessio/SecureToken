// node --test scripts/test/build-poc-bundle.test.mjs # 7 tests
// P3.D2 (#142): the builder of releases/v0.2.0-poc/bundle. Tests 1 to 6 build from a FIXTURE record, not a
// deployment. Test 7 checks the committed release and builds nothing, so a later change to the apps cannot fail it.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { TEST_KEYS, TEST_MNEMONIC } from '../../apps/console/scripts/chain.mjs';
import { configFromRecord } from '../../apps/console/scripts/site.mjs';
import { DEVICE_KEY } from '../../apps/console/test/helpers.mjs';
import { buildBundle } from '../build-poc-bundle.mjs';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const script = path.join(root, 'scripts', 'build-poc-bundle.mjs');

// TEST FIXTURE ONLY: a made-up record. Nothing is deployed at this address.
const FIXTURE_RECORD = {
  contract: 'TwoFactorToken',
  network: 'sepolia',
  chainId: 11155111,
  address: '0x1111111111111111111111111111111111111111',
  constructorArgs: { name: 'Fixture Token (not deployed)', symbol: 'FIXTURE' },
};

// Where each licence file of the bundle comes from.
const LICENCES = {
  LICENSE: 'LICENSE',
  'adraffy-ens-normalize.LICENSE': 'node_modules/@adraffy/ens-normalize/LICENSE',
  'aes-js.LICENSE.txt': 'node_modules/aes-js/LICENSE.txt',
  'ethers.LICENSE.md': 'node_modules/ethers/LICENSE.md',
  'noble-curves.LICENSE': 'node_modules/@noble/curves/LICENSE',
  'noble-hashes.LICENSE': 'node_modules/@noble/hashes/LICENSE',
  'qr-creator.LICENSE': 'node_modules/qr-creator/LICENSE',
};

const CONSOLE_FILES = [
  'app.mjs', 'config.js', 'index.html',
  ...['abi', 'contract', 'core', 'device-app', 'discovery', 'flows', 'scan', 'session', 'transport']
    .map((name) => `vendor/console/${name}.mjs`),
  'vendor/ethers/index.js', 'vendor/qr/qr-creator.js',
];
const MOBILE_FILES = [
  'app.mjs', 'config.js', 'icon.svg', 'index.html', 'manifest.webmanifest', 'policy.mjs', 'qr.mjs', 'vault.mjs',
  ...['core', 'device-app', 'transport'].map((name) => `vendor/authenticator-core/${name}.mjs`),
  'vendor/ethers.js', 'vendor/qr-creator.es6.min.js',
];
const page = (name, files) => [...files, ...Object.keys(LICENCES).map((f) => `licences/${f}`)]
  .map((f) => `${name}/${f}`);
const BUNDLE_FILES = ['SHA256SUMS', ...page('console', CONSOLE_FILES), ...page('mobile-poc', MOBILE_FILES)].sort();

const made = [];
const tmp = () => made[made.push(fs.mkdtempSync(path.join(os.tmpdir(), 'poc-bundle-'))) - 1];
after(() => made.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));

/** Every file under dir, as sorted relative paths. */
const filesIn = (dir) => fs.readdirSync(dir, { recursive: true })
  .filter((f) => !fs.lstatSync(path.join(dir, f)).isDirectory()).sort();
const read = (dir, file) => fs.readFileSync(path.join(dir, file));

let built;
/** One bundle of the fixture record, shared by the tests that only read it. */
const bundle = () => (built ??= (async () => {
  const outDir = path.join(tmp(), 'bundle');
  await buildBundle({ record: FIXTURE_RECORD, outDir });
  return outDir;
})());

const checkSums = (dir) => spawnSync('sha256sum', ['--check', '--strict', 'SHA256SUMS'], { cwd: dir, encoding: 'utf8' });

test('1. the bundle holds exactly the expected files', async () => {
  assert.deepEqual(filesIn(await bundle()), BUNDLE_FILES);
});

test('2. two builds are identical, byte for byte', async () => {
  const first = await bundle();
  const second = path.join(tmp(), 'bundle');
  execFileSync(process.execPath, [script, '--record', fixtureFile(), '--out', second], { stdio: 'pipe' });
  assert.deepEqual(filesIn(second), filesIn(first));
  for (const file of filesIn(first)) assert.ok(read(first, file).equals(read(second, file)), `${file} differs`);
});

test('3. both configs hold the record, with no RPC URL, owner, test wallet or public test key', async () => {
  const dir = await bundle();
  for (const name of ['console', 'mobile-poc']) {
    const text = read(dir, `${name}/config.js`).toString('utf8');
    const { CONFIG } = await import(`data:text/javascript,${encodeURIComponent(text)}`);
    assert.equal(CONFIG.chainId, FIXTURE_RECORD.chainId, name);
    assert.equal(CONFIG.chainName, 'Sepolia', name);
    assert.equal(CONFIG.token, FIXTURE_RECORD.address, name);
    assert.equal(CONFIG.tokenMeta.name, FIXTURE_RECORD.constructorArgs.name, name);
    assert.equal(CONFIG.tokenMeta.symbol, FIXTURE_RECORD.constructorArgs.symbol, name);
    assert.equal(CONFIG.rpcUrl, null, name);
    assert.equal(CONFIG.owner, null, name);
    assert.deepEqual(CONFIG, configFromRecord(FIXTURE_RECORD), name);   // the decimals and the gas limit too
  }
  const secrets = [TEST_MNEMONIC, ...[...TEST_KEYS, DEVICE_KEY].map((key) => key.slice(2))];
  for (const file of filesIn(dir)) {
    assert.doesNotMatch(file, /test-wallet|phone\.(html|mjs)$/);
    const text = read(dir, file).toString('utf8');
    for (const secret of secrets) assert.ok(!text.toLowerCase().includes(secret), `${file} holds a public test key`);
    assert.doesNotMatch(text, /['"][0-9a-fA-F]{2}['"]\.repeat\(32\)/, `${file} builds a repeated-byte key`);
    assert.ok(!text.includes(root), `${file} holds a local path`);
  }
});

test('4. both licences/ folders hold the six packages\' licence files and the repository\'s', async () => {
  const dir = await bundle();
  for (const name of ['console', 'mobile-poc']) {
    for (const [file, source] of Object.entries(LICENCES)) {
      assert.ok(read(dir, `${name}/licences/${file}`).equals(read(root, source)), `${name}: ${file}`);
    }
  }
});

test('5. SHA256SUMS lists every other file once, sha256sum passes, and a changed file fails it', async () => {
  const dir = path.join(tmp(), 'copy');
  fs.cpSync(await bundle(), dir, { recursive: true });
  const expected = filesIn(dir).filter((f) => f !== 'SHA256SUMS')
    .map((f) => `${createHash('sha256').update(read(dir, f)).digest('hex')}  ${f}\n`).join('');
  assert.equal(read(dir, 'SHA256SUMS').toString('utf8'), expected);
  const good = checkSums(dir);
  assert.equal(good.status, 0, good.stderr);
  fs.appendFileSync(path.join(dir, 'console', 'app.mjs'), '\n');
  assert.equal(checkSums(dir).status, 1);
});

function fixtureFile(record = FIXTURE_RECORD) {
  const file = path.join(tmp(), 'fixture-record.json');
  fs.writeFileSync(file, typeof record === 'string' ? record : JSON.stringify(record));
  return file;
}

test('6. a bad record, a missing record and a non-empty --out give their exit codes and write nothing', async () => {
  const run = (...args) => spawnSync(process.execPath, [script, ...args], { encoding: 'utf8' });
  const work = tmp();
  const out = path.join(work, 'bundle');

  for (const bad of [{ ...FIXTURE_RECORD, chainId: 1 }, 'not json']) {
    const result = run('--record', fixtureFile(bad), '--out', out);
    assert.equal(result.status, 1, result.stderr);
    assert.match(result.stderr, /bad record/);
  }
  const missing = run('--record', path.join(work, 'no-such-record.json'), '--out', out);
  assert.equal(missing.status, 2, missing.stderr);
  assert.match(missing.stderr, /cannot read --record/);
  for (const args of [[], ['--record', fixtureFile()], ['--out', out], ['--nonsense']]) {
    const result = run(...args);
    assert.equal(result.status, 2, result.stderr);
    assert.match(result.stderr, /usage:/);
  }
  assert.deepEqual(fs.readdirSync(work), []);

  fs.writeFileSync(path.join(work, 'keep'), 'mine');
  const full = run('--record', fixtureFile(), '--out', work);
  assert.equal(full.status, 2, full.stderr);
  assert.match(full.stderr, /not an empty directory/);
  const notDir = run('--record', fixtureFile(), '--out', path.join(work, 'keep'));
  assert.equal(notDir.status, 2, notDir.stderr);
  await assert.rejects(buildBundle({ record: FIXTURE_RECORD, outDir: work }), /not an empty directory/);
  await assert.rejects(buildBundle({ record: { ...FIXTURE_RECORD, chainId: 1 }, outDir: out }), /chainId/);
  assert.deepEqual(filesIn(work), ['keep']);
  assert.equal(read(work, 'keep').toString(), 'mine');
});

test('7. the committed release: checksums, no unlisted file, the Sepolia record, both notices, no artefacts/', async () => {
  const release = path.join(root, 'releases', 'v0.2.0-poc');
  const dir = path.join(release, 'bundle');
  assert.deepEqual(fs.readdirSync(release).sort(), ['RELEASE.md', 'bundle']);
  const sums = checkSums(dir);
  assert.equal(sums.status, 0, sums.stdout + sums.stderr);
  // The release is frozen: a change to any of its files also changes this digest.
  assert.equal(createHash('sha256').update(read(dir, 'SHA256SUMS')).digest('hex'),
    'daa8a246f13c2f09eee13224244ebb6acab6ea1f812645a65f3229adca087477');
  const listed = read(dir, 'SHA256SUMS').toString('utf8').trimEnd().split('\n').map((line) => line.slice(66));
  assert.deepEqual(listed, filesIn(dir).filter((f) => f !== 'SHA256SUMS'));

  const record = JSON.parse(read(root, 'deployments/sepolia/TwoFactorToken.json'));
  const { name, symbol } = record.constructorArgs;
  for (const page of ['console', 'mobile-poc']) {
    const { CONFIG } = await import(`data:text/javascript,${encodeURIComponent(read(dir, `${page}/config.js`))}`);
    assert.deepEqual(
      [CONFIG.chainId, CONFIG.token, CONFIG.tokenMeta.name, CONFIG.tokenMeta.symbol, CONFIG.rpcUrl, CONFIG.owner],
      [record.chainId, record.address, name, symbol, null, null], page);
  }
  assert.ok(read(dir, 'console/index.html').includes('Research code, not audited, testnet only.'));
  assert.ok(read(dir, 'mobile-poc/index.html').includes('unaudited research code; testnet tokens only'));
});
