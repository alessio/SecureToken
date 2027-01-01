// QR transport between the console and the phone app. Plain text, so any QR scanner can carry it.
// Request:  "twofa:req:1:" + base64url(JSON { request, expectedDevice })
// Response: "twofa:sig:1:" + base64url(JSON { digest, signature })
// The phone app recomputes everything from the request it receives. The console checks the response
// against its own digest and the expected device address before sending anything on chain.
// A decoder throws only a plain Error, whatever the text.

export const REQUEST_PREFIX = 'twofa:req:1:';
export const RESPONSE_PREFIX = 'twofa:sig:1:';
// The longest text a decoder reads. The largest real request is about 690 characters.
export const MAX_TEXT = 4096;

function toBase64Url(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64Url(s) {
  // atob alone would also take the standard alphabet, padding and spaces.
  if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new Error('not base64url');
  const padded = s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (s.length % 4)) % 4);
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}

/** Bigints cannot be JSON-encoded, so they travel as decimal strings. */
function jsonSafe(value) {
  return JSON.parse(JSON.stringify(value, (_, v) => (typeof v === 'bigint' ? v.toString() : v)));
}

export function encodeRequest({ request, expectedDevice }) {
  return REQUEST_PREFIX + toBase64Url(JSON.stringify(jsonSafe({ request, expectedDevice })));
}

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

/** The JSON object after the prefix. Anything else throws `new Error(malformed)`. */
function readPayload(text, prefix, malformed) {
  if (text.length > MAX_TEXT) throw new Error(`${malformed}: longer than ${MAX_TEXT} characters`);
  let payload;
  try {
    payload = JSON.parse(fromBase64Url(text.slice(prefix.length)));
  } catch {
    throw new Error(`${malformed}: not base64url UTF-8 JSON`);
  }
  if (!isObject(payload)) throw new Error(malformed);
  return payload;
}

export function decodeRequest(text) {
  if (typeof text !== 'string' || !text.startsWith(REQUEST_PREFIX)) throw new Error('not a 2FA request');
  const obj = readPayload(text, REQUEST_PREFIX, 'malformed 2FA request');
  if (typeof obj.expectedDevice !== 'string' || !isObject(obj.request)) throw new Error('malformed 2FA request');
  return obj;
}

export function encodeResponse({ digest, signature }) {
  return RESPONSE_PREFIX + toBase64Url(JSON.stringify({ digest, signature }));
}

export function decodeResponse(text) {
  if (typeof text !== 'string' || !text.startsWith(RESPONSE_PREFIX)) throw new Error('not a 2FA signature response');
  const obj = readPayload(text, RESPONSE_PREFIX, 'malformed signature response');
  if (typeof obj.digest !== 'string' || typeof obj.signature !== 'string') throw new Error('malformed signature response');
  return obj;
}
