import { test } from 'node:test';
import assert from 'node:assert/strict';
import { encodeRequest, decodeRequest, encodeResponse, decodeResponse, REQUEST_PREFIX, RESPONSE_PREFIX } from '../src/transport.mjs';

const request = {
  domain: { name: 'TwoFactorToken', version: '1', chainId: 1337, verifyingContract: '0x00000000000000000000000000000000000000c0' },
  primaryType: 'SecureTransfer',
  message: { from: '0x00000000000000000000000000000000000000a1', to: '0x00000000000000000000000000000000000000b0',
             amount: '40000000000000000000', nonce: '3', deadline: '1800000600' },
};

test('a request round-trips, with bigints carried as decimal strings', () => {
  const text = encodeRequest({ request, expectedDevice: '0x00000000000000000000000000000000000000d1' });
  assert.ok(text.startsWith(REQUEST_PREFIX));
  const back = decodeRequest(text);
  assert.deepEqual(back.request, request);
  assert.equal(back.expectedDevice, '0x00000000000000000000000000000000000000d1');
});

test('a response round-trips', () => {
  const text = encodeResponse({ digest: '0xabc', signature: '0x' + '11'.repeat(65) });
  assert.ok(text.startsWith(RESPONSE_PREFIX));
  assert.deepEqual(decodeResponse(text), { digest: '0xabc', signature: '0x' + '11'.repeat(65) });
});

test('text with the wrong prefix is refused, so a QR code of another app is not signed', () => {
  assert.throws(() => decodeRequest('https://example.com'), /not a 2FA request/);
  assert.throws(() => decodeResponse(REQUEST_PREFIX + 'xx'), /not a 2FA signature response/);
});

test('a request with no expected device is refused', () => {
  const bad = REQUEST_PREFIX + Buffer.from(JSON.stringify({ request })).toString('base64url');
  assert.throws(() => decodeRequest(bad), /malformed 2FA request/);
});
