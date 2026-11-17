// Browser end-to-end test. Drives the real console page and the phone page in headless Chromium,
// against a local chain with the real contract. Checks the on-chain result, not only the page text.
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import chromium from '@sparticuz/chromium';
import puppeteer from 'puppeteer-core';
import { Contract, JsonRpcProvider, getAddress } from 'ethers';
import { startLocalChain } from './chain.mjs';
import { buildSite, serveSite } from './site.mjs';
import { deviceAddress } from '../src/core.mjs';
import abi from '../src/abi.mjs';

const PORT = 8091;
const results = [];
const check = (name, fn) => results.push({ name, fn });

const chain = await startLocalChain(8545);
const siteDir = path.join(os.tmpdir(), 'twofa-e2e-site');
buildSite(siteDir, chain);
const server = await serveSite(siteDir, PORT);
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true });

const token = new Contract(chain.token, abi, new JsonRpcProvider(chain.rpcUrl, chain.chainId, { staticNetwork: true }));
const RECIPIENT = '0x00000000000000000000000000000000000000B0';
const GUARDIAN = '0x00000000000000000000000000000000000000E0';
const OTHER_KEY = '0x' + '44'.repeat(32);   // a different phone key, for the refusal test

async function waitText(page, sel, pattern, timeout = 60000) {
  await page.waitForFunction((s, p) => new RegExp(p).test(document.querySelector(s)?.textContent || ''), { timeout }, sel, pattern.source);
}
async function setValue(page, sel, value) {
  await page.$eval(sel, (el, v) => { el.value = v; el.dispatchEvent(new Event('input')); }, value);
}
async function clickAndWaitPhone(page) {
  await page.waitForFunction(() => !document.getElementById('phone').hidden && document.getElementById('request-text').value.length > 0, { timeout: 60000 });
  return page.$eval('#request-text', (el) => el.value);
}
/** Paste the request into the phone page, read it, approve, and copy the response back. */
async function phoneSigns(phonePage, requestText, { approve = true, key } = {}) {
  await phonePage.bringToFront();
  if (key) await setValue(phonePage, '#key', key);
  await setValue(phonePage, '#request', requestText);
  await phonePage.click('#read');
  if (!approve) {
    await phonePage.waitForFunction(() => !document.getElementById('decision').hidden);
    await phonePage.click('#reject');
    await phonePage.waitForFunction(() => /user rejected|refused|rejected/i.test(document.getElementById('msg').textContent) || document.getElementById('msg').className === 'bad', { timeout: 60000 });
    return null;
  }
  await phonePage.waitForFunction(() => !document.getElementById('decision').hidden, { timeout: 60000 });
  await phonePage.click('#approve');
  await phonePage.waitForFunction(() => document.getElementById('response').value.startsWith('twofa:sig:1:'), { timeout: 60000 });
  return phonePage.$eval('#response', (el) => el.value);
}

try {
  const consolePage = await browser.newPage();
  const phonePage = await browser.newPage();
  const errors = [];
  consolePage.on('pageerror', (e) => errors.push('console: ' + e.message));
  phonePage.on('pageerror', (e) => errors.push('phone: ' + e.message));

  await consolePage.goto(`http://localhost:${PORT}/?testwallet=1`, { waitUntil: 'networkidle0' });
  await phonePage.goto(`http://localhost:${PORT}/phone.html`, { waitUntil: 'networkidle0' });
  await phonePage.waitForFunction(() => /^0x[0-9a-fA-F]{40}$/.test(document.getElementById('address').textContent));
  const phoneAddress = await phonePage.$eval('#address', (el) => el.textContent);
  assert.equal(phoneAddress, deviceAddress('0x' + '22'.repeat(32)), 'phone shows its device address');

  // 1. Connect the wallet (EIP-6963 selection of the io.metamask provider)
  await consolePage.bringToFront();
  await consolePage.click('#connect');
  await waitText(consolePage, '#wallet', /TEST WALLET/);
  const connected = await consolePage.$eval('#wallet', (el) => el.textContent);
  assert.ok(connected.includes(chain.owner), 'connected account is the token owner');
  await setValue(consolePage, '#device', phoneAddress);

  // 2. Enroll
  await setValue(consolePage, '#guardian', GUARDIAN);
  await consolePage.click('#enroll');
  const enrollReq = await clickAndWaitPhone(consolePage);
  const enrollResp = await phoneSigns(phonePage, enrollReq);
  await consolePage.bringToFront();
  await setValue(consolePage, '#response', enrollResp);
  await consolePage.click('#submit-response');
  await waitText(consolePage, '#status', /Enroll done|Enroll failed/);
  const enrollStatus = await consolePage.$eval('#status', (el) => el.textContent);
  assert.match(enrollStatus, /Enroll done/, enrollStatus);
  // Checked now: a deferred check would read the state after the later disable step.
  assert.equal(getAddress(await token.authenticatorOf(chain.owner)), getAddress(phoneAddress), 'contract records the phone as the device');
  assert.equal(getAddress(await token.guardianOf(chain.owner)), getAddress(GUARDIAN), 'contract records the guardian');
  results.push({ name: 'enroll: the contract records the phone and the guardian', fn: async () => {} });

  // 3. Send 2.5 tokens
  await setValue(consolePage, '#to', RECIPIENT);
  await setValue(consolePage, '#amount', '2.5');
  await consolePage.click('#send');
  const sendReq = await clickAndWaitPhone(consolePage);
  const sendResp = await phoneSigns(phonePage, sendReq);
  await consolePage.bringToFront();
  await setValue(consolePage, '#response', sendResp);
  await consolePage.click('#submit-response');
  await waitText(consolePage, '#status', /Send done|Send failed/);
  assert.match(await consolePage.$eval('#status', (el) => el.textContent), /Send done/);
  check('send: the recipient receives exactly 2.5 tokens', async () => {
    assert.equal(await token.balanceOf(RECIPIENT), 25n * 10n ** 17n);
  });

  // 4. The phone uses a different key: the console refuses before sending anything
  await setValue(consolePage, '#amount', '1');
  await consolePage.click('#send');
  const badReq = await clickAndWaitPhone(consolePage);
  const badResp = await phoneSigns(phonePage, badReq, { key: OTHER_KEY });
  await consolePage.bringToFront();
  await setValue(consolePage, '#response', badResp);
  await consolePage.click('#submit-response');
  await waitText(consolePage, '#status', /Send failed/);
  const refusal = await consolePage.$eval('#status', (el) => el.textContent);
  assert.match(refusal, /not the enrolled device/, refusal);
  await phonePage.bringToFront();
  await setValue(phonePage, '#key', '0x' + '22'.repeat(32));
  check('refused send: recipient balance unchanged', async () => {
    assert.equal(await token.balanceOf(RECIPIENT), 25n * 10n ** 17n);
  });

  // 5. The user rejects on the phone: nothing is signed or sent
  await consolePage.bringToFront();
  await setValue(consolePage, '#amount', '3');
  await consolePage.click('#send');
  const rejReq = await clickAndWaitPhone(consolePage);
  await phonePage.bringToFront();
  await setValue(phonePage, '#request', rejReq);
  await phonePage.click('#read');
  await phonePage.waitForFunction(() => !document.getElementById('decision').hidden);
  await phonePage.click('#reject');
  await phonePage.waitForFunction(() => document.getElementById('msg').className === 'bad', { timeout: 60000 });
  await consolePage.bringToFront();
  await consolePage.click('#cancel-phone');
  await waitText(consolePage, '#status', /Send failed/);
  check('rejected send: recipient balance unchanged', async () => {
    assert.equal(await token.balanceOf(RECIPIENT), 25n * 10n ** 17n);
  });

  // 6. Disable 2FA: the phone signs setAuthenticator(0)
  await consolePage.click('#disable');
  const disReq = await clickAndWaitPhone(consolePage);
  const disResp = await phoneSigns(phonePage, disReq);
  await consolePage.bringToFront();
  await setValue(consolePage, '#response', disResp);
  await consolePage.click('#submit-response');
  await waitText(consolePage, '#status', /Disable done|Disable failed/);
  assert.match(await consolePage.$eval('#status', (el) => el.textContent), /Disable done/);
  check('disable: the account is Locked on chain', async () => {
    assert.equal(await token.authenticatorOf(chain.owner), '0x0000000000000000000000000000000000000000');
  });

  // 7. After disable, a signed transfer fails on chain
  await consolePage.bringToFront();
  await setValue(consolePage, '#amount', '1');
  await consolePage.click('#send');
  const lockedReq = await clickAndWaitPhone(consolePage);
  const lockedResp = await phoneSigns(phonePage, lockedReq);
  await consolePage.bringToFront();
  await setValue(consolePage, '#response', lockedResp);
  await consolePage.click('#submit-response');
  await waitText(consolePage, '#status', /Send failed/);
  check('after disable: the transfer is refused by the contract', async () => {
    assert.equal(await token.balanceOf(RECIPIENT), 25n * 10n ** 17n);
  });

  for (const r of results) {
    try {
      await r.fn();
      console.log('PASS', r.name);
    } catch (e) {
      console.log('FAIL', r.name, e.message);
      process.exitCode = 1;
    }
  }
  console.log('PASS connected to the owner account and enrolled through the phone');
  if (errors.length) { console.log('page errors:', errors); process.exitCode = 1; }
  console.log(process.exitCode ? 'E2E FAILED' : 'E2E PASSED');
} catch (e) {
  console.error('E2E ERROR', e);
  process.exitCode = 1;
} finally {
  await browser.close();
  server.close();
  await chain.stop();
}
