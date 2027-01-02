// Unit tests for the reference signing core. Every rejection path has its own test.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { inspect } from 'node:util';
import { Wallet, verifyTypedData, getAddress, TypedDataEncoder } from 'ethers';
import { validateRequest, summarize, digest, signRequest, deviceAddress, TYPES } from '../src/core.mjs';

const CHAIN = 1337;
const CONTRACT = '0x00000000000000000000000000000000000000c0';
const TOKEN_ADDR = '0x00000000000000000000000000000000000000d0';
const ALICE = '0x00000000000000000000000000000000000000a1';
const BOB = '0x00000000000000000000000000000000000000b0';
const NOW = 1_800_000_000;
const policy = {
  now: NOW,
  chains: { [CHAIN]: { contracts: [CONTRACT], tokens: { [CONTRACT]: { symbol: 'T2F', decimals: 18 } } } },
};
const DEVICE_KEY = '0x' + '11'.repeat(32);

function transfer(overrides = {}) {
  return {
    domain: { name: 'TwoFactorToken', version: '1', chainId: CHAIN, verifyingContract: CONTRACT },
    primaryType: 'SecureTransfer',
    message: { from: ALICE, to: BOB, amount: '40000000000000000000', nonce: '3', deadline: String(NOW + 600), ...overrides },
  };
}

test('a well-formed transfer validates and renders the summary from its fields', () => {
  const r = transfer();
  assert.equal(validateRequest(r, policy).ok, true);
  const lines = summarize(r, policy);
  assert.equal(lines[0], 'Send 40.0 T2F');
  assert.match(lines[1], /^From 0x/);
  assert.match(lines[2], /^To 0x/);
});

test('rejects an unknown primaryType', () => {
  const r = { ...transfer(), primaryType: 'Permit' };
  const v = validateRequest(r, policy);
  assert.equal(v.ok, false);
  assert.match(v.errors.join(' '), /unknown primaryType/);
});

test('rejects a domain on another chain', () => {
  const r = transfer();
  r.domain.chainId = 1;
  assert.match(validateRequest(r, policy).errors.join(' '), /chainId 1 is not on the allowlist/);
});

test('rejects a verifyingContract not on the allowlist', () => {
  const r = transfer();
  r.domain.verifyingContract = '0x00000000000000000000000000000000000000ff';
  assert.match(validateRequest(r, policy).errors.join(' '), /verifyingContract is not on the allowlist/);
});

test('rejects a wrong domain name', () => {
  const r = transfer();
  r.domain.name = 'Other';
  assert.match(validateRequest(r, policy).errors.join(' '), /domain.name must be TwoFactorToken/);
});

test('rejects extra domain fields', () => {
  const r = transfer();
  r.domain.salt = '0x00';
  assert.match(validateRequest(r, policy).errors.join(' '), /domain fields must be exactly/);
});

test('rejects extra or missing message fields', () => {
  const extra = transfer();
  extra.message.memo = 'hi';
  assert.match(validateRequest(extra, policy).errors.join(' '), /message fields must be exactly/);
  const missing = transfer();
  delete missing.message.deadline;
  assert.match(validateRequest(missing, policy).errors.join(' '), /message fields must be exactly/);
});

test('rejects a bad address', () => {
  assert.match(validateRequest(transfer({ to: '0x1234' }), policy).errors.join(' '), /to is not an address/);
});

test('rejects negative and fractional amounts', () => {
  assert.match(validateRequest(transfer({ amount: '-1' }), policy).errors.join(' '), /amount must be a non-negative integer/);
  assert.match(validateRequest(transfer({ amount: '1.5' }), policy).errors.join(' '), /amount must be a non-negative integer/);
});

test('rejects an amount at or above 2^256', () => {
  const max = (1n << 256n).toString();
  assert.match(validateRequest(transfer({ amount: max }), policy).errors.join(' '), /below 2\^256/);
});

test('rejects an expired deadline', () => {
  assert.match(validateRequest(transfer({ deadline: String(NOW - 1) }), policy).errors.join(' '), /deadline has passed/);
});

test('rejects a transfer deadline further than the 15-minute window', () => {
  assert.match(validateRequest(transfer({ deadline: String(NOW + 901) }), policy).errors.join(' '), /more than 900 seconds away/);
});

test('signRequest refuses an invalid request and signs nothing', () => {
  const out = signRequest(transfer({ amount: '-1' }), policy, DEVICE_KEY);
  assert.equal(out.ok, false);
  assert.equal(out.signature, undefined);
});

test('the signature recovers to the device address', async () => {
  const r = transfer();
  const out = signRequest(r, policy, DEVICE_KEY);
  assert.equal(out.ok, true);
  const signer = getAddress(deviceAddress(DEVICE_KEY));
  const recovered = verifyTypedData(
    { name: 'TwoFactorToken', version: '1', chainId: CHAIN, verifyingContract: CONTRACT },
    { SecureTransfer: TYPES.SecureTransfer },
    { from: ALICE, to: BOB, amount: 40000000000000000000n, nonce: 3n, deadline: BigInt(NOW + 600) },
    out.signature,
  );
  assert.equal(getAddress(recovered), signer);
});

test('the digest changes when any signed field changes', () => {
  const base = digest(transfer());
  assert.notEqual(digest(transfer({ amount: '40000000000000000001' })), base);
  assert.notEqual(digest(transfer({ to: '0x00000000000000000000000000000000000000b1' })), base);
  assert.notEqual(digest(transfer({ nonce: '4' })), base);
  assert.notEqual(digest(transfer({ deadline: String(NOW + 601) })), base);
});

test('the summary shows the value the signature covers, not text from the request', () => {
  const r = transfer({ amount: '1000000000000000000' });
  r.message.description = 'Gift';            // extra text is rejected outright, so it cannot be shown instead
  assert.equal(validateRequest(r, policy).ok, false);
});

test('a disable request renders the Locked warning, and an empty role renders "none"', () => {
  const disable = {
    domain: { name: 'TwoFactorToken', version: '1', chainId: CHAIN, verifyingContract: CONTRACT },
    primaryType: 'SetAuthenticator',
    message: { account: ALICE, newAuthenticator: '0x0000000000000000000000000000000000000000', nonce: '5', deadline: String(NOW + 60) },
  };
  assert.equal(summarize(disable, policy)[1], 'New device none (disables 2FA, account becomes Locked)');
  const noRoles = {
    domain: { name: 'TwoFactorToken', version: '1', chainId: CHAIN, verifyingContract: CONTRACT },
    primaryType: 'Enroll',
    message: { account: ALICE, authenticator: deviceAddress(DEVICE_KEY), guardian: '0x0000000000000000000000000000000000000000', backup: '0x0000000000000000000000000000000000000000', nonce: '0', deadline: String(NOW + 60) },
  };
  assert.equal(summarize(noRoles, policy)[2], 'Guardian none');
});

// A policy that pins the token's ERC-20 name, which is also its EIP-712 domain name.
const NAMED = 'E202FA Token';
const namedPolicy = {
  now: NOW,
  chains: { [CHAIN]: { contracts: [CONTRACT], tokens: { [CONTRACT]: { name: NAMED, symbol: 'E202FA', decimals: 18 } } } },
};
function namedTransfer() {
  const r = transfer();
  r.domain.name = NAMED;
  return r;
}

test('a token pinned with a name accepts that domain name, and the digest uses it', () => {
  const r = namedTransfer();
  assert.deepEqual(validateRequest(r, namedPolicy).errors, []);
  assert.equal(digest(r), TypedDataEncoder.hash(
    { name: NAMED, version: '1', chainId: CHAIN, verifyingContract: CONTRACT },
    { SecureTransfer: TYPES.SecureTransfer },
    { from: ALICE, to: BOB, amount: 40000000000000000000n, nonce: 3n, deadline: BigInt(NOW + 600) },
  ));
});

test('the domain name comes from the policy, never from the request alone', () => {
  assert.match(validateRequest(transfer(), namedPolicy).errors.join(' '), /domain\.name must be E202FA Token/);
  assert.match(validateRequest(namedTransfer(), policy).errors.join(' '), /domain\.name must be TwoFactorToken/);
  // The contract is listed without a token entry, and only another chain pins the name.
  const elsewhere = { now: NOW, chains: { 1: namedPolicy.chains[CHAIN], [CHAIN]: { contracts: [CONTRACT] } } };
  assert.deepEqual(validateRequest(namedTransfer(), elsewhere).errors, ['domain.name must be TwoFactorToken']);
});

// The same address as CONTRACT, in upper case: token keys are compared without their case.
const UPPER = '0x' + CONTRACT.slice(2).toUpperCase();

test('a token key in another case gives the name', () => {
  const tokens = { [UPPER]: namedPolicy.chains[CHAIN].tokens[CONTRACT] };
  const upper = { now: NOW, chains: { [CHAIN]: { contracts: [CONTRACT], tokens } } };
  assert.deepEqual(validateRequest(namedTransfer(), upper).errors, []);
});

test('a policy that lists the token twice is refused, in either order', () => {
  const named = { name: NAMED, symbol: 'E202FA', decimals: 18 };
  const plain = { symbol: 'T2F', decimals: 6 };
  for (const tokens of [{ [CONTRACT]: named, [UPPER]: plain }, { [UPPER]: plain, [CONTRACT]: named }]) {
    const twice = { now: NOW, chains: { [CHAIN]: { contracts: [CONTRACT], tokens } } };
    for (const request of [transfer(), namedTransfer()]) {
      const out = signRequest(request, twice, DEVICE_KEY);
      assert.deepEqual(out, { ok: false, errors: ['the policy lists this token more than once'] });
    }
  }
  // Two equal entries count too, and for every type. One entry on each of two chains does not.
  const equal = { now: NOW, chains: { [CHAIN]: { contracts: [CONTRACT], tokens: { [CONTRACT]: named, [UPPER]: named } } } };
  for (const primaryType of ['SecureTransfer', 'Enroll']) {
    assert.equal(validateRequest({ ...namedTransfer(), primaryType }, equal).errors[0], 'the policy lists this token more than once');
  }
  const twoChains = { now: NOW, chains: { 1: namedPolicy.chains[CHAIN], ...namedPolicy.chains } };
  assert.deepEqual(validateRequest(namedTransfer(), twoChains).errors, []);
});

test('values of the wrong type return errors and never throw', () => {
  const bad = [{ toString: 1, valueOf: 1 }, {}, [], ['SecureTransfer'], ['1337'], 7, null];
  const cases = [];
  for (const v of bad) {
    cases.push(v);                                                             // the whole request
    cases.push({ ...transfer(), primaryType: v });
    cases.push({ ...transfer(), domain: v });
    cases.push({ ...transfer(), domain: { ...transfer().domain, chainId: v } });
    cases.push({ ...transfer(), message: v });
  }
  for (const request of cases) {
    const out = validateRequest(request, policy);
    assert.equal(out.ok, false, JSON.stringify(request));
    assert.ok(out.errors.length > 0, JSON.stringify(request));
  }
});

// A public test key (apps/console/scripts/chain.mjs). Its digits do not run in sequence, so a file path in the error's
// stack does not look like a part of it.
const KEY_DIGITS = '6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c';

/** The error for a key that both functions must refuse. It may not hold 6 digits of the key in a row, or any extra property. */
function keyError(run, key) {
  let error;
  assert.throws(run, (e) => { error = e; return true; });
  assert.deepEqual(Reflect.ownKeys(error).sort(), ['message', 'stack'], `the error has extra properties: ${error.message}`);
  const text = inspect(error, { showHidden: true, depth: null }).toLowerCase();
  const digits = String(key).toLowerCase().replace(/^0x/, '');
  for (let i = 0; i + 6 <= digits.length; i++) {
    assert.ok(!text.includes(digits.slice(i, i + 6)), `the error quotes the key: ${error.message}`);
  }
  return error.message;
}

test('a malformed private key is refused, and the error never quotes it (#193)', () => {
  const malformed = [
    KEY_DIGITS, '0X' + KEY_DIGITS, ' 0x' + KEY_DIGITS, '0x' + KEY_DIGITS + '\n',
    '0x' + KEY_DIGITS.slice(1), '0x' + KEY_DIGITS.slice(2), '0x02' + KEY_DIGITS, '0x04' + KEY_DIGITS.repeat(2),
    '0x' + KEY_DIGITS.slice(1) + 'z', '0x' + KEY_DIGITS.slice(1) + '\u0661', '0x', '',
    new Uint8Array(32).fill(17), BigInt('0x' + KEY_DIGITS), undefined, null,
    ['0x' + KEY_DIGITS], new String('0x' + KEY_DIGITS),   // not strings, but they read as a valid key
    // The public key of a device is not its private key, even though ethers can derive an address from it.
    new Wallet(DEVICE_KEY).signingKey.compressedPublicKey,
  ];
  for (const key of malformed) {
    for (const run of [() => signRequest(transfer(), policy, key), () => deviceAddress(key)]) {
      assert.equal(keyError(run, key), 'private key must be 0x and 64 hex digits');
    }
  }
  const order = 'fffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141';
  for (const key of ['0x' + '00'.repeat(32), '0x' + order, '0x' + 'ff'.repeat(32)]) {
    for (const run of [() => signRequest(transfer(), policy, key), () => deviceAddress(key)]) {
      assert.equal(keyError(run, key), 'private key is out of range');
    }
  }
});

test('private key hex may be in either case, up to the last valid key', () => {
  for (const digits of [KEY_DIGITS, 'fffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364140', '01'.padStart(64, '0')]) {
    const expected = new Wallet('0x' + digits).address;
    const mixed = digits.replace(/[a-f]/, (c) => c.toUpperCase());
    for (const key of ['0x' + digits, '0x' + digits.toUpperCase(), '0x' + mixed]) {
      assert.equal(deviceAddress(key), expected);
      const out = signRequest(transfer(), policy, key);
      const r = transfer();
      assert.equal(verifyTypedData({ ...r.domain, chainId: CHAIN }, { [r.primaryType]: TYPES[r.primaryType] }, r.message, out.signature), expected);
    }
  }
});
