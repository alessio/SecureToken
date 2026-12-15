'use strict';
// Keeps the last N lines of a process's output, with key-shaped hex redacted (S1.5a, #48).
// Calls onLine(rawLine) for every complete line so the caller can watch for text.

const KEY_SHAPED = /0x[0-9a-fA-F]{64}/g;
const redact = (s) => s.replace(KEY_SHAPED, '0x<redacted>');

function createTail(max = 20, onLine = () => {}) {
  const lines = [];
  const partial = { stdout: '', stderr: '' };
  const push = (line) => {
    onLine(line);
    lines.push(redact(line));
    if (lines.length > max) lines.shift();
  };
  return {
    feed(stream, chunk) {
      const parts = (partial[stream] + chunk).split(/\r?\n/);
      partial[stream] = parts.pop();
      parts.forEach(push);
    },
    text() {
      const rest = Object.values(partial).filter(Boolean).map(redact);
      return lines.concat(rest).slice(-max).join('\n');
    },
  };
}

module.exports = { createTail, redact };
