'use strict';
// Runs a Foundry script against a local chain, with a clean environment, and returns the parsed
// broadcast file (D1.1, #65). Node built-ins only. See README.md.
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const CONTRACTS_DIR = path.join(__dirname, '..', '..', 'contracts');
const OPTIONS = ['target', 'rpcUrl', 'sender', 'broadcast', 'env', 'extraArgs', 'timeoutMs', 'bin', 'projectDir'];
// Flags that would put a key, a remote chain, a broadcast or a leaky trace into a dry run, read from
// forge 1.9.0's `forge script --help` plus its hidden aliases. --json and its alias --format-json
// print the mnemonic and derived private keys in the trace (D1.3a explains); --decode-internal
// prints internal-function arguments, keys included, in text traces. A denylist goes stale (1.9.0
// added the --session-* family), so D1.3a should consider an allowlist.
const FORBIDDEN = new Set([
  '--broadcast', '--rpc-url', '--fork-url', '--private-key', '--private-keys', '--account', '--accounts',
  '--password', '--password-file', '--interactive', '--interactives', '--json', '--format-json',
  '--debug', '--dump', '--decode-internal', '--ledger', '--trezor', '--aws', '--gcp', '--turnkey',
  '--browser', '--etherscan-api-key', '--verify', '--verify-external',
]);
// Families: a flag that starts with one of these is refused too (--mnemonics, --keystore-x, --session-*).
const FORBIDDEN_PREFIXES = ['--mnemonic', '--keystore', '--session', '--tempo', '--hd-paths', '--sponsor-url', '--browser', '--verifier'];
// Short flags: -r is --rpc-url, -l --ledger, -t --trezor, -i --interactive. A single-dash argument
// may not contain any of them, which also refuses bundles such as -vi and values such as -rhttp://x.
const FORBIDDEN_SHORT = /[rlti]/;
// forge reads these as --keystore, --account, --password-file, --etherscan-api-key and
// --verifier-api-key, and the helper sets FOUNDRY_BROADCAST itself.
const FORBIDDEN_ENV = new Set([
  'ETH_KEYSTORE', 'ETH_KEYSTORE_ACCOUNT', 'ETH_PASSWORD', 'ETHERSCAN_API_KEY', 'VERIFIER_API_KEY', 'TEMPO_SPONSOR_URL',
]);
// forge reads any FOUNDRY_<key> or DAPP_<key>, in any letter case, as config, and eth_rpc_url there
// wins over --rpc-url, so the caller's env may not hold one. The helper sets FOUNDRY_BROADCAST itself.
const FORBIDDEN_ENV_PREFIX = /^(FOUNDRY|DAPP)_/i;
const LOCAL_HOSTS = new Set(['127.0.0.1', 'localhost']);
const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;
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
    if (!ENV_NAME.test(k)) throw new TypeError(`env name "${k}" is not valid`);
    if (typeof v !== 'string') throw new TypeError(`env value of ${k} must be a string`);
    if (FORBIDDEN_ENV.has(k) || FORBIDDEN_ENV_PREFIX.test(k)) throw new TypeError(`env may not set ${k}`);
  }
  if (!Array.isArray(o.extraArgs) || o.extraArgs.some((a) => typeof a !== 'string')) {
    throw new TypeError('extraArgs must be an array of strings');
  }
  for (const a of o.extraArgs) {
    const flag = a.split('=')[0];
    const short = /^-[^-]/.test(flag) && FORBIDDEN_SHORT.test(flag);
    if (FORBIDDEN.has(flag) || FORBIDDEN_PREFIXES.some((p) => flag.startsWith(p)) || short) {
      throw new TypeError(`extraArgs may not contain ${flag}`);
    }
  }
  return o;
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
  const args = ['script', o.target, '--rpc-url', o.rpcUrl, '--non-interactive', '--offline'];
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
