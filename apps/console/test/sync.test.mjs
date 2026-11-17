// The console carries a copy of the signing core (src/core.mjs). It must match the authenticator source.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
test('the console copy of the signing core matches the authenticator source', () => {
  const source = fs.readFileSync(path.join(here, '..', '..', '..', 'packages', 'authenticator-core', 'src', 'core.mjs'), 'utf8');
  const copy = fs.readFileSync(path.join(here, '..', 'src', 'core.mjs'), 'utf8');
  assert.equal(copy, source, 'run `npm run abi` in apps/console/ to refresh the copy');
});
