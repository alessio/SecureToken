// The console carries copies of the signing core, QR codec and request handler. Each must match its source.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
test('the console copies of the authenticator sources match them', () => {
  const core = path.join(here, '..', '..', '..', 'packages', 'authenticator-core', 'src', 'core.mjs');
  for (const name of ['core.mjs', 'transport.mjs', 'device-app.mjs']) {
    const source = fs.readFileSync(path.join(path.dirname(core), name), 'utf8');
    const copy = fs.readFileSync(path.join(here, '..', 'src', name), 'utf8');
    assert.equal(copy, source, `run \`npm run abi\` in apps/console/ to refresh ${name}`);
  }
});
