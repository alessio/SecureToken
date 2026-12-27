// node --test test/fuzz-flows.test.mjs # 1 test
import { test } from 'node:test';

test('the flow fuzzer module loads', async () => {
  await import('../src/fuzz-flows.mjs');
});
