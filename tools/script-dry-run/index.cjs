'use strict';
// Runs a Foundry script against a local chain, with a clean environment, and returns the parsed
// broadcast file (D1.1, #65). Node built-ins only. See README.md.
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const CONTRACTS_DIR = path.join(__dirname, '..', '..', 'contracts');
const OPTIONS = ['target', 'rpcUrl', 'sender', 'broadcast', 'env', 'extraArgs', 'timeoutMs', 'bin', 'projectDir'];
// Allowlists (D1.3a, #67). Forge keeps adding flags and config variables that carry a key, redirect
// the RPC or leak a trace (1.9.0 added the --session-* family; FOUNDRY_ETH_RPC_URL overrode
// --rpc-url, review round 2 on #73), and a denylist is stale the day after it is written. So an
// extraArgs flag or an env name is refused unless it is listed here. --json and --format-json (the
// trace holds the mnemonic and the derived private keys), --decode-internal (internal-function
// arguments, keys included), --debug, --dump, --broadcast, every signer flag, --rpc-url and every
// FOUNDRY_*/DAPP_* name are simply not listed. A later spec that needs another flag or variable adds
// it here, with its test, in the same PR. --sig is not listed: raw calldata can call a public function
// of the script that takes the mnemonic (Walkthrough.advance), and the trace would print it.
// flag -> does it take a value (`--flag=value` or `--flag value`)? Long flags only, plus -j.
const ALLOWED_FLAGS = new Map([
  ['--gas-price', true], ['--priority-gas-price', true], ['--gas-limit', true],
  ['--gas-estimate-multiplier', true], ['--timeout', true], ['--threads', true], ['-j', true], ['--legacy', false],
]);
// -v to -vvvvv: forge's verbosity. At -vvvv the trace shows keys as <pk> (checked by D1.3a's test 18).
const VERBOSITY = /^-v{1,5}$/;
// The script variables of Deploy (D1.1), Walkthrough (D1.3a) and Checks (D1.3b, which adds HOLDER_ADDRESS); the
// helper sets FOUNDRY_BROADCAST itself.
const ALLOWED_ENV = new Set([
  'TOKEN_NAME', 'TOKEN_SYMBOL', 'TOKEN_SUPPLY', 'RECOVERY_DELAY', 'TARGET_CHAIN_ID', 'TOKEN_ADDRESS',
  'WALKTHROUGH_MNEMONIC', 'WALKTHROUGH_GAS_TOPUP', 'WALKTHROUGH_STOP_AFTER', 'HOLDER_ADDRESS',
]);
const LOCAL_HOSTS = new Set(['127.0.0.1', 'localhost']);
const ADDRESS = /^0x[0-9a-fA-F]{40}$/;

// Every forge still running when this process exits is killed.
const live = new Set();
let exitHookInstalled = false;
function trackForExit(child) {
  if (!exitHookInstalled) {
    exitHookInstalled = true;
    process.on('exit', () => { for (const c of live) { try { c.kill('SIGKILL'); } catch { /* gone */ } } });
  }
  live.add(child);
}

function validate(options) {
  if (options === null || typeof options !== 'object') throw new TypeError('options must be an object');
  for (const k of Object.keys(options)) {
    if (!OPTIONS.includes(k)) throw new TypeError(`unknown option "${k}"`);
  }
  const o = {
    bin: 'forge', broadcast: false, env: {}, extraArgs: [], timeoutMs: 300000, projectDir: CONTRACTS_DIR, ...options,
  };
  if (typeof o.target !== 'string' || !/^[^\s:]+:[A-Za-z_][A-Za-z0-9_]*$/.test(o.target)) {
    throw new TypeError('target must be "<file>:<Contract>", for example script/Deploy.s.sol:Deploy');
  }
  validateRpcUrl(o.rpcUrl);
  if (o.sender !== undefined && !(typeof o.sender === 'string' && ADDRESS.test(o.sender))) {
    throw new TypeError('sender must be a 0x address');
  }
  if (typeof o.broadcast !== 'boolean') throw new TypeError('broadcast must be a boolean');
  if (typeof o.bin !== 'string' || o.bin === '') throw new TypeError('bin must be a non-empty string');
  if (typeof o.projectDir !== 'string' || o.projectDir === '') throw new TypeError('projectDir must be a non-empty string');
  if (!Number.isSafeInteger(o.timeoutMs) || o.timeoutMs < 1) throw new TypeError('timeoutMs must be a positive integer');
  if (o.env === null || typeof o.env !== 'object' || Array.isArray(o.env)) throw new TypeError('env must be an object');
  for (const [k, v] of Object.entries(o.env)) {
    if (!ALLOWED_ENV.has(k)) throw new TypeError(`env may not set ${k}: it is not on the allowlist`);
    if (typeof v !== 'string') throw new TypeError(`env value of ${k} must be a string`);
  }
  if (!Array.isArray(o.extraArgs) || o.extraArgs.some((a) => typeof a !== 'string')) {
    throw new TypeError('extraArgs must be an array of strings');
  }
  checkExtraArgs(o.extraArgs);
  return o;
}

// Every argument is a listed flag, a listed flag's value, or -v..-vvvvv; anything else is refused.
function checkExtraArgs(args) {
  for (let i = 0; i < args.length; i += 1) {
    const a = args[i];
    if (VERBOSITY.test(a)) continue;
    const eq = a.indexOf('=');
    const flag = eq < 0 ? a : a.slice(0, eq);
    if (!ALLOWED_FLAGS.has(flag)) throw new TypeError(`extraArgs may not contain ${flag === '' ? '""' : flag}: it is not on the allowlist`);
    const takesValue = ALLOWED_FLAGS.get(flag);
    if (eq >= 0) {
      if (!takesValue || !flag.startsWith('--') || a.length === eq + 1) throw new TypeError(`extraArgs: bad use of ${flag}`);
    } else if (takesValue) {
      i += 1;
      const value = args[i];
      if (value === undefined || value === '' || value.startsWith('-')) throw new TypeError(`extraArgs: ${flag} needs a value`);
    }
  }
}

// Local only, so a test can never reach a public network.
function validateRpcUrl(rpcUrl) {
  let u;
  try { u = new URL(rpcUrl); } catch { throw new TypeError('rpcUrl must be an http://127.0.0.1:<port> or http://localhost:<port> URL'); }
  const ok = typeof rpcUrl === 'string' && u.protocol === 'http:' && LOCAL_HOSTS.has(u.hostname) && u.port !== ''
    && u.username === '' && u.password === '';
  if (!ok) throw new TypeError('rpcUrl must be an http://127.0.0.1:<port> or http://localhost:<port> URL');
}

function buildArgs(o) {
  const args = ['script', o.target, '--rpc-url', o.rpcUrl, '--non-interactive'];
  if (o.broadcast) args.push('--broadcast', '--slow');
  if (o.sender) args.push('--unlocked', '--sender', o.sender);
  return args.concat(o.extraArgs);
}

// The one numeric chain-id directory forge wrote, or null.
function readRun(broadcastDir, target, broadcast) {
  const scriptDir = path.join(broadcastDir, path.basename(target.split(':')[0]));
  if (!fs.existsSync(scriptDir)) return null;
  const chainDirs = fs.readdirSync(scriptDir).filter((d) => /^\d+$/.test(d));
  for (const d of chainDirs) {
    const file = path.join(scriptDir, d, ...(broadcast ? [] : ['dry-run']), 'run-latest.json');
    if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, 'utf8'));
  }
  return null;
}

// Receipts are read only from run-latest.json, which forge writes after it has polled them.
async function runForgeScript(options) {
  const o = validate(options);
  if (fs.existsSync(path.join(o.projectDir, '.env'))) {
    throw new Error(`${path.join(o.projectDir, '.env')} exists: forge would load it into every run. `
      + 'Keep .env at the repository root (template: deploy.env.example).');
  }
  const broadcastDir = fs.mkdtempSync(path.join(os.tmpdir(), 'script-dry-run-'));
  const env = { PATH: process.env.PATH, FOUNDRY_BROADCAST: broadcastDir };
  if (process.env.HOME !== undefined) env.HOME = process.env.HOME;
  Object.assign(env, o.env);
  const child = spawn(o.bin, buildArgs(o), { cwd: o.projectDir, env, stdio: ['ignore', 'pipe', 'pipe'] });
  trackForExit(child);
  let stdout = '';
  let stderr = '';
  child.stdout.on('data', (d) => { stdout += d; });
  child.stderr.on('data', (d) => { stderr += d; });
  const { code, signal } = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      child.kill('SIGKILL');
      reject(new Error(`${o.bin} did not finish within ${o.timeoutMs} ms and was killed`));
    }, o.timeoutMs);
    child.once('error', (e) => { clearTimeout(timer); live.delete(child); reject(new Error(`cannot start "${o.bin}": ${e.message}`)); });
    child.once('close', (c, s) => { clearTimeout(timer); live.delete(child); resolve({ code: c, signal: s }); });
  });
  return { code, signal, stdout, stderr, broadcastDir, run: readRun(broadcastDir, o.target, o.broadcast) };
}

module.exports = { runForgeScript };
