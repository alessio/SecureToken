'use strict';
// The secret scan shared by the dry-run tests (D1.3a test 18, D1.3b test 11). Not a test file: the
// package's command lists its test files explicitly.
const fs = require('node:fs');
const path = require('node:path');

const lower = (a) => a.toLowerCase();

// The needles: the mnemonic as text and as hex, and each derived key in hex and in decimal (forge
// prints a uint256 in decimal, in console output and in traces). `keys` are 64 hex digits, no 0x.
function secretNeedles(mnemonic, keys) {
  const dec = keys.map((k) => BigInt(`0x${k}`).toString());
  return [mnemonic, Buffer.from(mnemonic, 'utf8').toString('hex'), ...keys, ...dec].map(lower);
}

// The names of the haystacks ([name, text] pairs) that hold a needle, bare or 0x-prefixed.
function leaks(haystacks, needles) {
  return haystacks.filter(([, text]) => {
    const h = lower(text);
    return needles.some((n) => h.includes(n) || h.includes(`0x${n}`));
  }).map(([name]) => name);
}

function filesUnder(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile()).map((e) => path.join(e.parentPath ?? e.path, e.name));
}

module.exports = { secretNeedles, leaks, filesUnder };
