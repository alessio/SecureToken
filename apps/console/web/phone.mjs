// Phone stand-in. Uses the reference handler (the same logic the Android and iOS apps must match).
import { handleRequest } from 'console/device-app.mjs';
import { deviceAddress } from 'console/core.mjs';
import { CONFIG } from './config.js';

const $ = (id) => document.getElementById(id);
const TEST_KEY = '0x' + '22'.repeat(32);   // public test key, matches the test harness
$('key').value = TEST_KEY;
const show = () => $('address').textContent = (() => {
  try { return deviceAddress($('key').value.trim()); } catch { return 'invalid key'; }
})();
show();
$('key').oninput = show;

let pendingDecision = null;
$('read').onclick = async () => {
  $('response').value = '';
  $('msg').textContent = '';
  $('msg').className = '';
  try {
    const policy = { now: Math.floor(Date.now() / 1000), chains: {
      [CONFIG.chainId]: { contracts: [CONFIG.token], tokens: { [CONFIG.token]: CONFIG.tokenMeta } } } };
    const text = $('request').value.trim();
    const response = await handleRequest(text, {
      privateKey: $('key').value.trim(),
      policy,
      approve: (lines) => new Promise((resolve) => {
        $('lines').hidden = false;
        $('lines').innerHTML = lines.map((l) => `<div>${l.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</div>`).join('');
        $('decision').hidden = false;
        pendingDecision = resolve;
      }),
    });
    $('response').value = response;
    $('msg').textContent = 'Signed. Paste the response into the console.';
  } catch (e) {
    $('msg').textContent = e.message;
    $('msg').className = 'bad';
  } finally {
    $('decision').hidden = true;
    pendingDecision = null;
  }
};
$('approve').onclick = () => pendingDecision?.(true);
$('reject').onclick = () => pendingDecision?.(false);
