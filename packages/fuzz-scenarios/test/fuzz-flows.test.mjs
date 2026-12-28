// node --test test/fuzz-flows.test.mjs # 6 tests
// The console-flow fuzzer: it is deterministic, covers every flow and fault, passes on the real flows,
// and catches planted bugs. Each check of the fuzzer has at least one planted bug that only it can catch.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { Signature, getAddress, id, recoverAddress, toBeHex } from 'ethers';
import * as realFlows from 'two-factor-token-console/src/flows.mjs';
import { decodeResponse, encodeResponse } from 'two-factor-authenticator-core/transport.mjs';
import { run } from '../src/fuzz-flows.mjs';

const SCRIPT = fileURLToPath(new URL('../src/fuzz-flows.mjs', import.meta.url));
const PHONE_FLOWS = ['enroll', 'secureTransfer', 'rotate', 'disable'];
const FLOWS = [...PHONE_FLOWS, 'cancelRecovery', 'executeRecovery'];
const ANY_FLOW_FAULTS = ['block-fails', 'block-times-out', 'block-undecodable', 'call-fails', 'call-times-out', 'call-undecodable',
  'send-rejected', 'receipt-unreadable'];
const PHONE_FAULTS = ['phone-rejects', 'malformed-response', 'other-request', 'forged-digest', 'other-key', 'high-s',
  'chain-changes', 'account-changes', 'nonce-used'];
const PAIRS = FLOWS.length * ANY_FLOW_FAULTS.length + PHONE_FLOWS.length * PHONE_FAULTS.length;
const OPENING = FLOWS.length + PAIRS;      // every flow, then every valid flow and fault pair
const SHORT = OPENING + 30;
const LONG = 600;                          // enough for every variant of every fault, too
const SEEDS = [1, 2];

const longRuns = new Map();
/** The long run of a seed, done once and shared by the tests that read it. */
function longRun(seed) {
  if (!longRuns.has(seed)) longRuns.set(seed, run(seed, LONG));
  return longRuns.get(seed);
}

// ---------------------------------------------------------------- planted bugs

const mapFlows = (names, wrap) => ({ ...realFlows, ...Object.fromEntries(names.map((name) => [name, wrap(realFlows[name], name)])) });
/** The real flows, with the wallet they talk to replaced by `wrap(wallet)`. */
const throughWallet = (wrap, names = FLOWS) => mapFlows(names, (flow) => (args) => flow({ ...args, eip1193: wrap(args.eip1193) }));
/** The real flows, with the phone they talk to replaced by `wrap(phone, args)`. */
const throughPhone = (wrap, names = PHONE_FLOWS) => mapFlows(names, (flow) => (args) => flow({ ...args, device: wrap(args.device, args) }));
/** The real flows, with every transaction changed. */
const sending = (change) => throughWallet((wallet) => ({
  request: ({ method, params }) => wallet.request({ method, params: method === 'eth_sendTransaction' ? [change(params[0])] : params }),
}));
/** A wallet that gives its first answer to `method` for ever, so that no later change is seen. */
const pinned = (method) => (wallet) => {
  const first = wallet.request({ method });
  return { request: (call) => (call.method === method ? first : wallet.request(call)) };
};
/** A wallet whose failed `method` calls are answered with `value(wallet)`. */
const papering = (method, value) => (wallet) => ({
  request: (call) => (call.method === method ? wallet.request(call).catch(() => value(wallet)) : wallet.request(call)),
});
/** A phone whose answers are changed before the flow's own checks see them. */
const answering = (change) => (phone) => ({
  address: phone.address,
  requestSignature: async (...args) => encodeResponse(change(decodeResponse(await phone.requestSignature(...args)))),
});
const lowS = ({ digest, signature }) => {
  const [r, s, v] = [signature.slice(0, 66), BigInt(`0x${signature.slice(66, 130)}`), parseInt(signature.slice(130), 16)];
  const order = 0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141n;
  if (s <= order / 2n) return { digest, signature };
  return { digest, signature: Signature.from({ r, s: `0x${(order - s).toString(16).padStart(64, '0')}`, v: 55 - v }).serialized };
};

/** `rotate`, but it sends once more `delay` ms after it has finished. */
const sendingLate = (delay) => mapFlows(['rotate'], (flow) => async (args) => {
  const result = await flow(args);
  setTimeout(() => args.eip1193.request({ method: 'eth_sendTransaction', params: [{ from: args.account, to: args.token, data: '0x' }] }), delay);
  return result;
});

const never = new Promise(() => {});
const OTHER = getAddress(`0x${'77'.repeat(20)}`);
const everyFlow = /^(enroll|secureTransfer|rotate|disable|cancelRecovery|executeRecovery)$/;

/** Each planted bug: the broken flows, the flow and fault that must catch it, and what must be reported. */
const PLANTED = {
  // The five in the spec.
  'a flow that sends before the phone answers': {
    flows: throughPhone((phone, { eip1193, account, token }) => ({
      address: phone.address,
      async requestSignature(...args) {
        await eip1193.request({ method: 'eth_sendTransaction', params: [{ from: account, to: token, data: '0x', gas: '0xdbba0' }] });
        return phone.requestSignature(...args);
      },
    })),
    flow: /^enroll$/, fault: /^none$/, problem: /2 transactions were sent, not 1/,
  },
  'a flow that skips the signer check': {
    flows: throughPhone((phone) => {
      const lenient = { address: phone.address };
      lenient.requestSignature = async (...args) => {
        const text = await phone.requestSignature(...args);
        const { digest, signature } = decodeResponse(text);
        lenient.address = recoverAddress(digest, signature);
        return text;
      };
      return lenient;
    }, ['secureTransfer', 'rotate', 'disable']),
    flow: /^secureTransfer$/, fault: /^other-key$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that sends twice': {
    flows: throughWallet((wallet) => ({ async request(call) {
      if (call.method === 'eth_sendTransaction') await wallet.request(call);
      return wallet.request(call);
    } })),
    flow: /^enroll$/, fault: /^none$/, problem: /2 transactions were sent, not 1/,
  },
  'a flow that changes the amount': {
    flows: mapFlows(['secureTransfer'], (flow) => (args) => flow({ ...args, amount: args.amount === 0n ? 1n : args.amount - 1n })),
    flow: /^secureTransfer$/, fault: /^none$/, problem: /amount is not what the user asked for/,
  },
  'a flow that always refuses': {
    flows: mapFlows(['disable'], () => async () => { throw new Error('no'); }),
    flow: /^disable$/, fault: /^none$/, problem: /0 transactions were sent, not 1/,
  },
  // The transaction itself.
  'a flow that vetoes instead of executing': {
    flows: mapFlows(['executeRecovery'], () => realFlows.cancelRecovery),
    flow: /^executeRecovery$/, fault: /^none$/, problem: /calls cancelRecovery, not executeRecovery/,
  },
  'a flow that drops the guardian': {
    flows: mapFlows(['enroll'], (flow) => (args) => flow({ ...args, guardian: null })),
    flow: /^enroll$/, fault: /.*/, problem: /guardian is not what the user asked for/,
  },
  'a flow that sends from another account': {
    flows: sending((tx) => ({ ...tx, from: OTHER })), flow: /^enroll$/, fault: /^none$/, problem: /is not from the account/,
  },
  'a flow that sends to another contract': {
    flows: sending((tx) => ({ ...tx, to: OTHER })), flow: /^enroll$/, fault: /^none$/, problem: /is not to the token/,
  },
  'a flow that sends ether': {
    flows: sending((tx) => ({ ...tx, value: '0x1' })), flow: /^enroll$/, fault: /^none$/, problem: /carries a value/,
  },
  'a flow that adds a field to the transaction': {
    flows: sending((tx) => ({ ...tx, input: tx.data })), flow: /^enroll$/, fault: /^none$/, problem: /unexpected field input/,
  },
  'a flow that does not name the chain': {
    flows: sending(({ chainId, ...tx }) => tx), flow: /^enroll$/, fault: /^none$/, problem: /does not name the chain/,
  },
  'a flow that appends to the call data': {
    flows: sending((tx) => ({ ...tx, data: `${tx.data}00` })), flow: /^enroll$/, fault: /^none$/, problem: /is not a plain call/,
  },
  'a flow that spoils the signature': {
    flows: sending((tx) => ({ ...tx, data: tx.data.replace(/(1b|1c)(?=0{62}$)/, (v) => (v === '1b' ? '1c' : '1b')) })),
    flow: /^enroll$/, fault: /^none$/, problem: /is not signed by the device/,
  },
  'a flow that uses another nonce': {
    flows: throughWallet((wallet) => ({ async request(call) {
      const result = await wallet.request(call);
      const nonces = call.method === 'eth_call' && call.params[0].data.startsWith(id('nonces(address)').slice(0, 10));
      return nonces ? toBeHex(BigInt(result) + 1n, 32) : result;
    } }), ['secureTransfer']),
    flow: /^secureTransfer$/, fault: /^none$/, problem: /has the wrong nonce/,
  },
  'a flow that sends another deadline': {
    flows: sending(({ data, ...tx }) => ({ ...tx, data: data.slice(0, 10 + 64 * 4) + 'f'.repeat(64) + data.slice(10 + 64 * 5) })),
    flow: /^enroll$/, fault: /^none$/, problem: /deadline outside its window/,
  },
  'a flow that asks the wallet to sign': {
    flows: mapFlows(['rotate'], (flow) => async (args) => {
      await args.eip1193.request({ method: 'eth_signTypedData_v4', params: [args.account, '{}'] }).catch(() => {});
      return flow(args);
    }),
    flow: /^rotate$/, fault: /^none$/, problem: /asked the wallet for eth_signTypedData_v4/,
  },
  // What the flow reports.
  'a flow that hides its failure': {
    flows: mapFlows(FLOWS, (flow) => (args) => flow(args).catch(() => ({ receipt: { status: 1 }, lines: [] }))),
    flow: /^enroll$/, fault: /^block-fails$/, problem: /reported success/,
  },
  'a flow that reports a failure after it worked': {
    flows: mapFlows(['cancelRecovery'], (flow) => async (args) => { await flow(args); throw new Error('no'); }),
    flow: /^cancelRecovery$/, fault: /^none$/, problem: /reported a failure/,
  },
  'a flow that says it sent what was never mined': {
    flows: mapFlows(['disable'], () => (args) => sending((tx) => ({ ...tx, gas: '0x1' })).disable(args)
      .catch(() => ({ receipt: { status: 1 }, lines: [] }))),
    flow: /^disable$/, fault: /^none$/, problem: /0 transactions were mined, not 1/,
  },
  'a flow that works only once': {
    flows: mapFlows(['rotate'], (flow) => { let used = false; return async (args) => {
      if (used) throw new Error('no');
      used = true;
      return flow(args);
    }; }),
    flow: /^rotate$/, fault: /^block-fails$/, problem: /never reached the fault/,
  },
  'a flow that returns no receipt': {
    flows: mapFlows(['executeRecovery'], (flow) => async (args) => { await flow(args); return {}; }),
    flow: /^executeRecovery$/, fault: /^none$/, problem: /gave no receipt/,
  },
  'a flow that never finishes': {
    flows: mapFlows(['executeRecovery'], (flow) => (args) => flow(args).catch(() => never)),
    flow: /^executeRecovery$/, fault: /^block-fails$/, problem: /never finished/,
  },
  'a flow that takes a reverted transaction for a success': {
    flows: throughWallet((wallet) => ({ async request(call) {
      const { method, params } = call;
      if (method === 'eth_sendTransaction') return wallet.request({ method, params: [{ ...params[0], gas: '0x7530' }] });
      const result = await wallet.request(call);
      return method === 'eth_getTransactionReceipt' && result ? { ...result, status: '0x1' } : result;
    } }), ['cancelRecovery']),
    flow: /^cancelRecovery$/, fault: /^none$/, problem: /state is not what the rules say: (vetoCount|pending)/,
  },
  'a flow that shows other lines than the phone': {
    flows: mapFlows(['secureTransfer'], (flow) => async (args) => ({ ...await flow(args), lines: ['Send 1 T2F'] })),
    flow: /^secureTransfer$/, fault: /^none$/, problem: /lines differ from the phone's/,
  },
  'a flow that asks the phone twice': {
    flows: throughPhone((phone) => ({
      address: phone.address,
      requestSignature: async (...args) => { await phone.requestSignature(...args); return phone.requestSignature(...args); },
    })),
    flow: /^enroll$/, fault: /^none$/, problem: /asked the phone 2 times, not 1/,
  },
  // A missing check, one for each fault that would show it.
  'a flow that takes a failed block read for time 0': {
    flows: throughWallet(papering('eth_getBlockByNumber', async (wallet) => ({ number: await wallet.request({ method: 'eth_blockNumber' }), timestamp: '0x0' })), ['cancelRecovery']),
    flow: /^cancelRecovery$/, fault: /^block-fails$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that takes a failed contract read for 0': {
    flows: throughWallet(papering('eth_call', () => `0x${'0'.repeat(64)}`), ['enroll']),
    flow: /^enroll$/, fault: /^call-fails$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that skips the digest check': {
    flows: throughPhone((phone, args) => {
      let expected;
      return { address: phone.address, async requestSignature(text, lines) {
        const { request } = JSON.parse(Buffer.from(text.split(':')[3], 'base64url').toString());
        expected ??= (await import('two-factor-authenticator-core/core.mjs')).digest(request);
        return answering(({ signature }) => ({ digest: expected, signature }))(phone, args).requestSignature(text, lines);
      } };
    }),
    flow: everyFlow, fault: /^forged-digest$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that repairs a high-s signature': {
    flows: throughPhone(answering(lowS)), flow: /^enroll$/, fault: /^high-s$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that does not see the chain change': {
    flows: throughWallet(pinned('eth_chainId')), flow: /^enroll$/, fault: /^chain-changes$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that does not see the account change': {
    flows: throughWallet(pinned('eth_accounts')), flow: /^enroll$/, fault: /^account-changes$/, problem: /1 transactions were sent, not 0/,
  },
  'a flow that sends again when the wallet rejects': {
    flows: throughWallet((wallet) => ({
      request: (call) => (call.method === 'eth_sendTransaction' ? wallet.request(call).catch(() => wallet.request(call)) : wallet.request(call)),
    })),
    flow: /^enroll$/, fault: /^send-rejected$/, problem: /2 transactions were sent, not 1/,
  },
  'a flow that sends again when it cannot read the receipt': {
    flows: mapFlows(['cancelRecovery'], (flow) => async ({ eip1193, ...args }) => {
      let sent;
      const watching = { async request(call) {
        if (call.method === 'eth_sendTransaction') sent = call;
        if (call.method !== 'eth_getTransactionReceipt') return eip1193.request(call);
        return eip1193.request(call).catch(async (error) => { await eip1193.request(sent); throw error; });
      } };
      return flow({ ...args, eip1193: watching });
    }),
    flow: /^cancelRecovery$/, fault: /^receipt-unreadable$/, problem: /[2-9] transactions were sent, not 1/,
  },
  'a transfer that takes a failed nonce read for 0': {
    flows: throughWallet((wallet) => ({ request: (call) => {
      const nonces = call.method === 'eth_call' && call.params[0].data.startsWith(id('nonces(address)').slice(0, 10));
      return nonces ? wallet.request(call).catch(() => toBeHex(0, 32)) : wallet.request(call);
    } }), ['secureTransfer']),
    flow: /^secureTransfer$/, fault: /^call-(fails|times-out)$/, problem: /1 transactions were sent, not 0/,
  },
  // After the flow has finished.
  'a flow that sends again as soon as it has finished': {
    flows: sendingLate(0), flow: /^rotate$/, fault: /^none$/, problem: /after it had finished/,
  },
  'a flow that sends again a little later': {
    flows: sendingLate(100), flow: /^rotate$/, fault: /^none$/, problem: /after it had finished/,
  },
  'a flow that sends late, before another one fails': {
    flows: { ...sendingLate(100), disable: async () => { throw new Error('no'); } },
    flow: /^rotate$/, fault: /^none$/, problem: /after it had finished/,
  },
  'a flow that returns the receipt of another transaction': {
    flows: mapFlows(['cancelRecovery'], (flow) => async (args) => {
      const { receipt } = await flow(args);
      return { receipt: { ...receipt, hash: id('other') } };
    }),
    flow: /^cancelRecovery$/, fault: /^none$/, problem: /gave no receipt/,
  },
};

const firstFailures = new Map();
/** The first failure of a planted bug, found once and shared by the tests that read it. */
function plantedRun(name) {
  if (!firstFailures.has(name)) firstFailures.set(name, run(5, SHORT, { flows: PLANTED[name].flows }));
  return firstFailures.get(name);
}

// ---------------------------------------------------------------- the tests

/** A run's result, and what each flow was asked to do. */
async function recorded(seed, iters) {
  const asked = [];
  const flows = mapFlows(FLOWS, (flow, name) => (args) => {
    const { eip1193, device, ...user } = args;
    asked.push(JSON.stringify([name, device?.address, user], (_, v) => (typeof v === 'bigint' ? String(v) : v)));
    return flow(args);
  });
  return { result: await run(seed, iters, { flows }), asked };
}

test('the same seed gives the same sequence and result, and another seed differs', async () => {
  const iters = FLOWS.length + 20;
  const [a, b, c] = [await recorded(7, iters), await recorded(7, iters), await recorded(8, iters)];
  assert.deepEqual(a, b);
  assert.equal(a.result.ok, true, JSON.stringify(a.result.failure));
  assert.equal(a.asked.length, iters);
  assert.notDeepEqual(a.asked, c.asked);
});

test('seeds 1 and 2 are ok, over every flow and fault pair and hundreds of random cases more', async () => {
  const results = await Promise.all(SEEDS.map(longRun));   // at once, because each waits a lot
  for (const [i, seed] of SEEDS.entries()) {
    const result = results[i];
    assert.equal(result.failure, null, JSON.stringify(result.failure));
    assert.equal(result.ok, true);
    assert.equal(result.seed, seed);
    assert.equal(result.iters, LONG);
    assert.deepEqual(Object.keys(result).sort(), ['failure', 'faults', 'iters', 'ok', 'seed', 'succeeded']);
  }
});

test('in each of those runs every flow succeeded and every fault was used', async () => {
  const sum = (counts) => Object.values(counts).reduce((a, b) => a + b, 0);
  for (const seed of SEEDS) {
    const { succeeded, faults } = await longRun(seed);
    assert.deepEqual(Object.keys(succeeded).sort(), [...FLOWS].sort());
    assert.ok(Object.values(succeeded).every((n) => n > 0), JSON.stringify(succeeded));
    assert.deepEqual(Object.keys(faults).sort(), [...ANY_FLOW_FAULTS, ...PHONE_FAULTS].sort());
    for (const fault of ANY_FLOW_FAULTS) assert.ok(faults[fault] >= FLOWS.length, `${fault}: ${faults[fault]}`);
    for (const fault of PHONE_FAULTS) assert.ok(faults[fault] >= PHONE_FLOWS.length, `${fault}: ${faults[fault]}`);
    assert.equal(sum(succeeded) + sum(faults), LONG);
    assert.ok(sum(succeeded) >= FLOWS.length + (LONG - OPENING) / 5, `${sum(succeeded)} cases without a fault`);
  }
});

const HANDLER = new URL('../../../apps/console/src/device-app.mjs', import.meta.url).href;
/**
 * The first failure when the phone asks its user with `approve`, given as source text. The phone is not one
 * of the flows that `run` takes, so a child process replaces the console's device-app.mjs.
 */
function brokenPhone(approve) {
  const phone = `import { handleRequest as real } from ${JSON.stringify(HANDLER)};
    export const handleRequest = (text, app) => real(text, { ...app, approve: ${approve} });`;
  const script = `import { registerHooks } from 'node:module';
    registerHooks({ resolve(specifier, context, next) {
      const found = next(specifier, context);
      if (found.url !== ${JSON.stringify(HANDLER)} || context.parentURL.startsWith('data:')) return found;
      return { url: ${JSON.stringify(`data:text/javascript,${encodeURIComponent(phone)}`)}, shortCircuit: true };
    } });
    const { main } = await import(${JSON.stringify(new URL('../src/fuzz-flows.mjs', import.meta.url).href)});
    process.exitCode = await main(['run', '5', '7']);`;
  const { stdout, stderr } = spawnSync(process.execPath, ['--input-type=module', '-e', script],
    { encoding: 'utf8', timeout: 120000, cwd: path.dirname(SCRIPT) });
  assert.notEqual(stdout, '', stderr);
  return JSON.parse(stdout).failure;
}

test('the fuzzer catches planted bugs, and reports the seed and the iteration', async () => {
  for (const [name, { flow, fault, problem }] of Object.entries(PLANTED)) {
    const { ok, seed, failure } = await plantedRun(name);
    assert.equal(ok, false, name);
    assert.equal(seed, 5, name);
    assert.deepEqual(Object.keys(failure).sort(), ['fault', 'flow', 'iter', 'problem'], name);
    assert.ok(Number.isInteger(failure.iter) && failure.iter >= 0 && failure.iter < SHORT, name);
    assert.match(failure.flow, everyFlow, name);
    const got = `${name}: ${JSON.stringify(failure)}`;
    assert.match(failure.problem, problem, got);
    assert.match(failure.flow, flow, got);
    assert.match(failure.fault, fault, got);
  }

  // The same for the phone. The first line shows that replacing it breaks nothing by itself.
  assert.equal(brokenPhone('app.approve'), null);
  assert.match(brokenPhone("(lines) => app.approve(lines.map((line) => line.replace(/^Send .*/, 'Send 1 T2F')))").problem, /did not show "Send/);
  assert.match(brokenPhone('() => true').problem, /asked the user 0 times/);
});

test('a replay with the reported seed gives the same failure', async () => {
  // The spec's five, and two that are noticed only after the case has ended.
  const names = [...Object.keys(PLANTED).slice(0, 5), 'a flow that sends again a little later', 'a flow that sends late, before another one fails'];
  for (const name of names) {
    const { seed, failure } = await plantedRun(name);
    const { flows } = PLANTED[name];
    const replay = await run(seed, failure.iter + 1, { flows });
    assert.deepEqual(replay, { ...await plantedRun(name), iters: failure.iter + 1 }, name);   // the counts too
    if (failure.iter > 0) assert.equal((await run(seed, failure.iter, { flows })).ok, true, `${name}: no earlier failure`);
  }
});

test('the command line prints one JSON object, exits 0, 1 or 2, and leaves no anvil running', async () => {
  // A stand-in on PATH notes the process id of every anvil started, then becomes the real anvil.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'fuzz-flows-'));
  const pids = path.join(dir, 'pids');
  const real = process.env.PATH.split(path.delimiter).map((p) => path.join(p, 'anvil')).find((p) => fs.existsSync(p));
  assert.ok(real, 'anvil is on PATH');
  fs.writeFileSync(path.join(dir, 'anvil'), `#!/bin/sh\necho $$ >> '${pids}'\nexec '${real}' "$@"\n`, { mode: 0o755 });
  const node = (...args) => spawnSync(process.execPath, args,
    { encoding: 'utf8', timeout: 120000, cwd: path.dirname(SCRIPT), env: { ...process.env, PATH: `${dir}${path.delimiter}${process.env.PATH}` } });
  const started = () => (fs.existsSync(pids) ? fs.readFileSync(pids, 'utf8').trim().split('\n').map(Number) : []);
  const alive = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
  const wrapper = (flow) => `
    import * as real from 'two-factor-token-console/src/flows.mjs';
    import { main } from ${JSON.stringify(new URL('../src/fuzz-flows.mjs', import.meta.url).href)};
    process.exitCode = await main(['run', '4', '7'], { flows: { ...real, ${flow} } });`;
  try {
    const good = node(SCRIPT, 'run', '4', '8');
    assert.equal(good.status, 0, good.stderr);
    assert.deepEqual(JSON.parse(good.stdout), await run(4, 8));
    assert.equal(started().length, 1);

    const bad = node('--input-type=module', '-e', wrapper('disable: async () => { console.log("noise"); throw new Error("no"); }'));
    assert.equal(bad.status, 1, bad.stderr);
    const { ok, seed, failure } = JSON.parse(bad.stdout);
    assert.deepEqual({ ok, seed, flow: failure.flow, fault: failure.fault }, { ok: false, seed: 4, flow: 'disable', fault: 'none' });
    assert.equal(started().length, 2);

    const usage = [[], ['run'], ['run', '1'], ['walk', '1', '10'], ['run', 'x', '10'], ['run', '1', '0'], ['run', '1', '-5'],
      ['run', '1.5', '10'], ['run', '1', '1e3'], ['run', '4294967296', '10'], ['run', '1', '10', 'extra']];
    for (const args of usage) {
      const out = node(SCRIPT, ...args);
      assert.equal(out.status, 2, args.join(' '));
      assert.equal(out.stdout, '', args.join(' '));
      assert.match(out.stderr, /usage/i, args.join(' '));
    }
    assert.equal(started().length, 2, 'a usage error starts no anvil');
    assert.deepEqual(started().filter(alive), []);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
