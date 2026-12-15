'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const FAKE = path.join(__dirname, '..', 'fixtures', 'fake-anvil.cjs');
const INDEX = path.join(__dirname, '..', 'index.cjs');
const BASE = { chainId: 1337, hardfork: 'shanghai' };

const tmpDirs = [];
function pidFile() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'fake-anvil-'));
  tmpDirs.push(dir);
  return path.join(dir, 'pid');
}
process.on('exit', () => { for (const d of tmpDirs) fs.rmSync(d, { recursive: true, force: true }); });
function readPid(file) {
  return Number(fs.readFileSync(file, 'utf8'));
}
function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code !== 'ESRCH'; }
}
async function waitGone(pid, ms = 3000) {
  const end = Date.now() + ms;
  while (alive(pid) && Date.now() < end) await new Promise((r) => setTimeout(r, 25));
  return !alive(pid);
}
// Runs fn with env vars set, then restores them.
async function withEnv(vars, fn) {
  const old = {};
  for (const k of Object.keys(vars)) { old[k] = process.env[k]; process.env[k] = vars[k]; }
  try { return await fn(); } finally {
    for (const k of Object.keys(vars)) { if (old[k] === undefined) delete process.env[k]; else process.env[k] = old[k]; }
  }
}
module.exports = { FAKE, INDEX, BASE, pidFile, readPid, alive, waitGone, withEnv };
