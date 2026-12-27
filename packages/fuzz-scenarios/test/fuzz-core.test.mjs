// node --test test/fuzz-core.test.mjs # 1 test
import { test } from 'node:test';

test('the core fuzzer module loads', async () => {
  await import('../src/fuzz-core.mjs');
});
