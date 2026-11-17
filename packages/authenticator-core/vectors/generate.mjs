// Generates vectors/vectors.json. Run once per core change; native ports must reproduce every field.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateRequest, summarize, digest, signRequest, deviceAddress, TYPES } from '../src/core.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const NOW = 1_800_000_000;
const CHAIN = 1337;
const CONTRACT = '0x00000000000000000000000000000000000000c0';
const ALICE = '0x00000000000000000000000000000000000000a1';
const BOB = '0x00000000000000000000000000000000000000b0';
const GUARD = '0x00000000000000000000000000000000000000e0';
const BACKUP = '0x00000000000000000000000000000000000000f0';
const DEVICE_KEY = '0x' + '11'.repeat(32);
const policy = { now: NOW, chains: { [CHAIN]: { contracts: [CONTRACT], tokens: { [CONTRACT]: { symbol: 'T2F', decimals: 18 } } } } };
const domain = { name: 'TwoFactorToken', version: '1', chainId: CHAIN, verifyingContract: CONTRACT };

const positive = [
  { id: 'transfer-basic', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '40000000000000000000', nonce: '3', deadline: String(NOW + 600) } } },
  { id: 'transfer-max-window', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW + 900) } } },
  { id: 'enroll-with-roles', request: { domain, primaryType: 'Enroll', message: { account: ALICE, authenticator: deviceAddress(DEVICE_KEY), guardian: GUARD, backup: BACKUP, nonce: '0', deadline: String(NOW + 3600) } } },
  { id: 'enroll-no-roles', request: { domain, primaryType: 'Enroll', message: { account: ALICE, authenticator: deviceAddress(DEVICE_KEY), guardian: '0x0000000000000000000000000000000000000000', backup: '0x0000000000000000000000000000000000000000', nonce: '0', deadline: String(NOW + 3600) } } },
  { id: 'disable-2fa', request: { domain, primaryType: 'SetAuthenticator', message: { account: ALICE, newAuthenticator: '0x0000000000000000000000000000000000000000', nonce: '5', deadline: String(NOW + 3600) } } },
  { id: 'set-guardian', request: { domain, primaryType: 'SetGuardian', message: { account: ALICE, newGuardian: GUARD, nonce: '6', deadline: String(NOW + 3600) } } },
  { id: 'set-backup', request: { domain, primaryType: 'SetBackup', message: { account: ALICE, newBackup: BACKUP, nonce: '7', deadline: String(NOW + 3600) } } },
];

const negative = [
  { id: 'reject-unknown-type', request: { domain, primaryType: 'Permit', message: {} }, expect: 'unknown primaryType' },
  { id: 'reject-other-chain', request: { domain: { ...domain, chainId: 1 }, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW + 600) } }, expect: 'chainId 1 is not on the allowlist' },
  { id: 'reject-unlisted-contract', request: { domain: { ...domain, verifyingContract: '0x00000000000000000000000000000000000000ff' }, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW + 600) } }, expect: 'verifyingContract is not on the allowlist' },
  { id: 'reject-extra-field', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW + 600), memo: 'hi' } }, expect: 'message fields must be exactly' },
  { id: 'reject-negative-amount', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '-1', nonce: '0', deadline: String(NOW + 600) } }, expect: 'amount must be a non-negative integer' },
  { id: 'reject-expired', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW - 1) } }, expect: 'deadline has passed' },
  { id: 'reject-window-too-long', request: { domain, primaryType: 'SecureTransfer', message: { from: ALICE, to: BOB, amount: '1', nonce: '0', deadline: String(NOW + 901) } }, expect: 'more than 900 seconds away' },
];

const out = {
  description: 'Reference vectors for the TwoFactorToken authenticator core. Native implementations must match every field.',
  policy,
  deviceKey: DEVICE_KEY,
  deviceAddress: deviceAddress(DEVICE_KEY),
  positive: positive.map(({ id, request }) => {
    const r = signRequest(request, policy, DEVICE_KEY);
    if (!r.ok) throw new Error(`${id} should validate: ${r.errors.join('; ')}`);
    return { id, request, primaryType: request.primaryType, digest: r.digest, summary: r.lines, signature: r.signature };
  }),
  negative: negative.map(({ id, request, expect }) => {
    const v = validateRequest(request, policy);
    if (v.ok) throw new Error(`${id} should be rejected`);
    if (!v.errors.some((e) => e.includes(expect))) throw new Error(`${id}: expected "${expect}", got ${v.errors.join('; ')}`);
    return { id, request, expectedError: expect };
  }),
};
fs.writeFileSync(path.join(here, 'vectors.json'), JSON.stringify(out, null, 2) + '\n');
console.log(`wrote ${out.positive.length} positive and ${out.negative.length} negative vectors`);
