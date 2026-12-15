'use strict';
// One JSON-RPC 2.0 POST (S1.5a, #48). Errors carry code, message and data (EIP-1193 shape).

// One request per POST, so a constant id is enough.
const ID = 1;

async function rpcRequest(url, { method, params = [] }) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: ID, method, params }),
  });
  if (!res.ok) throw new Error(`${method}: HTTP ${res.status}`);
  let body;
  try { body = await res.json(); } catch { throw new Error(`${method}: response is not JSON`); }
  if (body === null || typeof body !== 'object' || body.jsonrpc !== '2.0') {
    throw new Error(`${method}: response is not a JSON-RPC response`);
  }
  if (body.error) {
    const err = new Error(String(body.error.message));
    err.code = body.error.code;
    if ('data' in body.error) err.data = body.error.data;
    throw err;
  }
  if (!('result' in body)) throw new Error(`${method}: response has no result`);
  return body.result;
}

module.exports = { rpcRequest };
