// The phone page: the screens around the vault. It never sees the key.
import QrCreator from 'qr-creator';
import { REQUEST_PREFIX } from 'two-factor-authenticator-core/transport.mjs';
import { CONFIG } from './config.js';
import { createVault } from './vault.mjs';
import { policyFromConfig } from './policy.mjs';
// A namespace import, so that the page still loads while qr.mjs (P3.B2) is a skeleton.
import * as qr from './qr.mjs';

const $ = (id) => document.getElementById(id);

let vault = null;
let session = null;
let decide = null;   // resolves the approval on screen
let scan = null;     // aborts the running scan
let settle;          // the timer that enables Approve

function show(screen, message = '') {
  for (const section of document.querySelectorAll('section')) section.hidden = section.id !== screen;
  $('status').textContent = message;
}

/** Runs an action and puts its error on the page. */
const on = (id, action) => $(id).addEventListener('click', async () => {
  $('status').textContent = '';
  try {
    await action();
  } catch (error) {
    $('status').textContent = error.message;
  }
});

function drawQr(canvas, text) {
  try {
    qr.showQr(canvas, text, { render: QrCreator.render });
    canvas.hidden = false;
  } catch {
    canvas.hidden = true;   // the text is always shown beside it
  }
}

async function copy(field) {
  try {
    await navigator.clipboard.writeText(field.value);
    $('status').textContent = 'Copied.';
  } catch {
    field.select();
    $('status').textContent = 'Select the text and copy it.';
  }
}

function start() {
  if (session) session.lock();
  session = null;
  show(vault.address() ? 'unlock' : 'create');
}

async function home(message) {
  $('address').value = session.address;
  $('request').value = '';
  $('response').value = '';
  $('video').hidden = true;
  $('cancel-scan').hidden = true;
  drawQr($('address-qr'), session.address);
  show('home', message);
  let support = 'no-detector';
  try {
    support = await qr.scanSupport();
  } catch { /* no scanner: paste instead */ }
  $('scan').hidden = support !== 'ok';
  $('no-scan').hidden = support === 'ok';
}

async function unlock(passphrase) {
  const opened = await vault.unlock(passphrase);
  // Deleted while the passphrase was being checked: that key is gone, so its address must not be shown.
  if (vault.address() !== opened.address) {
    opened.lock();
    return start();
  }
  session = opened;
  await home();
}

/** Shows the lines and waits for the user. */
function approve(lines) {
  $('lines').replaceChildren(...lines.map((line) => {
    const item = document.createElement('li');
    item.textContent = line;
    return item;
  }));
  show('approval');
  // A second tap meant for the previous screen's button must not approve lines nobody has read.
  $('approve').disabled = true;
  clearTimeout(settle);
  settle = setTimeout(() => { $('approve').disabled = false; }, 1000);
  return new Promise((resolve) => { decide = resolve; });
}

function answer(approved) {
  const resolve = decide;
  decide = null;
  if (resolve) resolve(approved);
}

async function review(requestText) {
  let rejected = false;
  try {
    // The clock is read for each request.
    const policy = policyFromConfig(CONFIG, Math.floor(Date.now() / 1000));
    const response = await session.handle(requestText, {
      policy,
      approve: async (lines) => {
        const approved = await approve(lines);
        rejected = !approved;
        return approved;
      },
    });
    $('response').value = response;
    drawQr($('response-qr'), response);
    show('respond');
  } catch (error) {
    await home(rejected ? 'Rejected. No response was made.' : error.message);
  }
}

on('create-button', async () => {
  const passphrase = $('new-passphrase').value;
  if (passphrase !== $('repeat-passphrase').value) throw new Error('the two passphrases differ');
  $('status').textContent = 'Creating the key…';
  await vault.create(passphrase);
  $('new-passphrase').value = '';
  $('repeat-passphrase').value = '';
  await unlock(passphrase);
});

on('unlock-button', async () => {
  const passphrase = $('passphrase').value;
  $('passphrase').value = '';
  $('status').textContent = 'Unlocking…';
  await unlock(passphrase);
});

for (const button of document.querySelectorAll('.wipe')) {
  button.addEventListener('click', () => {
    if (!window.confirm('Delete the device key? There is no backup, and it cannot be undone.')) return;
    vault.wipe();
    start();
  });
}

on('copy-address', () => copy($('address')));
on('copy-response', () => copy($('response')));
on('paste-button', () => {
  scan?.abort();   // a paste ends a running scan, so two requests never meet
  return review(qr.readPasted($('request').value, REQUEST_PREFIX));
});

on('scan', async () => {
  if (scan) return;
  scan = new AbortController();
  const { signal } = scan;
  $('video').hidden = false;
  $('cancel-scan').hidden = false;
  try {
    const requestText = await qr.scanQr({ video: $('video'), prefix: REQUEST_PREFIX, signal });
    // Locked, cancelled or pasted while the camera was on: drop the result.
    if (!signal.aborted) await review(requestText);
  } catch (error) {
    if (!signal.aborted) throw error;
  } finally {
    scan = null;
    $('video').hidden = true;
    $('cancel-scan').hidden = true;
  }
});

on('cancel-scan', () => scan?.abort());
on('approve', () => answer(true));
on('reject', () => answer(false));
on('done', () => home());
on('lock', () => {
  scan?.abort();
  start();
});

if (!window.isSecureContext || !window.crypto?.subtle) {
  show('unavailable', 'This page needs HTTPS or localhost. It does nothing over plain HTTP.');
} else if (!CONFIG) {
  show('unavailable', 'This copy is not configured. Build it with build.mjs.');
} else {
  try {
    vault = createVault({ storage: window.localStorage });
    start();
  } catch {
    show('unavailable', 'This browser does not allow storage for this page.');
  }
}
