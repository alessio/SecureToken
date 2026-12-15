'use strict';
// Option validation and the anvil command line (S1.5a, #48).

const DEFAULTS = { accounts: 10, balance: 1000, port: 0, bin: 'anvil', readyTimeoutMs: 30000 };
const KEYS = new Set(['chainId', 'hardfork', 'accounts', 'balance', 'mnemonic', 'port', 'bin', 'readyTimeoutMs']);

function fail(msg) { throw new TypeError(`startAnvil: ${msg}`); }
const isInt = (v) => Number.isSafeInteger(v);
const nonEmpty = (v) => typeof v === 'string' && v.length > 0;

const RULES = {
  chainId: [(v) => isInt(v) && v >= 1, 'a positive safe integer'],
  hardfork: [nonEmpty, 'a non-empty string'],
  accounts: [(v) => isInt(v) && v >= 1, 'an integer >= 1'],
  balance: [(v) => isInt(v) && v >= 0, 'an integer >= 0'],
  mnemonic: [nonEmpty, 'a non-empty string'],
  port: [(v) => isInt(v) && v >= 0 && v <= 65535, 'an integer from 0 to 65535'],
  bin: [nonEmpty, 'a non-empty string'],
  readyTimeoutMs: [(v) => isInt(v) && v >= 1, 'an integer >= 1'],
};

// Returns the options with defaults filled in. Throws TypeError on anything invalid.
function validateOptions(options) {
  if (options === null || typeof options !== 'object' || Array.isArray(options)) fail('options must be an object');
  for (const key of Object.keys(options)) if (!KEYS.has(key)) fail(`unknown option "${key}"`);
  for (const key of ['chainId', 'hardfork']) if (options[key] === undefined) fail(`"${key}" is required`);
  const out = { ...DEFAULTS, ...options };
  for (const key of Object.keys(options)) {
    const [ok, what] = RULES[key];
    if (!ok(options[key])) fail(`"${key}" must be ${what}`);
  }
  return out;
}

// The anvil arguments, in a fixed order. Never passes the flags the README lists.
function buildArgs(o) {
  const args = ['--host', '127.0.0.1', '--port', String(o.port), '--chain-id', String(o.chainId),
    '--hardfork', o.hardfork, '--accounts', String(o.accounts), '--balance', String(o.balance)];
  if (o.mnemonic !== undefined) args.push('--mnemonic', o.mnemonic);
  return args;
}

module.exports = { validateOptions, buildArgs };
