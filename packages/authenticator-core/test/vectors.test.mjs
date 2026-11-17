// Regression check: the core must still reproduce the stored vectors byte for byte.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateRequest, signRequest } from '../src/core.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const v = JSON.parse(fs.readFileSync(path.join(here, '..', 'vectors', 'vectors.json'), 'utf8'));

for (const c of v.positive) {
  test(`vector ${c.id} reproduces digest, summary and signature`, () => {
    const r = signRequest(c.request, v.policy, v.deviceKey);
    assert.equal(r.ok, true);
    assert.equal(r.digest, c.digest);
    assert.deepEqual(r.lines, c.summary);
    assert.equal(r.signature, c.signature);
  });
}
for (const c of v.negative) {
  test(`vector ${c.id} is rejected with "${c.expectedError}"`, () => {
    const r = validateRequest(c.request, v.policy);
    assert.equal(r.ok, false);
    assert.ok(r.errors.some((e) => e.includes(c.expectedError)), r.errors.join('; '));
  });
}
