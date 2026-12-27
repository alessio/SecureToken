// Seeded bad-input fuzzer for the QR codec, the policy checks and the phone's request handler (P3.C1).
//
// Each case starts from a valid request and applies one fault, or none (a control). The fault itself
// says what must happen: a control is signed, and everything else is refused without asking the user.
// The field lists, limits and prefixes below come from the contract's typehashes and from
// docs/mobile_authenticator_design.md §5, not from the code under test, so a bug there is not copied here.
//
//   node src/fuzz-core.mjs run <seed> <iters>    prints one JSON object; exit 0 ok, 1 failure, 2 usage
//
// Every random choice comes from mulberry32(seed), and the policy's clock is a constant, so a seed
// replays exactly. The device key is a throwaway made from the seed. It never appears in a result.
import fs from 'node:fs';
import { inspect } from 'node:util';
import { pathToFileURL } from 'node:url';
import { TypedDataEncoder, computeAddress, getAddress, recoverAddress } from 'ethers';
import { decodeRequest, decodeResponse } from 'two-factor-authenticator-core/transport.mjs';
import { validateRequest, signRequest, summarize } from 'two-factor-authenticator-core/core.mjs';
import { handleRequest } from 'two-factor-authenticator-core/device-app.mjs';

const REAL_TARGETS = { decodeRequest, decodeResponse, validateRequest, signRequest, summarize, handleRequest };

// ---------------------------------------------------------------- the rules

const FIELDS = {
  Enroll: { account: 'address', authenticator: 'address', guardian: 'address', backup: 'address', nonce: 'uint256', deadline: 'uint256' },
  SecureTransfer: { from: 'address', to: 'address', amount: 'uint256', nonce: 'uint256', deadline: 'uint256' },
  SetAuthenticator: { account: 'address', newAuthenticator: 'address', nonce: 'uint256', deadline: 'uint256' },
  SetGuardian: { account: 'address', newGuardian: 'address', nonce: 'uint256', deadline: 'uint256' },
  SetBackup: { account: 'address', newBackup: 'address', nonce: 'uint256', deadline: 'uint256' },
};
const TYPES = Object.keys(FIELDS);
const OPTIONAL_ROLES = ['guardian', 'backup', 'newAuthenticator', 'newGuardian', 'newBackup'];  // zero means unset
const MAX_VALIDITY = { Enroll: 3600, SecureTransfer: 900, SetAuthenticator: 3600, SetGuardian: 3600, SetBackup: 3600 };
const MAX_TEXT = 4096;
const UINT256 = 1n << 256n;
const ZERO = `0x${'0'.repeat(40)}`;

const NOW = 1_800_000_000;
const NAMES = ['TwoFactorToken', 'E202FA Token'];
const CHAIN = 1337;
const CONTRACT = getAddress('0x5fbdb2315678afecb367f032d93f642f64180aa3');
const OTHER_CHAIN = 31337;                       // also on the allowlist, with another contract
const OTHER_CONTRACT = getAddress('0xe7f1725e7734ce288f8367e1bb143e90bb3f0512');

const policyFor = (name) => ({
  now: NOW,
  chains: {
    [CHAIN]: { contracts: [CONTRACT], tokens: { [CONTRACT]: { name, symbol: 'T2F', decimals: 18 } } },
    [OTHER_CHAIN]: { contracts: [OTHER_CONTRACT], tokens: { [OTHER_CONTRACT]: { name, symbol: 'T2F', decimals: 18 } } },
  },
});

// ---------------------------------------------------------------- randomness

function mulberry32(a) {
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randomness(seed) {
  const next = mulberry32(seed);
  const below = (n) => Math.floor(next() * n);
  const hex = (digits) => Array.from({ length: digits }, () => below(16).toString(16)).join('');
  return {
    below,
    hex,
    pick: (list) => list[below(list.length)],
    // The last digits are letters, so every address has a checksum that can be broken.
    address: () => getAddress(`0x${hex(36)}abcd`),
  };
}

// ---------------------------------------------------------------- valid input

function validRequest(r, type, name) {
  const message = {};
  for (const [field, kind] of Object.entries(FIELDS[type])) {
    if (kind === 'address') {
      const address = OPTIONAL_ROLES.includes(field) && r.below(4) === 0 ? ZERO : r.address();
      message[field] = r.pick([address, address.toLowerCase()]);
    } else if (field === 'deadline') {
      message[field] = String(NOW + r.pick([1, MAX_VALIDITY[type], 1 + r.below(MAX_VALIDITY[type])]));
    } else if (field === 'amount') {
      message[field] = r.pick(['0', String(UINT256 - 1n), String(BigInt(`0x${r.hex(20)}`))]);
    } else {
      message[field] = r.pick([String(r.below(1000)), r.below(1000)]);
    }
  }
  return {
    domain: { name, version: '1', chainId: r.pick([CHAIN, String(CHAIN)]), verifyingContract: r.pick([CONTRACT, CONTRACT.toLowerCase()]) },
    primaryType: type,
    message,
  };
}

/** The digest the contract computes, straight from the typed data. */
function expectedDigest({ domain, primaryType, message }) {
  const types = { [primaryType]: Object.entries(FIELDS[primaryType]).map(([name, type]) => ({ name, type })) };
  return TypedDataEncoder.hash({ ...domain, chainId: BigInt(domain.chainId) }, types, message);
}

// ---------------------------------------------------------------- building faulty input

const REQUEST = { prefix: 'twofa:req:1:', other: 'twofa:sig:1:', textField: 'expectedDevice' };
const RESPONSE = { prefix: 'twofa:sig:1:', other: 'twofa:req:1:', textField: 'digest' };

const base64url = (bytes) => Buffer.from(bytes).toString('base64url');
const pack = (codec, payload) => codec.prefix + base64url(JSON.stringify(payload));

/** A copy of `object` with one own key set, `__proto__` included. */
function withKey(object, key, value) {
  return Object.defineProperty({ ...object }, key, { value, enumerable: true, configurable: true, writable: true });
}
function withoutKey(object, key) {
  const { [key]: _, ...rest } = object;
  return rest;
}

// Values no address, integer, string or object field may hold. ODD throws if anything converts it.
const ODD = { toString: 1, valueOf: 1 };
const HTML = ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>'];
const NOT_OBJECTS = [null, [], [1], 7, 'x', true];
const PROTOTYPE_KEYS = ['__proto__', 'constructor', 'prototype'];

/** Texts a decoder must refuse. Each is valid apart from the one fault. (r, codec, payload) => text */
const ENCODING = [
  // the prefix
  (r, codec, payload) => codec.other + base64url(JSON.stringify(payload)),
  (r, codec, payload) => pack(codec, payload).replace(':1:', ':2:'),
  (r, codec, payload) => pack(codec, payload).replace('twofa', 'TWOFA'),
  (r, codec, payload) => ` ${pack(codec, payload)}`,
  (r, codec, payload) => pack(codec, payload).slice(codec.prefix.length),
  () => '',
  // not a text at all
  (r, codec, payload) => r.pick([null, 7, true, {}, ODD, [pack(codec, payload)]]),
  // base64url
  (r, codec, payload) => { const text = pack(codec, payload); return text.slice(0, -1 - r.below(text.length - codec.prefix.length)); },
  (r, codec, payload) => pack(codec, payload) + r.pick(['!', '.', '=', '+', '/', ' ', '\n', '\t', '\0', '\u00e9']),
  (r, codec, payload) => {
    const text = pack(codec, payload);
    const at = codec.prefix.length + r.below(text.length - codec.prefix.length);
    return text.slice(0, at) + r.pick([' ', '\n', '\t', '\r']) + text.slice(at);
  },
  // The standard alphabet: '???' always encodes to a '/' (a '_' in base64url).
  (r, codec, payload) => codec.prefix + Buffer.from(JSON.stringify({ ...payload, [codec.textField]: '???' })).toString('base64').replace(/=+$/, ''),
  // UTF-8: a stray byte, an overlong form, a surrogate and a cut sequence, inside a string
  (r, codec, payload) => {
    const bytes = r.pick(['\xff', '\xc0\xaf', '\xed\xa0\x80', '\xe2\x82']);
    return codec.prefix + base64url(Buffer.from(JSON.stringify({ ...payload, [codec.textField]: bytes }), 'latin1'));
  },
  // the size limit: valid, but 4097 characters or a little more
  (r, codec, payload) => {
    const bytes = Math.ceil(((MAX_TEXT + 1 - codec.prefix.length) * 3) / 4) + r.below(100);
    const empty = JSON.stringify({ ...payload, [codec.textField]: '' }).length;
    return pack(codec, { ...payload, [codec.textField]: 'a'.repeat(bytes - empty) });
  },
  // JSON
  (r, codec) => codec.prefix + base64url(r.pick(['', 'not json', '{"a":', 'NaN', 'undefined', "{'a':1}"])),
  (r, codec, payload) => codec.prefix + base64url(JSON.stringify(payload) + r.pick(['}', 'x', '{}', ','])),
];

// A fault in a request says where it must be stopped:
// - refusedText: the decoder refuses it;
// - refusedRequest: it decodes, and the policy refuses it.
const refusedText = (payload, request) => ({ text: pack(REQUEST, payload), decodes: false, request });
const refusedRequest = (payload, request) => ({ text: pack(REQUEST, { ...payload, request }), decodes: true, request });

const inDomain = (c, key, value) => refusedRequest(c.payload, { ...c.request, domain: withKey(c.request.domain, key, value) });
const inMessage = (c, key, value) => refusedRequest(c.payload, { ...c.request, message: withKey(c.request.message, key, value) });
const inRequest = (c, key, value) => refusedRequest(c.payload, withKey(c.request, key, value));
const PART = { domain: inDomain, message: inMessage };
const parts = Object.keys(PART);

const SHAPE = [
  (r) => refusedText(r.pick([...NOT_OBJECTS, {}])),
  (r, c) => { const request = r.pick(NOT_OBJECTS); return refusedText({ ...c.payload, request }, request); },
  (r, c) => refusedText(withoutKey(c.payload, r.pick(['request', 'expectedDevice']))),
  (r, c) => refusedText({ ...c.payload, expectedDevice: r.pick([null, 7, [], {}, ODD]) }),
  (r, c) => refusedRequest(c.payload, r.pick([{}, ODD])),
  (r, c) => inRequest(c, 'domain', r.pick([...NOT_OBJECTS, {}, ODD])),
  (r, c) => inRequest(c, 'message', r.pick([...NOT_OBJECTS, {}, ODD])),
  (r, c) => inRequest(c, 'primaryType', r.pick([null, 7, '', 'Permit', c.type.toLowerCase(), [c.type], {}, ODD])),
  (r, c) => inRequest(c, 'primaryType', r.pick(TYPES.filter((type) => type !== c.type))),   // another type's fields
  (r, c) => refusedRequest(c.payload, withoutKey(c.request, r.pick(['domain', 'primaryType', 'message']))),
  (r, c) => { const part = r.pick(parts); return inRequest(c, part, withoutKey(c.request[part], r.pick(Object.keys(c.request[part])))); },
  (r, c) => PART[r.pick(parts)](c, r.pick(['memo', 'salt', 'description']), r.pick(['Gift', 1, null, ...HTML])),
  (r, c) => { const part = r.pick(parts); return PART[part](c, r.pick(Object.keys(c.request[part])), r.pick([ODD, {}, [], true])); },
];

const PROTOTYPE = [
  (r, c) => PART[r.pick(parts)](c, r.pick(PROTOTYPE_KEYS), r.pick([{ polluted: true }, 'x', null])),
  (r, c) => inRequest(c, 'primaryType', r.pick([...PROTOTYPE_KEYS, 'toString', 'hasOwnProperty'])),
  (r, c) => inDomain(c, 'chainId', r.pick(PROTOTYPE_KEYS)),
  // the valid object, moved under one of the keys
  (r, c) => { const part = r.pick(parts); return inRequest(c, part, withKey({}, r.pick(PROTOTYPE_KEYS), c.request[part])); },
  (r, c) => refusedRequest(c.payload, withKey({}, r.pick(PROTOTYPE_KEYS), c.request)),
  (r, c) => refusedText(withKey({}, r.pick(PROTOTYPE_KEYS), c.payload)),
];

/** Spellings of the integer `v`, or values near it, that are not a plain decimal below 2^256. */
const NOT_UINTS = [
  (v) => `-${v}`, () => '-1', () => -1,
  (v) => `${v}.5`, (v) => `${v}.0`, () => 1.5,
  (v) => `0x${v.toString(16)}`, (v) => `${v}e0`, () => '1e18', (v) => `0${v}`, (v) => `+${v}`,
  () => String(UINT256), (v) => String(UINT256 + v),
  () => 2 ** 53, () => 1e21,
  () => '', (v) => ` ${v}`, (v) => `${v}\n`, () => 'NaN', () => 'Infinity', () => null,
];
const NUMBER = NOT_UINTS.map((spell) => (r, c) => {
  const fields = Object.keys(FIELDS[c.type]).filter((field) => FIELDS[c.type][field] === 'uint256');
  const field = r.pick([...fields, 'chainId']);
  if (field === 'chainId') return inDomain(c, field, spell(BigInt(CHAIN)));
  return inMessage(c, field, spell(BigInt(c.request.message[field])));
});

/** The address with the case of one letter changed. It still mixes cases, so it claims a checksum. */
function badChecksum(r, address) {
  const good = getAddress(address);
  const start = r.below(40);
  for (let i = 0; i < 40; i += 1) {
    const at = 2 + ((start + i) % 40);
    const letter = good[at];
    const flipped = letter === letter.toLowerCase() ? letter.toUpperCase() : letter.toLowerCase();
    const out = good.slice(0, at) + flipped + good.slice(at + 1);
    if (flipped !== letter && /[a-f]/.test(out.slice(2)) && /[A-F]/.test(out)) return out;
  }
  throw new Error('every generated address has a checksum to break');
}
const NOT_ADDRESSES = [
  (r, a) => a.slice(0, -1), (r, a) => `${a}0`, () => '', () => '0x',
  (r, a) => { const at = 2 + r.below(40); return `${a.slice(0, at)}g${a.slice(at + 1)}`; },
  (r, a) => ` ${a}`, (r, a) => `${a}\n`,
  (r, a) => badChecksum(r, a),
  (r) => r.pick(HTML), (r, a) => a + r.pick(HTML),
  (r, a) => [a], () => ODD, () => null, () => 7, () => ({}),
];
// Each fault once in the message and once in verifyingContract.
const ADDRESS = NOT_ADDRESSES.flatMap((spoil) => [
  (r, c) => {
    const field = r.pick(Object.keys(FIELDS[c.type]).filter((name) => FIELDS[c.type][name] === 'address'));
    return inMessage(c, field, spoil(r, r.address()));
  },
  (r, c) => inDomain(c, 'verifyingContract', spoil(r, CONTRACT)),
]);

const DOMAIN = [
  (r, c) => inDomain(c, 'chainId', r.pick([0, 1, '1', 11155111, CHAIN + 1])),
  (r, c) => inDomain(c, 'chainId', OTHER_CHAIN),                    // listed, but not with this contract
  (r, c) => inDomain(c, 'verifyingContract', r.address()),
  (r, c) => inDomain(c, 'verifyingContract', r.pick([ZERO, OTHER_CONTRACT])),
  (r, c) => inDomain(c, 'name', NAMES.find((name) => name !== c.name)),
  (r, c) => inDomain(c, 'name', r.pick(['', c.name.toLowerCase(), `${c.name} `, null, [c.name], ODD, ...HTML])),
  (r, c) => inDomain(c, 'version', r.pick(['', '2', '01', '1.0', 1, null, ['1'], ODD])),
];

const DEADLINE = [
  () => NOW, () => NOW - 1, () => 0, (r) => r.below(NOW),
  (r, max) => NOW + max + 1, (r, max) => NOW + max + 1 + r.below(1e9), () => UINT256 - 1n,
].map((deadline) => (r, c) => inMessage(c, 'deadline', String(deadline(r, MAX_VALIDITY[c.type]))));

const RESPONSE_SHAPE = [
  (r) => r.pick([...NOT_OBJECTS, {}, ODD]),
  (r, payload) => withoutKey(payload, r.pick(['digest', 'signature'])),
  (r, payload) => ({ ...payload, [r.pick(['digest', 'signature'])]: r.pick([null, 7, true, [], ['0x'], {}, ODD]) }),
  (r, payload) => withKey({}, r.pick(PROTOTYPE_KEYS), payload),
];

const encodingFault = (corrupt) => (r, c) => ({ text: corrupt(r, REQUEST, c.payload), decodes: false });
const responseFault = (makeText) => (r) => ({ response: true, text: makeText(r, { digest: `0x${r.hex(64)}`, signature: `0x${r.hex(130)}` }) });

const FAULTS = {
  encoding: ENCODING.map(encodingFault),
  shape: SHAPE,
  prototype: PROTOTYPE,
  number: NUMBER,
  address: ADDRESS,
  domain: DOMAIN,
  deadline: DEADLINE,
  response: [
    ...ENCODING.map((corrupt) => responseFault((r, payload) => corrupt(r, RESPONSE, payload))),
    ...RESPONSE_SHAPE.map((spoil) => responseFault((r, payload) => pack(RESPONSE, spoil(r, payload)))),
  ],
};
const CATEGORIES = Object.keys(FAULTS);

// ---------------------------------------------------------------- the plan of a run

/**
 * Makes the cases of a run, in order. The first ones are each type's control and each category once.
 * After those, every fifth case is a control. Each category goes through its faults in turn.
 */
function caseMaker(r) {
  let controls = 0;
  const used = Object.fromEntries(CATEGORIES.map((category) => [category, 0]));
  return (iter) => {
    const opening = TYPES.length + CATEGORIES.length;
    const control = iter < TYPES.length || (iter >= opening && iter % 5 === 0);
    const type = control ? TYPES[controls % TYPES.length] : r.pick(TYPES);
    const name = r.pick(NAMES);
    const request = validRequest(r, type, name);
    const base = { type, name, request, payload: { request, expectedDevice: r.address() } };
    if (control) {
      controls += 1;
      return { ...base, category: `control/${type}`, text: pack(REQUEST, base.payload) };
    }
    const category = iter < opening ? CATEGORIES[iter - TYPES.length] : r.pick(CATEGORIES);
    const fault = FAULTS[category][used[category] % FAULTS[category].length];
    used[category] += 1;
    return { name, category, ...fault(r, base) };
  };
}

// ---------------------------------------------------------------- the checks

/** Calls a target. The outcome is { value } or { error }. */
async function attempt(call) {
  try { return { value: await call() }; } catch (error) { return { error, threw: true }; }
}

const isText = (value) => typeof value === 'string' && value.length > 0;
const threw = (name, error) => `${name} threw ${error?.constructor?.name ?? typeof error}`;

/** What is wrong with a refusal, or null. A refusal is a plain Error or { ok: false, errors }, with text. */
function refusalProblem(name, { threw: failed, error, value }) {
  if (failed) {
    if (error?.constructor !== Error) return `${threw(name, error)} instead of a plain Error`;
    return isText(error.message) ? null : `${name} threw an Error without a message`;
  }
  if (value?.ok !== false) return `${name} accepted bad input`;
  if (!Array.isArray(value.errors) || value.errors.length === 0 || !value.errors.every(isText)) return `${name} refused without saying why`;
  return 'signature' in value ? `${name} returned a signature with its refusal` : null;
}

function linesProblem(name, lines) {
  if (!Array.isArray(lines) || lines.length === 0 || !lines.every(isText)) return `${name} did not give lines of text`;
  return lines.some((line) => /[<\p{Cc}]/u.test(line)) ? `${name} gave a line with markup or a control character` : null;
}

function signatureProblem(name, c, device, signed) {
  const digest = expectedDigest(c.request);
  if (signed?.digest !== digest) return `${name} gave the wrong digest`;
  try {
    return recoverAddress(digest, signed.signature) === device.address ? null : `${name} signed with another key`;
  } catch {
    return `${name} gave a malformed signature`;
  }
}

/** Runs one case, and returns its first problem or null. `call` wraps every call to a target. */
async function checkCase(c, targets, device, call) {
  const policy = policyFor(c.name);
  // Each target gets its own copy, as if it had decoded the text itself.
  const onRequest = (name, ...rest) => call(() => targets[name](JSON.parse(JSON.stringify(c.request)), policy, ...rest));

  if (c.response) return refusalProblem('decodeResponse', await call(() => targets.decodeResponse(c.text)));

  const shown = [];
  const app = { privateKey: device.key, policy, approve: async (lines) => { shown.push(lines); return true; } };
  const decoded = await call(() => targets.decodeRequest(c.text));
  const control = c.category.startsWith('control/');

  if (control || c.decodes) {
    if (decoded.threw) return `${threw('decodeRequest', decoded.error)} on a well-formed request`;
    if (pack(REQUEST, decoded.value) !== c.text) return 'decodeRequest changed the request';
  } else {
    const problem = refusalProblem('decodeRequest', decoded);
    if (problem) return problem;
  }

  if (!control) {
    if (c.request !== undefined) {
      for (const [name, ...rest] of [['validateRequest'], ['summarize'], ['signRequest', device.key]]) {
        const problem = refusalProblem(name, await onRequest(name, ...rest));
        if (problem) return problem;
      }
    }
    const handled = await call(() => targets.handleRequest(c.text, app));
    if (shown.length > 0) return 'approve was called for bad input';
    return refusalProblem('handleRequest', handled);
  }

  const checked = await onRequest('validateRequest');
  if (checked.threw) return `${threw('validateRequest', checked.error)} on a valid request`;
  if (checked.value?.ok !== true) return 'validateRequest refused a valid request';

  const summary = await onRequest('summarize');
  if (summary.threw) return `${threw('summarize', summary.error)} on a valid request`;
  const signed = await onRequest('signRequest', device.key);
  if (signed.threw) return `${threw('signRequest', signed.error)} on a valid request`;
  if (signed.value?.ok !== true) return 'signRequest refused a valid request';
  const direct = linesProblem('summarize', summary.value) ?? linesProblem('signRequest', signed.value.lines)
    ?? signatureProblem('signRequest', c, device, signed.value);
  if (direct) return direct;

  const handled = await call(() => targets.handleRequest(c.text, app));
  if (handled.threw) return `${threw('handleRequest', handled.error)} on a valid request`;
  if (shown.length !== 1) return `approve was called ${shown.length} times for a valid request`;
  const answer = await call(() => targets.decodeResponse(handled.value));
  if (answer.threw) return `${threw('decodeResponse', answer.error)} on the handler's response`;
  return linesProblem('approve', shown[0]) ?? signatureProblem('handleRequest', c, device, answer.value);
}

/** Every own property of Object.prototype, to see whether a case changed one. */
const prototypeState = () => Object.getOwnPropertyDescriptors(Object.prototype);
function sameState(before, after) {
  const keys = Reflect.ownKeys(before);
  return keys.length === Reflect.ownKeys(after).length
    && keys.every((key) => key in after && ['value', 'get', 'set'].every((slot) => Object.is(before[key][slot], after[key][slot])));
}

/** True if an outcome holds the key, in an error (its stack and cause too), a value or a response's body. */
function holdsKey(outcome, key) {
  const all = { depth: Infinity, maxArrayLength: Infinity, maxStringLength: Infinity, showHidden: true };
  const body = typeof outcome.value === 'string' ? Buffer.from(outcome.value.split(':').at(-1), 'base64url').toString('latin1') : '';
  return `${inspect(outcome, all)} ${body}`.toLowerCase().includes(key.slice(2));
}

// ---------------------------------------------------------------- the public interface

const isSeed = (n) => Number.isInteger(n) && n >= 0 && n < 2 ** 32;       // all that mulberry32 can tell apart
const isCount = (n) => Number.isSafeInteger(n) && n > 0;

/**
 * Runs `iters` cases from `seed`, and stops at the first failure.
 * Resolves to { ok, seed, iters, accepted, refused, categories, failure }, where failure is null or
 * { iter, category, problem, input }. `targets` replaces some of the real functions, for tests.
 */
export async function run(seed, iters, { targets } = {}) {
  if (!isSeed(seed) || !isCount(iters)) throw new Error('seed must be an integer from 0 to 2^32-1, and iters a positive integer');
  const used = { ...REAL_TARGETS, ...targets };
  const r = randomness(seed);
  const key = `0x11${r.hex(62)}`;                                         // 0x11... is always a valid key
  const device = { key, address: computeAddress(key) };
  const nextCase = caseMaker(r);
  const before = prototypeState();

  const result = { ok: true, seed, iters, accepted: 0, refused: 0, categories: {}, failure: null };
  for (let iter = 0; iter < iters; iter += 1) {
    const c = nextCase(iter);
    let leaked = false;
    const call = async (target) => {
      const outcome = await attempt(target);
      leaked ||= holdsKey(outcome, key);
      return outcome;
    };
    const found = await checkCase(c, used, device, call);
    // These two are checked after every case, and come first: they matter more than a wrong verdict.
    const problem = (leaked && 'an output or error holds the device key')
      || (!sameState(before, prototypeState()) && 'Object.prototype changed')
      || found;
    if (problem) return { ...result, ok: false, failure: { iter, category: c.category, problem, input: c.text } };
    result.categories[c.category] = (result.categories[c.category] ?? 0) + 1;
    result[c.category.startsWith('control/') ? 'accepted' : 'refused'] += 1;
  }
  return result;
}

/** The command line, without the process: prints the result and returns the exit code. */
export async function main(args, options) {
  const [mode, seed, iters] = args;
  const numbers = [seed, iters].every((text) => /^[0-9]+$/.test(text ?? ''));
  if (args.length !== 3 || mode !== 'run' || !numbers || !isSeed(Number(seed)) || !isCount(Number(iters))) {
    console.error('usage: node src/fuzz-core.mjs run <seed 0..4294967295> <iters 1..>');
    return 2;
  }
  const result = await run(Number(seed), Number(iters), options);
  console.log(JSON.stringify(result, null, 2));
  return result.ok ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  process.exitCode = await main(process.argv.slice(2));
}
