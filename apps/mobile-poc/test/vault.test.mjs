// node --test test/vault.test.mjs # 1 test
import { test } from 'node:test';

test('the vault module loads', async () => {
  await import('../vault.mjs');
});
