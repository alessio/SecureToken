#!/usr/bin/env node
'use strict';
// A fake anvil for the launcher's unit tests (S1.5a, #48). It is not a test file.
// FAKE_MODE: exit1 (exit at once), noline (never print the Listening line),
//            ignoreterm (ignore SIGTERM), nochainid (print the line, never answer),
//            manylines (print 30 numbered lines, then exit 1). FAKE_CHAIN_ID: the id eth_chainId reports.
// FAKE_PIDFILE: a file that receives this process's PID.
const http = require('node:http');
const fs = require('node:fs');

const argv = process.argv.slice(2);
const mode = process.env.FAKE_MODE || '';
const flag = (name) => {
  const i = argv.indexOf(name);
  return i === -1 ? undefined : argv[i + 1];
};

if (process.env.FAKE_PIDFILE) fs.writeFileSync(process.env.FAKE_PIDFILE, String(process.pid));
process.stdout.write('Fake Anvil banner\nPrivate Key: 0x' + 'ab'.repeat(32) + '\n');
if (mode === 'exit1') {
  process.stderr.write('fake anvil failing on purpose\n');
  process.exit(1);
}
if (mode === 'manylines') {
  for (let i = 1; i <= 30; i++) process.stdout.write('line-' + i + '\n');
  process.exit(1);
}
if (mode === 'ignoreterm') process.on('SIGTERM', () => {});

const chainId = process.env.FAKE_CHAIN_ID ? Number(process.env.FAKE_CHAIN_ID) : Number(flag('--chain-id'));
const server = http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => { body += c; });
  req.on('end', () => {
    const msg = JSON.parse(body);
    if (mode === 'nochainid') return;
    const reply = (obj) => {
      res.setHeader('content-type', 'application/json');
      res.end(JSON.stringify({ jsonrpc: '2.0', id: msg.id, ...obj }));
    };
    if (msg.method === 'eth_chainId') return reply({ result: '0x' + chainId.toString(16) });
    if (msg.method === 'fake_argv') return reply({ result: argv });
    if (msg.method === 'fake_params') return reply({ result: msg.params });
    if (msg.method === 'fake_revert') {
      return reply({ error: { code: 3, message: 'execution reverted', data: '0x08c379a0' + '00'.repeat(4) } });
    }
    if (msg.method === 'fake_http500') { res.statusCode = 500; return res.end('boom'); }
    if (msg.method === 'fake_notrpc') { res.setHeader('content-type', 'application/json'); return res.end('{"hello":1}'); }
    if (msg.method === 'fake_garbage') return res.end('not json');
    return reply({ error: { code: -32601, message: 'Method not found' } });
  });
});
server.listen(Number(flag('--port')), flag('--host'), () => {
  if (mode !== 'noline') process.stdout.write('Listening on 127.0.0.1:' + server.address().port + '\n');
});
