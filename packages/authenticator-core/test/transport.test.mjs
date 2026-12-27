// The canonical QR codec: round trips, refusals, the size limit, and the package's exports.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  encodeRequest, decodeRequest, encodeResponse, decodeResponse, REQUEST_PREFIX, RESPONSE_PREFIX, MAX_TEXT,
} from '../src/transport.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const vectors = JSON.parse(fs.readFileSync(path.join(here, '..', 'vectors', 'vectors.json'), 'utf8'));
const b64 = (bytes) => Buffer.from(bytes).toString('base64url');
const json = (value) => b64(JSON.stringify(value));

/** Payloads that no codec may accept, whatever the prefix. */
const BROKEN = [
  '', 'A', 'abc!', 'ab cd', 'eyJ9+/', 'e30=',                   // bad base64url
  b64([0x7b, 0x22, 0x61, 0x22, 0x3a, 0x22, 0xff, 0x22, 0x7d]),  // invalid UTF-8 inside a JSON string
  b64('not json'), b64('{"a":'),                                // bad JSON
  json(null), json([]), json([1]), json(7), json('x'), json(true),
];

/** The codec refuses with a plain Error (never a TypeError or a SyntaxError) that says what was malformed. */
function refuses(decode, text, start) {
  assert.throws(() => decode(text), (e) => e.constructor === Error && e.message.startsWith(start), text.slice(0, 80));
}

test('the request of every positive vector round-trips', () => {
  assert.ok(vectors.positive.length > 0);
  for (const v of vectors.positive) {
    const payload = { request: v.request, expectedDevice: vectors.deviceAddress };
    assert.deepEqual(decodeRequest(encodeRequest(payload)), payload, v.id);
  }
});

test('a malformed request throws a plain Error', () => {
  const device = vectors.deviceAddress;
  const table = [
    ...BROKEN,
    json({}), json({ request: {} }), json({ expectedDevice: device }),
    json({ request: null, expectedDevice: device }), json({ request: [], expectedDevice: device }),
    json({ request: 'x', expectedDevice: device }), json({ request: 7, expectedDevice: device }),
    json({ request: {}, expectedDevice: 7 }),
  ];
  for (const body of table) refuses(decodeRequest, REQUEST_PREFIX + body, 'malformed 2FA request');
});

test('a malformed response throws a plain Error, null included', () => {
  const table = [...BROKEN, json({}), json({ digest: '0x' }), json({ signature: '0x' }), json({ digest: 1, signature: '0x' })];
  for (const body of table) refuses(decodeResponse, RESPONSE_PREFIX + body, 'malformed signature response');
});

/** An encoded text of exactly `length` characters, made by padding one string field. */
function sized(encode, payload, length) {
  for (let pad = 0; pad < length; pad += 1) {
    const text = encode({ ...payload, ...padded(payload, pad) });
    if (text.length === length) return text;
    if (text.length > length) break;
  }
  throw new Error(`no payload encodes to ${length} characters`);
}
const padded = (payload, pad) => ('request' in payload
  ? { request: { pad: 'a'.repeat(pad) } }
  : { digest: 'a'.repeat(pad) });

test('a text of 4096 characters is allowed and a longer one is refused, for both', () => {
  assert.equal(MAX_TEXT, 4096);
  const codecs = [
    [encodeRequest, decodeRequest, { request: {}, expectedDevice: '0x' }, 'malformed 2FA request'],
    [encodeResponse, decodeResponse, { digest: '', signature: '0x' }, 'malformed signature response'],
  ];
  for (const [encode, decode, payload, start] of codecs) {
    const full = sized(encode, payload, MAX_TEXT);
    assert.doesNotThrow(() => decode(full));
    refuses(decode, full + 'A', start);                              // 4097
    refuses(decode, sized(encode, payload, MAX_TEXT + 2), start);    // the next well-formed length
  }
});

test('the package exports resolve by name', async () => {
  const transport = await import('two-factor-authenticator-core/transport.mjs');
  assert.equal(typeof transport.decodeRequest, 'function');
  const app = await import('two-factor-authenticator-core/device-app.mjs');
  assert.equal(typeof app.handleRequest, 'function');
});
