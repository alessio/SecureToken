// node --test test/fuzz-core.test.mjs # 6 tests
// The bad-input fuzzer: it is deterministic, covers every category, passes on the real core, and
// catches planted bugs. The planted bugs matter most: they show that a green run means something.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { decodeRequest, decodeResponse, encodeResponse } from 'two-factor-authenticator-core/transport.mjs';
import { validateRequest, signRequest, summarize } from 'two-factor-authenticator-core/core.mjs';
import { handleRequest } from 'two-factor-authenticator-core/device-app.mjs';
import { run } from '../src/fuzz-core.mjs';

const SCRIPT = fileURLToPath(new URL('../src/fuzz-core.mjs', import.meta.url));
const TYPES = ['Enroll', 'SecureTransfer', 'SetAuthenticator', 'SetGuardian', 'SetBackup'];
const CATEGORIES = ['encoding', 'shape', 'prototype', 'number', 'address', 'domain', 'deadline', 'response'];
const SEEDS = [1, 2, 3];
const ITERS = 2000;

const longRuns = new Map();
/** The long run of a seed, done once and shared by the tests that read it. */
function longRun(seed) {
  if (!longRuns.has(seed)) longRuns.set(seed, run(seed, ITERS));
  return longRuns.get(seed);
}

/** A run's result, and a hash of every text it gave to the decoders. */
async function recorded(seed, iters) {
  const hash = createHash('sha256');
  const record = (decode) => (text) => { hash.update(`${typeof text}:${JSON.stringify(text)}\n`); return decode(text); };
  const result = await run(seed, iters, { targets: { decodeRequest: record(decodeRequest), decodeResponse: record(decodeResponse) } });
  return { result, inputs: hash.digest('hex') };
}

/** The real validator with one of its checks removed. */
const validatorWithout = (check) => (request, policy) => {
  const out = validateRequest(request, policy);
  const errors = out.errors.filter((e) => !check.test(e));
  return { ...out, ok: errors.length === 0, errors };
};

/** The real validator, told that any well-formed chain id is the listed one. */
const anyChain = (request, policy) => {
  const id = request?.domain?.chainId;
  if (!Number.isSafeInteger(id) || id <= 0) return validateRequest(request, policy);
  return validateRequest({ ...request, domain: { ...request.domain, chainId: 1337 } }, policy);
};

const bodyOf = (text) => text.slice('twofa:req:1:'.length);
/** A decoder that first rewrites the base64url body, so that it forgives what `repair` repairs. */
const forgiving = (decode, repair) => (text) => decode(
  typeof text === 'string' && /^twofa:(req|sig):1:/.test(text) ? text.slice(0, 12) + repair(bodyOf(text)) : text,
);
const anyAlphabet = (body) => body.replace(/\+/g, '-').replace(/\//g, '_').replace(/[=\s]/g, '');
const anyUtf8 = (body) => (/^[\w-]*$/.test(body) ? Buffer.from(Buffer.from(body, 'base64url').toString('utf8')).toString('base64url') : body);

/** Each planted bug: the broken targets, the category that must catch it, and what must be reported. */
const PLANTED = {
  'a decoder that throws TypeError': {
    targets: { decodeRequest: (text) => { try { return decodeRequest(text); } catch (e) { throw new TypeError(e.message); } } },
    category: /^encoding$/, problem: /decodeRequest threw TypeError/,
  },
  'a validator that ignores the chain id': {
    targets: { validateRequest: anyChain },
    category: /^domain$/, problem: /validateRequest accepted/,
  },
  'a validator that ignores the maximum deadline': {
    targets: { validateRequest: validatorWithout(/seconds away/) },
    category: /^deadline$/, problem: /validateRequest accepted/,
  },
  'a validator that refuses everything': {
    targets: { validateRequest: () => ({ ok: false, errors: ['no'], value: null }) },
    category: /^control\//, problem: /validateRequest refused a valid request/,
  },
  'a handler that signs without calling approve': {
    targets: {
      handleRequest: async (text, app) => {
        const signed = signRequest(decodeRequest(text).request, app.policy, app.privateKey);
        if (!signed.ok) throw new Error('refused');
        return encodeResponse(signed);
      },
    },
    category: /^control\//, problem: /approve was called 0 times/,
  },
  'a handler that asks for approval before it validates': {
    targets: { handleRequest: async (text, app) => { await app.approve(['Approve?']); return handleRequest(text, { ...app, approve: async () => true }); } },
    category: /^encoding$/, problem: /approve was called/,
  },
  'a request decoder that takes any base64 alphabet': {
    targets: { decodeRequest: forgiving(decodeRequest, anyAlphabet) },
    category: /^encoding$/, problem: /decodeRequest accepted/,
  },
  'a request decoder that takes invalid UTF-8': {
    targets: { decodeRequest: forgiving(decodeRequest, anyUtf8) },
    category: /^encoding$/, problem: /decodeRequest accepted/,
  },
  'a response decoder that takes any base64 alphabet': {
    targets: { decodeResponse: forgiving(decodeResponse, anyAlphabet) },
    category: /^response$/, problem: /decodeResponse accepted/,
  },
  'a response decoder that takes invalid UTF-8': {
    targets: { decodeResponse: forgiving(decodeResponse, anyUtf8) },
    category: /^response$/, problem: /decodeResponse accepted/,
  },
  'a validator that throws on a wrong-typed contract': {
    targets: { validateRequest: (request, policy) => { request?.domain?.verifyingContract?.toLowerCase(); return validateRequest(request, policy); } },
    category: /^(address|shape)$/, problem: /validateRequest threw TypeError/,
  },
  'a handler that puts the device key in its error': {
    targets: { handleRequest: (text, app) => handleRequest(text, app).catch((e) => { throw new Error(`${e.message} ${app.privateKey}`); }) },
    category: /^encoding$/, problem: /holds the device key/,
  },
  'a summary that shows markup': {
    targets: { summarize: (request, policy) => [...summarize(request, policy), '<b>free text</b>'] },
    category: /^control\//, problem: /markup or a control character/,
  },
  'a decoder that pollutes Object.prototype': {
    targets: { decodeRequest: (text) => { Object.prototype.polluted = true; return decodeRequest(text); } },
    category: /^control\//, problem: /Object\.prototype changed/,
  },
};

/** Run against a planted bug, and undo the one that writes to a global. */
async function runPlanted(seed, iters, targets) {
  try { return await run(seed, iters, { targets }); } finally { delete Object.prototype.polluted; }
}

test('the same seed gives the same result and inputs, and another seed differs', async () => {
  const [a, b, c] = [await recorded(7, 200), await recorded(7, 200), await recorded(8, 200)];
  assert.deepEqual(a, b);
  assert.equal(a.result.ok, true, JSON.stringify(a.result.failure));
  assert.notEqual(a.inputs, c.inputs);
});

test('seeds 1, 2 and 3 with 2,000 iterations are ok', async () => {
  for (const seed of SEEDS) {
    const { ok, failure, iters, accepted, refused, ...rest } = await longRun(seed);
    assert.equal(failure, null, JSON.stringify(failure));
    assert.equal(ok, true);
    assert.equal(rest.seed, seed);
    assert.equal(iters, ITERS);
    assert.equal(accepted + refused, ITERS);
  }
});

test('every run accepts controls of all five types, at least a fifth of the cases, and hits every category', async () => {
  const covers = ({ accepted, refused, categories }, iters) => {
    const controls = TYPES.map((type) => categories[`control/${type}`]);
    assert.ok(controls.every((n) => n > 0), JSON.stringify(categories));
    assert.equal(controls.reduce((a, b) => a + b), accepted);
    assert.ok(accepted >= iters / 5, `${accepted} controls in ${iters} cases`);
    const bad = CATEGORIES.map((category) => categories[category]);
    assert.ok(bad.every((n) => n > 0), JSON.stringify(categories));
    assert.equal(bad.reduce((a, b) => a + b), refused);
    assert.equal(Object.keys(categories).length, TYPES.length + CATEGORIES.length);
  };
  for (const seed of SEEDS) covers(await longRun(seed), ITERS);
  covers(await run(1, TYPES.length + CATEGORIES.length), TYPES.length + CATEGORIES.length);   // the shortest full pass
});

test('the fuzzer catches planted bugs, and reports the seed and the iteration', async () => {
  for (const [name, { targets, category, problem }] of Object.entries(PLANTED)) {
    const { ok, seed, failure } = await runPlanted(5, ITERS, targets);
    assert.equal(ok, false, name);
    assert.equal(seed, 5, name);
    assert.ok(Number.isInteger(failure.iter) && failure.iter >= 0 && failure.iter < ITERS, name);
    assert.match(failure.category, category, `${name}: ${failure.problem}`);
    assert.match(failure.problem, problem, name);
    assert.ok('input' in failure, name);
    assert.deepEqual(Object.keys(failure).sort(), ['category', 'input', 'iter', 'problem'], name);
  }
});

test('a replay with the reported seed gives the same failure', async () => {
  for (const [name, { targets }] of Object.entries(PLANTED)) {
    const first = await runPlanted(9, ITERS, targets);
    assert.equal(first.ok, false, name);
    const { iter } = first.failure;
    const replay = await runPlanted(first.seed, iter + 1, targets);
    assert.deepEqual(replay.failure, first.failure, name);
    if (iter > 0) assert.equal((await runPlanted(first.seed, iter, targets)).ok, true, `${name}: no earlier failure`);
  }
});

test('the command line prints one JSON object and exits 0, 1 or 2', async () => {
  const node = (...args) => spawnSync(process.execPath, args, { encoding: 'utf8' });

  const good = node(SCRIPT, 'run', '4', '60');
  assert.equal(good.status, 0, good.stderr);
  assert.deepEqual(JSON.parse(good.stdout), await run(4, 60));

  const wrapper = `
    import { main } from ${JSON.stringify(new URL('../src/fuzz-core.mjs', import.meta.url).href)};
    const validateRequest = () => ({ ok: true, errors: [], value: {} });
    process.exitCode = await main(['run', '4', '60'], { targets: { validateRequest } });`;
  const bad = node('--input-type=module', '-e', wrapper);
  assert.equal(bad.status, 1, bad.stderr);
  const { ok, seed, failure } = JSON.parse(bad.stdout);
  assert.deepEqual({ ok, seed }, { ok: false, seed: 4 });
  assert.match(failure.problem, /validateRequest accepted/);

  const usage = [[], ['run'], ['run', '1'], ['walk', '1', '10'], ['run', 'x', '10'], ['run', '1', '0'], ['run', '1', '-5'],
    ['run', '1.5', '10'], ['run', '1', '1e3'], ['run', '4294967296', '10'], ['run', '1', '10', 'extra']];
  for (const args of usage) {
    const out = node(SCRIPT, ...args);
    assert.equal(out.status, 2, args.join(' '));
    assert.equal(out.stdout, '', args.join(' '));
    assert.match(out.stderr, /usage/i, args.join(' '));
  }
});
