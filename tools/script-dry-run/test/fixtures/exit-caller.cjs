'use strict';
// Starts runForgeScript with a fake forge, waits until the fake has written its pid, then exits
// without waiting for it: the helper must kill forge on the way out (test 24).
const fs = require('node:fs');
const { runForgeScript } = require('../../index.cjs');

const [bin, pidFile] = process.argv.slice(2);
runForgeScript({ target: 'script/Deploy.s.sol:Deploy', rpcUrl: 'http://127.0.0.1:8545', bin, timeoutMs: 60000 }).catch(() => {});
const poll = setInterval(() => {
  if (fs.existsSync(pidFile) && fs.readFileSync(pidFile, 'utf8').trim() !== '') process.exit(0);
}, 25);
setTimeout(() => { clearInterval(poll); process.exit(2); }, 20000);
