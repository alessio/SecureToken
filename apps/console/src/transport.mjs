// QR transport between the console and the phone app. Plain text, so any QR scanner can carry it.
// Request:  "twofa:req:1:" + base64url(JSON { request, expectedDevice })
// Response: "twofa:sig:1:" + base64url(JSON { digest, signature })
// The phone app recomputes everything from the request it receives. The console checks the response
// against its own digest and the expected device address before sending anything on chain.

export const REQUEST_PREFIX = 'twofa:req:1:';
export const RESPONSE_PREFIX = 'twofa:sig:1:';

function toBase64Url(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64Url(s) {
  const padded = s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (s.length % 4)) % 4);
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

/** Bigints cannot be JSON-encoded, so they travel as decimal strings. */
function jsonSafe(value) {
  return JSON.parse(JSON.stringify(value, (_, v) => (typeof v === 'bigint' ? v.toString() : v)));
}

export function encodeRequest({ request, expectedDevice }) {
  return REQUEST_PREFIX + toBase64Url(JSON.stringify(jsonSafe({ request, expectedDevice })));
}

export function decodeRequest(text) {
  if (typeof text !== 'string' || !text.startsWith(REQUEST_PREFIX)) throw new Error('not a 2FA request');
  const obj = JSON.parse(fromBase64Url(text.slice(REQUEST_PREFIX.length)));
  if (!obj || typeof obj.expectedDevice !== 'string' || typeof obj.request !== 'object') {
    throw new Error('malformed 2FA request');
  }
  return obj;
}

export function encodeResponse({ digest, signature }) {
  return RESPONSE_PREFIX + toBase64Url(JSON.stringify({ digest, signature }));
}

export function decodeResponse(text) {
  if (typeof text !== 'string' || !text.startsWith(RESPONSE_PREFIX)) throw new Error('not a 2FA signature response');
  const obj = JSON.parse(fromBase64Url(text.slice(RESPONSE_PREFIX.length)));
  if (typeof obj.digest !== 'string' || typeof obj.signature !== 'string') throw new Error('malformed signature response');
  return obj;
}
