'use strict';
// Starts a local anvil chain and returns an EIP-1193-style provider (S1.5a, #48).
// Node built-ins only. See README.md.
const { spawn } = require('node:child_process');
const { validateOptions, buildArgs } = require('./options.cjs');
const { rpcRequest } = require('./rpc.cjs');
const { createTail } = require('./tail.cjs');

const LISTENING = /Listening on 127\.0\.0\.1:(\d+)/;
const KILL_AFTER_MS = 5000;

// Every anvil still running when this process exits is killed.
const live = new Set();
let exitHookInstalled = false;
function trackForExit(child) {
  if (!exitHookInstalled) {
    exitHookInstalled = true;
    process.on('exit', () => { for (const c of live) { try { c.kill('SIGKILL'); } catch { /* gone */ } } });
  }
  live.add(child);
}

function launch(o) {
  const child = spawn(o.bin, buildArgs(o), { stdio: ['ignore', 'pipe', 'pipe'] });
  const exited = new Promise((resolve) => {
    child.once('exit', (code, signal) => { live.delete(child); resolve({ code, signal }); });
    child.once('error', (error) => { live.delete(child); resolve({ error }); });
  });
  trackForExit(child);
  return { child, exited };
}

// Resolves with the port once anvil prints its Listening line, or rejects if anvil exits first.
function waitForPort(o, { exited }, tail, listening) {
  return new Promise((resolve, reject) => {
    listening.then(resolve);
    exited.then((r) => {
      if (r.error) {
        reject(new Error(`cannot start "${o.bin}": ${r.error.message}. Install Foundry (see tools/test-chain/README.md).`));
      } else {
        reject(new Error(`anvil exited before it was ready (${r.signal ? `signal ${r.signal}` : `exit code ${r.code}`})\n${tail.text()}`));
      }
    });
  });
}

// The Listening line, then eth_chainId: both must happen before the deadline.
async function becomeReady(o, proc, tail, listening) {
  const port = await waitForPort(o, proc, tail, listening);
  const chain = makeChain(proc.child, proc.exited, port);
  const id = await chain.request({ method: 'eth_chainId' });
  if (BigInt(id) !== BigInt(o.chainId)) {
    throw new Error(`anvil reports chain id ${BigInt(id)}, expected ${o.chainId}\n${tail.text()}`);
  }
  return chain;
}

function makeChain(child, exited, port) {
  const rpcUrl = `http://127.0.0.1:${port}`;
  let stopped = null;
  const stop = () => {
    if (stopped) return stopped;
    stopped = (async () => {
      if (child.exitCode === null && child.signalCode === null) {
        // Ref the child again so Node waits for its exit even though start unref'd it.
        child.ref();
        child.kill('SIGTERM');
        const timer = setTimeout(() => child.kill('SIGKILL'), KILL_AFTER_MS);
        await exited;
        clearTimeout(timer);
      }
    })();
    return stopped;
  };
  return {
    rpcUrl,
    port,
    async request(req) {
      if (stopped) throw new Error('the chain is stopped');
      if (req.method !== 'eth_sendTransaction') return rpcRequest(rpcUrl, req);
      // anvil answers eth_sendTransaction before the block is mined. ethers' wait() can then miss the
      // block and wait for ever (#167), so ask for the receipt and answer with its hash, as ganache did.
      const receipt = await rpcRequest(rpcUrl, { ...req, method: 'eth_sendTransactionSync' });
      return receipt.transactionHash;
    },
    stop,
    disconnect: stop,
  };
}

async function startAnvil(options) {
  const o = validateOptions(options);
  const proc = launch(o);
  const { child, exited } = proc;
  let onListening;
  const listening = new Promise((r) => { onListening = r; });
  const tail = createTail(20, (line) => {
    const m = LISTENING.exec(line);
    if (m) onListening(Number(m[1]));
  });
  child.stdout.setEncoding('utf8').on('data', (c) => tail.feed('stdout', c));
  child.stderr.setEncoding('utf8').on('data', (c) => tail.feed('stderr', c));
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(
      `anvil was not ready within ${o.readyTimeoutMs} ms\n${tail.text()}`)), o.readyTimeoutMs);
  });
  try {
    const chain = await Promise.race([becomeReady(o, proc, tail, listening), deadline]);
    clearTimeout(timer);
    // Ready: from here on the process must not keep the caller's Node alive.
    child.unref();
    child.stdout.unref();
    child.stderr.unref();
    return chain;
  } catch (err) {
    clearTimeout(timer);
    child.kill('SIGKILL');
    await exited;
    throw err;
  }
}

module.exports = { startAnvil };
