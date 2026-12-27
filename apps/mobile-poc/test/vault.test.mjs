// node --test test/vault.test.mjs # 13 tests
// The PoC device-key vault, its pinned policy and the static build (P3.B1, #125).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { webcrypto, createHash, createDecipheriv, pbkdf2Sync } from 'node:crypto';
import { inspect } from 'node:util';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Wallet, TypedDataEncoder, computeAddress, recoverAddress } from 'ethers';
import { TYPES, summarize, validateRequest, digest } from 'two-factor-authenticator-core/core.mjs';
import { encodeRequest, decodeResponse } from 'two-factor-authenticator-core/transport.mjs';
import { createVault } from '../vault.mjs';
import { policyFromConfig } from '../policy.mjs';
import { buildMobile } from '../build.mjs';

const appDir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const NOW = 1800000000;
const PASS = 'correct horse battery';
const NOTICE = 'PoC ONLY — NOT hardware Keystore/Secure Enclave; unaudited research code; testnet tokens only';
const TOKEN = '0x00000000000000000000000000000000000000c0';
const ACCOUNT = '0x00000000000000000000000000000000000000a1';
const OTHER = '0x00000000000000000000000000000000000000b0';
const ZERO = '0x0000000000000000000000000000000000000000';
const CONFIG = {
  chainId: 11155111, chainName: 'Sepolia', rpcUrl: null, owner: null, token: TOKEN,
  tokenMeta: { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 }, gas: 900000n,
};
const policy = policyFromConfig(CONFIG, NOW);

function memoryStorage() {
  const map = new Map();
  return {
    map,
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => { map.set(k, String(v)); },
    removeItem: (k) => { map.delete(k); },
  };
}

/** WebCrypto that records every 32-byte draw, so a test knows the key that the vault never returns. */
function spyCrypto() {
  const keys = [];
  return {
    keys,
    subtle: webcrypto.subtle,
    getRandomValues(array) {
      webcrypto.getRandomValues(array);
      if (array.length === 32) keys.push(Buffer.from(array));
      return array;
    },
  };
}

async function fresh() {
  const storage = memoryStorage();
  const crypto = spyCrypto();
  const vault = createVault({ storage, crypto });
  const address = await vault.create(PASS);
  return { storage, crypto, vault, address };
}

const stored = (storage) => [...storage.map.values()][0];
const storageKey = (storage) => [...storage.map.keys()][0];

const domain = { name: 'E202FA Token', version: '1', chainId: CONFIG.chainId, verifyingContract: TOKEN };
const deadline = String(NOW + 600);

function requests(device) {
  const make = (primaryType, message) => ({ domain, primaryType, message: { ...message, nonce: '3', deadline } });
  return [
    make('Enroll', { account: ACCOUNT, authenticator: device, guardian: OTHER, backup: ZERO }),
    make('SecureTransfer', { from: ACCOUNT, to: OTHER, amount: '40000000000000000000' }),
    make('SetAuthenticator', { account: ACCOUNT, newAuthenticator: ZERO }),
    make('SetGuardian', { account: ACCOUNT, newGuardian: OTHER }),
    make('SetBackup', { account: ACCOUNT, newBackup: OTHER }),
  ];
}

const text = (request, expectedDevice) => encodeRequest({ request, expectedDevice });
const yes = async () => true;

/** Every way a key could be written out. */
function assertNoKey(haystack, key) {
  const lower = haystack.toLowerCase();
  assert.ok(!lower.includes(key.toString('hex')), 'key as hex');
  for (const encoding of ['base64', 'base64url']) {
    assert.ok(!haystack.includes(key.toString(encoding).replace(/=+$/, '')), `key as ${encoding}`);
  }
  assert.ok(!haystack.includes(key.join(',')), 'key as a byte list');
}

test('create, then unlock: the same address, and a signature that recovers to it', async () => {
  const { storage, crypto, vault, address } = await fresh();
  assert.equal(address, computeAddress('0x' + crypto.keys[0].toString('hex')));
  assert.equal(vault.address(), address);

  const again = createVault({ storage });
  assert.equal(again.address(), address);
  const session = await again.unlock(PASS);
  assert.equal(session.address, address);

  const [, transfer] = requests(address);
  const response = decodeResponse(await session.handle(text(transfer, address), { policy, approve: yes }));
  assert.equal(response.digest, TypedDataEncoder.hash(domain, { SecureTransfer: TYPES.SecureTransfer }, transfer.message));
  assert.equal(recoverAddress(response.digest, response.signature), address);
});

test('the stored text holds neither the key nor the passphrase', async () => {
  const { storage, crypto, address } = await fresh();
  assert.equal(storage.map.size, 1);
  const raw = stored(storage);
  assertNoKey(raw, crypto.keys[0]);
  assert.ok(!raw.includes(PASS));
  assert.ok(!raw.includes(Buffer.from(PASS).toString('hex')));
  assert.ok(!raw.includes(Buffer.from(PASS).toString('base64')));
  const record = JSON.parse(raw);
  assert.deepEqual(Object.keys(record).sort(), ['address', 'ciphertext', 'iv', 'salt', 'v']);
  assert.equal(record.v, 1);
  assert.equal(record.address, address);
  assert.equal(record.salt.length, 2 + 2 * 16);
  assert.equal(record.iv.length, 2 + 2 * 12);

  // A second implementation opens the record with the spec's parameters, and only those: PBKDF2-SHA-256 with
  // 600,000 iterations, AES-256-GCM, the address as additional data, and the tag after the ciphertext.
  const bytes = (hex) => Buffer.from(hex.slice(2), 'hex');
  const aes = createDecipheriv('aes-256-gcm', pbkdf2Sync(PASS, bytes(record.salt), 600_000, 32, 'sha256'), bytes(record.iv));
  aes.setAAD(Buffer.from(address)).setAuthTag(bytes(record.ciphertext).subarray(32));
  assert.deepEqual(Buffer.concat([aes.update(bytes(record.ciphertext).subarray(0, 32)), aes.final()]), crypto.keys[0]);

  const second = JSON.parse(stored((await fresh()).storage));
  assert.notEqual(second.salt, record.salt);
  assert.notEqual(second.iv, record.iv);
});

test('a wrong passphrase fails with "cannot unlock" and leaves the record as it was', async () => {
  const { storage, vault } = await fresh();
  const before = stored(storage);
  for (const wrong of ['correct horse batterz', '', undefined]) {
    await assert.rejects(vault.unlock(wrong), { message: 'cannot unlock' });
  }
  assert.equal(stored(storage), before);
});

test('a damaged record fails with "cannot unlock"', async () => {
  const { storage, vault } = await fresh();
  const key = storageKey(storage);
  const record = JSON.parse(stored(storage));
  const flip = (hex) => hex.slice(0, -1) + (hex.endsWith('0') ? '1' : '0');
  const damaged = [
    { ...record, address: Wallet.createRandom().address },
    { ...record, salt: flip(record.salt) },
    { ...record, iv: flip(record.iv) },
    { ...record, ciphertext: flip(record.ciphertext) },
    { ...record, v: 2 },
  ].map((r) => JSON.stringify(r));
  damaged.push('not json', 'null', '[]', JSON.stringify({ ...record, salt: 7 }));
  for (const raw of damaged) {
    storage.setItem(key, raw);
    await assert.rejects(vault.unlock(PASS), { message: 'cannot unlock' }, raw);
    assert.equal(stored(storage), raw);
  }
  storage.setItem(key, 'not json');
  assert.equal(vault.address(), null);
});

test('a second create and a short passphrase are refused; create works after wipe', async () => {
  const storage = memoryStorage();
  const vault = createVault({ storage });
  assert.equal(vault.address(), null);
  await assert.rejects(vault.unlock(PASS), { message: 'cannot unlock' });
  for (const short of ['', '123456789', undefined, 1234567890]) {
    await assert.rejects(vault.create(short), /at least 10 characters/);
  }
  assert.equal(storage.map.size, 0);

  const first = await vault.create('1234567890');
  const before = stored(storage);
  await assert.rejects(vault.create(PASS), /already exists/);
  assert.equal(stored(storage), before);

  vault.wipe();
  assert.equal(vault.address(), null);
  assert.equal(storage.map.size, 0);
  assert.notEqual(await vault.create(PASS), first);

  // Two creates that overlap leave one key, and only its caller gets an address.
  vault.wipe();
  const results = await Promise.allSettled([vault.create(PASS), vault.create(PASS)]);
  assert.deepEqual(results.map((r) => r.status).sort(), ['fulfilled', 'rejected']);
  assert.equal(results.find((r) => r.status === 'fulfilled').value, vault.address());
});

test('handle signs each of the five request types, and approve receives exactly the lines of summarize', async () => {
  const { vault, address } = await fresh();
  const session = await vault.unlock(PASS);
  const all = requests(address);
  assert.deepEqual(all.map((r) => r.primaryType), Object.keys(TYPES));
  for (const request of all) {
    const seen = [];
    const approve = async (...args) => { seen.push(args); return true; };
    const response = decodeResponse(await session.handle(text(request, address), { policy, approve }));
    assert.deepEqual(seen, [[summarize(request, policy)]], 'approve gets the lines and nothing else');
    assert.equal(response.digest, digest(request));
    assert.equal(recoverAddress(response.digest, response.signature), address);
  }
});

test('a request for another device is refused before approve is called', async () => {
  const { vault, address } = await fresh();
  const session = await vault.unlock(PASS);
  let asked = 0;
  const approve = async () => { asked += 1; return true; };
  const [, transfer] = requests(address);
  await assert.rejects(session.handle(text(transfer, OTHER), { policy, approve }), /another device/);
  assert.equal(asked, 0);
  // The address is compared without regard to its letter case.
  await session.handle(text(transfer, address.toLowerCase()), { policy, approve });
  assert.equal(asked, 1);
});

test('a user rejection throws and returns no response', async () => {
  const { vault, address } = await fresh();
  const session = await vault.unlock(PASS);
  const [, transfer] = requests(address);
  let response;
  await assert.rejects(async () => {
    response = await session.handle(text(transfer, address), { policy, approve: async () => false });
  }, /rejected/);
  assert.equal(response, undefined);
});

test('after lock(), handle refuses', async () => {
  const { vault, address } = await fresh();
  const session = await vault.unlock(PASS);
  const [, transfer] = requests(address);
  let asked = 0;
  session.lock();
  await assert.rejects(session.handle(text(transfer, address), { policy, approve: async () => { asked += 1; return true; } }), /locked/);
  assert.equal(asked, 0);

  // A lock while the approval is on screen also returns no response.
  const second = await vault.unlock(PASS);
  const approve = async () => { second.lock(); return true; };
  await assert.rejects(second.handle(text(transfer, address), { policy, approve }), /locked/);
});

test('no key in JSON.stringify, own properties or error messages of the vault and session', async (t) => {
  const seen = [];
  for (const method of ['log', 'info', 'warn', 'error', 'debug', 'trace']) {
    t.mock.method(console, method, (...args) => { seen.push(inspect(args, { depth: 10 })); });
  }
  const { vault, crypto, address } = await fresh();
  const session = await vault.unlock(PASS);
  const [, transfer] = requests(address);
  const errors = [];
  const attempt = (promise) => promise.catch((error) => { errors.push(inspect(error, { depth: 10, showHidden: true })); });
  await attempt(vault.create(PASS));
  await attempt(vault.unlock('wrong passphrase'));
  await attempt(session.handle('nonsense', { policy, approve: yes }));
  await attempt(session.handle(text(transfer, OTHER), { policy, approve: yes }));
  await attempt(session.handle(text(transfer, address), { policy: policyFromConfig(CONFIG, NOW + 5000), approve: yes }));
  await attempt(session.handle(text(transfer, address), { policy, approve: async () => false }));
  await attempt(session.handle(text(transfer, address), { policy, approve: async () => { throw new Error('approve failed'); } }));
  session.lock();
  await attempt(session.handle(text(transfer, address), { policy, approve: yes }));
  assert.equal(errors.length, 8);

  const surfaces = [vault, session].flatMap((object) => [
    JSON.stringify(object),
    inspect(object, { depth: 10, showHidden: true }),
    ...Reflect.ownKeys(object).map((k) => String(object[k])),
  ]);
  for (const haystack of [...surfaces, ...errors, ...seen]) {
    assertNoKey(haystack, crypto.keys[0]);
    assert.ok(!haystack.includes(PASS), 'passphrase');
  }
  assert.deepEqual(Reflect.ownKeys(vault).sort(), ['address', 'create', 'unlock', 'wipe']);
  assert.deepEqual(Reflect.ownKeys(session).sort(), ['address', 'handle', 'lock']);
});

test('the policy for E202FA Token accepts that name and refuses TwoFactorToken, another chain and another contract', () => {
  const [, transfer] = requests(OTHER);
  const check = (change) => validateRequest({ ...transfer, domain: { ...domain, ...change } }, policy);
  assert.deepEqual(check({}).errors, []);
  assert.match(check({ name: 'TwoFactorToken' }).errors.join(), /domain\.name must be E202FA Token/);
  assert.match(check({ chainId: 1 }).errors.join(), /not on the allowlist/);
  assert.match(check({ verifyingContract: OTHER }).errors.join(), /verifyingContract is not on the allowlist/);
  assert.deepEqual(policy, {
    now: NOW,
    chains: { 11155111: { contracts: [TOKEN], tokens: { [TOKEN]: { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 } } } },
  });
});

const IMPORT_MAP = /<script type="importmap">([\s\S]*?)<\/script>/;

/** Every local file the built page loads, following static imports. The two vendored bundles have none. */
function pageFiles(dir) {
  const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
  const { imports } = JSON.parse(IMPORT_MAP.exec(html)[1]);
  const resolve = (specifier, from) => {
    if (specifier.startsWith('.')) return path.posix.join(path.posix.dirname(from), specifier);
    if (imports[specifier]) return path.posix.normalize(imports[specifier]);
    const prefix = Object.keys(imports).find((k) => k.endsWith('/') && specifier.startsWith(k));
    assert.ok(prefix, `${from} imports ${specifier}, which the import map does not cover`);
    return path.posix.join(imports[prefix], specifier.slice(prefix.length));
  };
  const found = new Set();
  const queue = [...html.matchAll(/(?:src|href)="([^"]+)"/g)].map((m) => path.posix.normalize(m[1]));
  queue.push(...Object.values(imports).filter((v) => !v.endsWith('/')).map((v) => path.posix.normalize(v)));
  while (queue.length) {
    const file = queue.pop();
    if (found.has(file)) continue;
    assert.ok(fs.existsSync(path.join(dir, file)), `${file} is missing from the build`);
    found.add(file);
    const source = fs.readFileSync(path.join(dir, file), 'utf8');
    if (file.endsWith('.webmanifest')) queue.push(...JSON.parse(source).icons.map((i) => path.posix.normalize(i.src)));
    if (!/\.m?js$/.test(file) || /^vendor\/[^/]+\.js$/.test(file)) continue;
    // `import … from 'x'`, `export … from 'x'` and `import 'x'`; a string in an exported value is not one.
    for (const match of source.matchAll(/^(?:(?:import|export)\b[^'";=]*?\bfrom\s*|import\s*)['"]([^'"]+)['"]/gm)) {
      queue.push(resolve(match[1], file));
    }
  }
  return found;
}

test('buildMobile writes every file the page imports, round-trips the config and refuses a non-empty folder', async (t) => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'mobile-poc-'));
  t.after(() => fs.rmSync(base, { recursive: true, force: true }));
  const hostile = '"\'`\\\n\r\u2028\u2029</script>${process.exit(1)};//';
  const config = {
    chainId: 31337, chainName: hostile, rpcUrl: `http://${hostile}`, owner: hostile, token: hostile,
    tokenMeta: { name: hostile, symbol: hostile, decimals: 6 }, gas: 123456789012345678901n,
  };
  const out = path.join(base, 'site');
  buildMobile(out, config);

  const files = pageFiles(out);
  for (const name of [
    'app.mjs', 'vault.mjs', 'qr.mjs', 'policy.mjs', 'config.js', 'manifest.webmanifest', 'icon.svg',
    'vendor/ethers.js', 'vendor/qr-creator.es6.min.js', 'vendor/authenticator-core/core.mjs',
    'vendor/authenticator-core/device-app.mjs', 'vendor/authenticator-core/transport.mjs',
  ]) assert.ok(files.has(name), name);
  assert.ok(!fs.existsSync(path.join(out, 'test')));
  assert.ok(!fs.existsSync(path.join(appDir, 'vendor')), 'vendor/ is never written into the source folder');

  const written = fs.readFileSync(path.join(out, 'config.js'), 'utf8');
  const { CONFIG: back } = await import(`data:text/javascript;base64,${Buffer.from(written).toString('base64')}`);
  assert.deepEqual(back, config);

  // An empty folder is accepted.
  const empty = path.join(base, 'empty');
  fs.mkdirSync(empty);
  buildMobile(empty, CONFIG);
  assert.ok(fs.existsSync(path.join(empty, 'index.html')));

  const full = path.join(base, 'full');
  fs.mkdirSync(full);
  fs.writeFileSync(path.join(full, 'keep.txt'), 'keep');
  assert.throws(() => buildMobile(full, CONFIG), /not empty/);
  assert.deepEqual(fs.readdirSync(full), ['keep.txt']);
  assert.equal(fs.readFileSync(path.join(full, 'keep.txt'), 'utf8'), 'keep');

  // A number field that is not a number never reaches the file.
  assert.throws(() => buildMobile(path.join(base, 'bad'), { ...CONFIG, chainId: '1; alert(1)' }), /chainId/);
  assert.ok(!fs.existsSync(path.join(base, 'bad')));
});

test('page source: the notice, no HTML injection or network call, and a policy that matches the import map', () => {
  const read = (name) => fs.readFileSync(path.join(appDir, name), 'utf8');
  const html = read('index.html');
  assert.equal(html.split(NOTICE).length, 2, 'the exact notice, once, outside the screens');
  assert.ok(html.indexOf(NOTICE) < html.indexOf('<section'));
  for (const name of ['index.html', 'app.mjs', 'vault.mjs', 'policy.mjs', 'qr.mjs', 'config.js']) {
    assert.doesNotMatch(read(name), /innerHTML|outerHTML|insertAdjacentHTML|document\.write/, name);
    assert.doesNotMatch(read(name), /\bfetch\b|XMLHttpRequest|WebSocket|sendBeacon|EventSource/, name);
  }
  const csp = /<meta http-equiv="Content-Security-Policy"\s+content="([^"]+)">/.exec(html)[1];
  const directives = Object.fromEntries(csp.split(';').map((d) => d.trim().split(/\s+/)).filter((d) => d[0]).map(([k, ...v]) => [k, v]));
  assert.deepEqual(directives['default-src'], ["'none'"]);
  assert.deepEqual(directives['connect-src'], ["'none'"]);
  const hash = createHash('sha256').update(IMPORT_MAP.exec(html)[1]).digest('base64');
  assert.deepEqual(directives['script-src'], ["'self'", `'sha256-${hash}'`]);
  assert.doesNotMatch(csp, /unsafe-|\*|https?:/);
  assert.equal(html.match(/<script(?![^>]*\bsrc=)[^>]*>/g).length, 1, 'the import map is the only inline script');
  assert.ok(html.indexOf('Content-Security-Policy') < html.indexOf('<script'));
});
