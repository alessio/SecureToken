'use strict';
// Runs a Foundry script against a local chain, with a clean environment, and returns the parsed
// broadcast file (D1.1, #65). Node built-ins only. See README.md.
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const CONTRACTS_DIR = path.join(__dirname, '..', '..', 'contracts');
const OPTIONS = ['target', 'rpcUrl', 'sender', 'broadcast', 'env', 'extraArgs', 'timeoutMs', 'bin', 'projectDir', 'signer', 'castBin'];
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
  ['--start-fresh', false], // the runbook's interruption procedure (D1.3d, #82)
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
// The ten addresses of the public test mnemonic `abandon ... about` at m/44'/60'/0'/0/0..9 (D1.3d, #82). A
// keystore signer is accepted only if it is one of these: a real key can never go through the helper.
const DEV_ADDRESSES = Object.freeze([
  '0x9858EfFD232B4033E47d90003D41EC34EcaEda94', '0x6Fac4D18c912343BF86fa7049364Dd4E424Ab9C0',
  '0xb6716976A3ebe8D39aCEB04372f22Ff8e6802D7A', '0xF3f50213C1d2e255e4B2bAD430F8A38EEF8D718E',
  '0x51cA8ff9f1C0a99f88E86B8112eA3237F55374cA', '0xA40cFBFc8534FFC84E20a7d8bBC3729B26a35F6f',
  '0xB191a13bfE648B61002F2e2135867015B71816a6', '0x593814d3309e2dF31D112824F0bb5aa7Cb0D7d47',
  '0xB14c391e2bf19E5a26941617ab546FA620A4f163', '0x4C1C56443AbFe6dD33de31dAaF0a6E929DBc4971',
]);
const LOCAL_CHAIN_ID = '0x7a69'; // 31337

// Every forge still running when this process exits is killed, and every broadcast lock is released.
const live = new Set();
const liveLocks = new Set();
let exitHookInstalled = false;
function installExitHook() {
  if (exitHookInstalled) return;
  exitHookInstalled = true;
  process.on('exit', () => {
    for (const c of live) { try { c.kill('SIGKILL'); } catch { /* gone */ } }
    for (const release of liveLocks) { try { release(); } catch { /* gone */ } }
  });
}
function trackForExit(child) {
  installExitHook();
  live.add(child);
}
function isProcessAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code !== 'ESRCH'; }
}
function acquireBroadcastLock(projectDir, target) {
  const scriptFile = path.basename(target.split(':')[0]);
  let resolved = path.resolve(projectDir);
  try { resolved = fs.realpathSync(projectDir); } catch { /* keep resolved path */ }
  const key = crypto.createHash('sha256').update(`${resolved}\0${scriptFile}`).digest('hex').slice(0, 16);
  const lockPath = path.join(os.tmpdir(), `script-dry-run-lock-${key}.lock`);
  const reclaimPath = `${lockPath}.reclaim`;
  const token = `${process.pid}:${crypto.randomUUID()}`;
  const refuse = (holder) => new Error(
    `another broadcast of ${scriptFile} is already running for ${projectDir} (PID ${holder}, lock ${lockPath}); refusing to share forge recovery state`,
  );
  const readToken = (file) => {
    try { return fs.readFileSync(file, 'utf8').trim(); } catch { return ''; }
  };
  const parsePid = (raw) => {
    const first = raw.split(':', 1)[0];
    const pid = Number(first);
    return Number.isInteger(pid) && pid > 0 ? pid : null;
  };
  const tryCreate = (file, content) => {
    const fd = fs.openSync(file, 'wx');
    try { fs.writeFileSync(fd, `${content}\n`); } finally { fs.closeSync(fd); }
  };
  const acquire = () => {
    try {
      tryCreate(lockPath, token);
      return;
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
    }
    const staleToken = readToken(lockPath);
    const holderPid = parsePid(staleToken);
    if (holderPid === null || isProcessAlive(holderPid)) {
      throw refuse(holderPid === null ? 'unknown' : String(holderPid));
    }
    // Guard stale-lock removal with a short-lived reclaim mutex and re-verify the exact token
    // before unlinking so two processes seeing the same dead PID cannot unlink each other's new lock.
    let reclaimToken = null;
    try {
      reclaimToken = `${process.pid}:${crypto.randomUUID()}`;
      tryCreate(reclaimPath, reclaimToken);
    } catch (e) {
      if (e.code === 'EEXIST') throw refuse(String(holderPid));
      throw e;
    }
    try {
      const current = readToken(lockPath);
      if (current === staleToken) {
        fs.rmSync(lockPath, { force: true });
      }
      try {
        tryCreate(lockPath, token);
      } catch (e) {
        if (e.code === 'EEXIST') {
          const curPid = parsePid(readToken(lockPath));
          throw refuse(curPid === null ? 'unknown' : String(curPid));
        }
        throw e;
      }
    } finally {
      if (reclaimToken !== null && readToken(reclaimPath) === reclaimToken) {
        fs.rmSync(reclaimPath, { force: true });
      }
    }
  };
  acquire();
  let released = false;
  const release = () => {
    if (released) return;
    released = true;
    liveLocks.delete(release);
    if (readToken(lockPath) === token) {
      fs.rmSync(lockPath, { force: true });
    }
  };
  installExitHook();
  liveLocks.add(release);
  return release;
}

function validate(options) {
  if (options === null || typeof options !== 'object') throw new TypeError('options must be an object');
  // Everything checked below is copied once and frozen before validation, and only the copies are
  // used afterwards: a crafted getter cannot return one value during validation and another on copy
  // (#88), and caller mutations during async signer checks cannot reach forge (review of #86).
  const raw = { ...options };
  for (const k of Object.keys(raw)) {
    if (!OPTIONS.includes(k)) throw new TypeError(`unknown option "${k}"`);
  }
  const o = {
    bin: 'forge', broadcast: false, env: {}, extraArgs: [], timeoutMs: 300000, projectDir: CONTRACTS_DIR, castBin: 'cast', ...raw,
  };
  if (typeof o.target !== 'string' || !/^[^\s:]+:[A-Za-z_][A-Za-z0-9_]*$/.test(o.target)) {
    throw new TypeError('target must be "<file>:<Contract>", for example script/Deploy.s.sol:Deploy');
  }
  validateRpcUrl(o.rpcUrl);
  if (o.sender !== undefined && !(typeof o.sender === 'string' && ADDRESS.test(o.sender))) {
    throw new TypeError('sender must be a 0x address');
  }
  if (typeof o.castBin !== 'string' || o.castBin === '') throw new TypeError('castBin must be a non-empty string');
  if (o.castBin.includes('/') && !path.isAbsolute(o.castBin)) throw new TypeError('castBin must be a command name or an absolute path');
  if (o.signer !== undefined) validateSigner(o);
  if (typeof o.broadcast !== 'boolean') throw new TypeError('broadcast must be a boolean');
  if (typeof o.bin !== 'string' || o.bin === '') throw new TypeError('bin must be a non-empty string');
  if (typeof o.projectDir !== 'string' || o.projectDir === '') throw new TypeError('projectDir must be a non-empty string');
  if (!Number.isSafeInteger(o.timeoutMs) || o.timeoutMs < 1) throw new TypeError('timeoutMs must be a positive integer');
  if (o.env === null || typeof o.env !== 'object' || Array.isArray(o.env)) throw new TypeError('env must be an object');
  o.env = Object.freeze({ ...o.env });
  for (const [k, v] of Object.entries(o.env)) {
    if (!ALLOWED_ENV.has(k)) throw new TypeError(`env may not set ${k}: it is not on the allowlist`);
    if (typeof v !== 'string') throw new TypeError(`env value of ${k} must be a string`);
  }
  if (!Array.isArray(o.extraArgs)) throw new TypeError('extraArgs must be an array of strings');
  o.extraArgs = Object.freeze([...o.extraArgs]);
  if (o.extraArgs.some((a) => typeof a !== 'string')) throw new TypeError('extraArgs must be an array of strings');
  checkExtraArgs(o.extraArgs);
  return o;
}

// signer: { keystore, passwordFile }, absolute paths (D1.3d, #82). Never combined with --unlocked.
function validateSigner(o) {
  if (o.signer === null || typeof o.signer !== 'object' || Array.isArray(o.signer)) {
    throw new TypeError('signer must be an object { keystore, passwordFile }');
  }
  const s = Object.freeze({ ...o.signer });
  for (const k of Object.keys(s)) {
    if (k !== 'keystore' && k !== 'passwordFile') throw new TypeError(`signer: unknown key "${k}"`);
  }
  for (const k of ['keystore', 'passwordFile']) {
    if (typeof s[k] !== 'string' || !path.isAbsolute(s[k])) throw new TypeError(`signer.${k} must be an absolute path`);
  }
  if (o.sender !== undefined) throw new TypeError('signer cannot be combined with sender (--unlocked)');
  if (o.broadcast !== true) throw new TypeError('signer requires broadcast: true');
  o.signer = s;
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
  if (o.signer) args.push('--account', o.signer.keystore, '--password-file', o.signer.passwordFile, '--sender', o.signerAddress);
  return args.concat(o.extraArgs);
}

function checkRegularFile(name, file) {
  let st;
  try { st = fs.lstatSync(file); } catch { throw new Error(`signer.${name} does not exist`); }
  if (st.isSymbolicLink()) throw new Error(`signer.${name} is a symbolic link, not a regular file`);
  if (!st.isFile()) throw new Error(`signer.${name} is not a regular file`);
}

// The keystore's address, from cast, in a clean environment. cast's own output is never echoed.
function resolveSigner(o) {
  return new Promise((resolve, reject) => {
    const fail = () => reject(new Error('cannot open the keystore (cast could not resolve its address with the password file)'));
    const env = { PATH: process.env.PATH };
    if (process.env.HOME !== undefined) env.HOME = process.env.HOME;
    // A fresh, empty folder of its own: cast never runs in the shared temporary folder, where a relative
    // PATH entry could find a planted binary or load a .env placed there (review of #86; a foundry.toml
    // in an ancestor directory can still make cast load the .env beside it, which fails closed).
    const cwd = fs.mkdtempSync(path.join(os.tmpdir(), 'script-dry-run-cast-'));
    const done = () => fs.rmSync(cwd, { recursive: true, force: true });
    let child;
    try {
      child = spawn(o.castBin, ['wallet', 'address', '--account', o.signer.keystore, '--password-file', o.signer.passwordFile],
        { cwd, env, stdio: ['ignore', 'pipe', 'ignore'] });
    } catch {
      done();
      return fail();
    }
    let stdout = '';
    const timer = setTimeout(() => child.kill('SIGKILL'), 60000);
    child.stdout.on('data', (d) => { stdout += d; });
    child.once('error', () => { clearTimeout(timer); done(); fail(); });
    child.once('close', (code) => {
      clearTimeout(timer);
      done();
      const address = stdout.trim();
      if (code !== 0 || !ADDRESS.test(address)) return fail();
      return resolve(address);
    });
  });
}

// Only the public dev accounts, only on the local chain 31337, all checked before forge starts.
async function prepareSigner(o) {
  checkRegularFile('keystore', o.signer.keystore);
  checkRegularFile('passwordFile', o.signer.passwordFile);
  const address = await resolveSigner(o);
  const dev = DEV_ADDRESSES.find((a) => a.toLowerCase() === address.toLowerCase());
  if (dev === undefined) throw new Error(`signer ${address} is not one of the public dev accounts`);
  let result;
  try {
    const res = await fetch(o.rpcUrl, {
      method: 'POST', headers: { 'content-type': 'application/json' }, redirect: 'error', signal: AbortSignal.timeout(10000),
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'eth_chainId', params: [] }),
    });
    result = (await res.json()).result;
  } catch { throw new Error(`the RPC at ${o.rpcUrl} did not answer eth_chainId`); }
  if (typeof result !== 'string' || !/^0x[0-9a-fA-F]+$/.test(result)) throw new Error(`the RPC at ${o.rpcUrl} did not answer eth_chainId with a chain id`);
  if (result.toLowerCase() !== LOCAL_CHAIN_ID) throw new Error(`the RPC reports chain id ${BigInt(result)}, not 31337: only the local chain is allowed with a signer`);
  return dev;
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
  if (o.signer) o.signerAddress = await prepareSigner(o);
  if (fs.existsSync(path.join(o.projectDir, '.env'))) {
    throw new Error(`${path.join(o.projectDir, '.env')} exists: forge would load it into every run. `
      + 'Keep .env at the repository root (template: deploy.env.example).');
  }
  // Concurrent broadcasts of the same script in one projectDir would race on forge's shared
  // cache/<Script>.s.sol/<chainId>/run-latest.json.recovery.json (#97).
  const releaseLock = o.broadcast ? acquireBroadcastLock(o.projectDir, o.target) : () => {};
  let broadcastDir;
  let child;
  try {
    broadcastDir = fs.mkdtempSync(path.join(os.tmpdir(), 'script-dry-run-'));
    const env = { PATH: process.env.PATH, FOUNDRY_BROADCAST: broadcastDir };
    if (process.env.HOME !== undefined) env.HOME = process.env.HOME;
    Object.assign(env, o.env);
    child = spawn(o.bin, buildArgs(o), { cwd: o.projectDir, env, stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (e) {
    releaseLock();
    if (broadcastDir) fs.rmSync(broadcastDir, { recursive: true, force: true });
    throw e;
  }
  trackForExit(child);
  let stdout = '';
  let stderr = '';
  child.stdout.on('data', (d) => { stdout += d; });
  child.stderr.on('data', (d) => { stderr += d; });
  const { code, signal } = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      child.kill('SIGKILL');
      const e = new Error(`${o.bin} did not finish within ${o.timeoutMs} ms and was killed`);
      e.broadcastDir = broadcastDir; // so a caller can read the killed run's run-latest.json and remove the folder
      reject(e);
    }, o.timeoutMs);
    child.once('error', (e) => { clearTimeout(timer); live.delete(child); releaseLock(); reject(new Error(`cannot start "${o.bin}": ${e.message}`)); });
    child.once('close', (c, s) => { clearTimeout(timer); live.delete(child); releaseLock(); resolve({ code: c, signal: s }); });
  });
  return { code, signal, stdout, stderr, broadcastDir, run: readRun(broadcastDir, o.target, o.broadcast) };
}

module.exports = { runForgeScript, DEV_ADDRESSES };
