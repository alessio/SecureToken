// node --test test/qr.test.mjs # 1 test
import { test } from 'node:test';

test('the QR module loads', async () => {
  await import('../qr.mjs');
});
