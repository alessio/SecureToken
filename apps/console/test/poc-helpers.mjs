// Harness of poc.e2e.test.mjs (P3.D1, #141): anvil with the real contract, the built console and phone pages on two
// origins, headless Chromium, a fake MetaMask announced through EIP-6963, and the steps a user takes on both pages.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import chromium from '@sparticuz/chromium';
import puppeteer from 'puppeteer-core';
import { Contract, JsonRpcProvider, getAddress } from 'ethers';
import { startLocalChain } from '../scripts/chain.mjs';
import { buildSite, serveSite, configFromLocal } from '../scripts/site.mjs';
import { buildMobile } from '../../mobile-poc/build.mjs';
import { policyFor } from '../src/flows.mjs';
import { summarize } from '../src/core.mjs';
import { decodeRequest } from '../src/transport.mjs';
import abi from '../src/abi.mjs';

export const PASSPHRASE = 'correct horse battery';   // public test value
export const PLAIN_HOST = 'phone.test';              // a name that is not localhost, mapped to 127.0.0.1
export const VAULT_KEY = 'two-factor-mobile-poc:vault';
export const ACTIONS = ['connect', 'refresh', 'enroll', 'send', 'rotate', 'disable', 'veto', 'execute'];
const WAIT = 60000;

/** Starts everything the tests share. `stop` releases whatever was started, also after a failed start. */
export async function startEnv() {
  const cleanups = [];
  const stop = async () => {
    for (const cleanup of cleanups.splice(0).reverse()) await cleanup();
  };
  try {
    const chain = await startLocalChain(0);
    cleanups.push(() => chain.stop());
    const provider = new JsonRpcProvider(chain.rpcUrl, chain.chainId, { staticNetwork: true, cacheTimeout: -1 });
    cleanups.push(() => provider.destroy());

    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'twofa-poc-e2e-'));
    cleanups.push(() => fs.rmSync(dir, { recursive: true, force: true }));
    const config = configFromLocal(chain);
    const serve = async (site) => {
      const server = await serveSite(site, 0);
      cleanups.push(() => new Promise((resolve) => { server.close(resolve); server.closeAllConnections(); }));
      return server.address().port;
    };
    const consolePort = await serve(buildSite(path.join(dir, 'console'), chain));
    const phonePort = await serve(buildMobile(path.join(dir, 'phone'), config));

    // Not used: --single-process (breaks a second browser context), and the two flags that switch off web security.
    const unwanted = ['--single-process', '--disable-web-security', '--allow-running-insecure-content'];
    const browser = await puppeteer.launch({
      executablePath: await chromium.executablePath(),
      args: [...chromium.args.filter((arg) => !unwanted.includes(arg)),
        `--host-resolver-rules=MAP ${PLAIN_HOST} 127.0.0.1`, '--no-proxy-server',
        '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
      headless: true,
    });
    cleanups.push(() => browser.close());

    return {
      chain, config, provider, browser, stop,
      token: new Contract(chain.token, abi, provider),
      consoleUrl: `http://localhost:${consolePort}/`,
      phoneUrl: `http://localhost:${phonePort}/`,
      plainPhoneUrl: `http://${PLAIN_HOST}:${phonePort}/`,
      contexts: [],
      pageErrors: [],
    };
  } catch (error) {
    await stop();
    throw error;
  }
}

/** A page in its own browser context, so it shares no storage with another. */
export async function newPage(env) {
  const context = await env.browser.createBrowserContext();
  env.contexts.push(context);
  const page = await context.newPage();
  page.on('pageerror', (error) => env.pageErrors.push(error.message));
  return page;
}

export async function closePages(env) {
  for (const context of env.contexts.splice(0)) await context.close();
}

export async function chainTime(env) {
  return (await env.provider.getBlock('latest')).timestamp;
}

export async function advanceTime(env, seconds) {
  await env.provider.send('evm_increaseTime', [seconds]);
  await env.provider.send('evm_mine', []);
}

export const until = (page, fn, ...args) => page.waitForFunction(fn, { timeout: WAIT, polling: 50 }, ...args);
export const text = (page, selector) => page.$eval(selector, (el) => el.textContent);
export const valueOf = (page, selector) => page.$eval(selector, (el) => el.value);
export const setValue = (page, selector, value) => page.$eval(selector, (el, v) => { el.value = v; }, value);
export const setText = (page, selector, value) => page.$eval(selector, (el, v) => { el.textContent = v; }, value);
export const shown = (page, selector) => page.$eval(selector, (el) => !el.hidden);
export const disabled = (page, id) => page.$eval(`#${id}`, (el) => el.disabled);
export const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
export const statusMatches = (page, pattern) =>
  until(page, (source) => new RegExp(source).test(document.getElementById('status').textContent), pattern.source);
export const screenIs = (page, id) =>
  until(page, (name) => [...document.querySelectorAll('section')].every((s) => s.hidden === (s.id !== name)), id);

// ---- the phone page ----

/** Sets the phone page's clock to the latest block's time: the wall clock is behind after a time jump. */
export async function setPhoneClock(env, page) {
  const now = await chainTime(env);
  await page.evaluate((ms) => { Date.now = () => ms; }, now * 1000);
}

/** A phone with a new key, on its home screen: { page, address }. */
export async function openPhone(env) {
  const page = await newPage(env);
  await page.goto(env.phoneUrl, { waitUntil: 'networkidle0' });
  return { page, address: await createKey(page) };
}

export async function createKey(page) {
  await screenIs(page, 'create');
  await setValue(page, '#new-passphrase', PASSPHRASE);
  await setValue(page, '#repeat-passphrase', PASSPHRASE);
  await page.click('#create-button');
  await screenIs(page, 'home');
  return getAddress(await valueOf(page, '#address'));
}

/** Pastes the request and waits for the approval screen. Returns the lines on it. */
export async function review(env, phone, requestText) {
  await phone.page.bringToFront();
  await setPhoneClock(env, phone.page);
  await setValue(phone.page, '#request', requestText);
  await phone.page.click('#paste-button');
  await screenIs(phone.page, 'approval');
  return phone.page.$$eval('#lines li', (items) => items.map((item) => item.textContent));
}

/** Taps Approve once it is enabled. Returns the response text and goes back to the home screen. */
export async function approve(phone) {
  await until(phone.page, () => !document.getElementById('approve').disabled);
  await phone.page.click('#approve');
  await screenIs(phone.page, 'respond');
  const response = await valueOf(phone.page, '#response');
  assert.match(response, /^twofa:sig:1:/);
  await phone.page.click('#done');
  await screenIs(phone.page, 'home');
  return response;
}

/** The lines the phone has to show for this request, computed by the core from the request's fields. */
export async function expectedLines(env, requestText) {
  const { request } = decodeRequest(requestText);
  const { chainId, token, tokenMeta } = env.config;
  return summarize(request, policyFor({ now: await chainTime(env), chainId, token, tokenMeta }));
}

// ---- the console page ----

/** Stand-in for MetaMask, in the page. It forwards to anvil and records what the page asked it to do. */
function fakeWallet({ rpcUrl, account, chainId, unknownChain, permitted }) {
  let id = 0;
  const rpc = async (method, params) => {
    const response = await fetch(rpcUrl, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }),
    });
    const body = await response.json();
    if (body.error) throw Object.assign(new Error(body.error.message), { code: body.error.code });
    return body.result;
  };
  const listeners = {};
  const wallet = {
    account,
    chainId,
    noCode: false,   // answer eth_getCode with '0x'
    lagMs: 0,        // after a send, `latest` stays the block from before it for this long
    lagUntil: 0,
    staleBlock: null,
    // As MetaMask (#147): an account may send only on a permitted chain. Connecting permits the chain the wallet is
    // on, switching to a chain it already knew permits that one too, and adding a chain does not.
    permitted: new Set(permitted),
    unknown: unknownChain,   // the site's chain is not in the wallet until the page adds it
    justAdded: false,
    asked: 0,            // every wallet_requestPermissions
    rejectNext: false,   // the user rejects the next one
    grantOnly: null,     // the next one that names no chain permits only this chain, and the wallet moves there (#151)
    ignoresNames: false, // it does not read the chain that a permission request names
    rejectSwitch: false, // the user rejects the next network prompt
    eventDelay: 200,     // ms from the answer to a switch to its chainChanged, as measured in MetaMask 13.61.1 (#137)
    chainEvents: 0,      // chainChanged events of switches that have arrived
    sent: [],        // every eth_sendTransaction
    switches: [],    // every wallet_switchEthereumChain
    emit(name, value) {
      for (const listener of [...(listeners[name] ?? [])]) listener(value);
    },
  };
  const provider = {
    async request({ method, params = [] }) {
      if (method === 'eth_requestAccounts' && !wallet.permitted.size) wallet.permitted.add(wallet.chainId);
      if (method === 'wallet_requestPermissions') {
        wallet.asked += 1;
        if (wallet.rejectNext) {
          wallet.rejectNext = false;
          throw Object.assign(new Error('User rejected the request.'), { code: 4001 });
        }
        const named = wallet.ignoresNames ? undefined
          : params[0]['endowment:permitted-chains']?.caveats.find((c) => c.type === 'restrictNetworkSwitching')?.value.map(Number);
        if (named) {
          wallet.permitted = new Set(named);
          return [{ parentCapability: 'eth_accounts' }, { parentCapability: 'endowment:permitted-chains' }];
        }
        if (wallet.grantOnly !== null) {
          wallet.chainId = wallet.grantOnly;
          wallet.permitted = new Set([wallet.grantOnly]);
          wallet.grantOnly = null;
          wallet.emit('chainChanged', '0x' + wallet.chainId.toString(16));
        }
        wallet.permitted.add(wallet.chainId);
        return [{ parentCapability: 'eth_accounts' }];
      }
      if (method === 'wallet_addEthereumChain') {
        wallet.unknown = false;
        wallet.justAdded = true;
        return null;
      }
      if (method === 'eth_requestAccounts' || method === 'eth_accounts') return [wallet.account];
      if (method === 'eth_chainId') return '0x' + wallet.chainId.toString(16);
      if (method === 'wallet_switchEthereumChain') {
        wallet.switches.push(params[0].chainId);
        if (wallet.rejectSwitch) {
          wallet.rejectSwitch = false;
          throw Object.assign(new Error('User rejected the request.'), { code: 4001 });
        }
        if (wallet.unknown) throw Object.assign(new Error('Unrecognized chain ID'), { code: 4902 });
        if (wallet.permitted.size && !wallet.justAdded) wallet.permitted.add(Number(params[0].chainId));
        wallet.chainId = Number(params[0].chainId);
        setTimeout(() => {
          wallet.emit('chainChanged', params[0].chainId);
          wallet.chainEvents += 1;
        }, wallet.eventDelay);
        return null;
      }
      if (method === 'eth_getCode' && wallet.noCode) return '0x';
      if (method === 'eth_getBlockByNumber' && params[0] === 'latest' && performance.now() < wallet.lagUntil) {
        return wallet.staleBlock;
      }
      if (method === 'eth_sendTransaction') {
        if (!wallet.permitted.has(wallet.chainId)) {
          throw Object.assign(new Error('The requested account and/or method has not been authorized by the user.'), { code: 4100 });
        }
        wallet.sent.push(params[0]);
        if (!wallet.lagMs) return rpc(method, params);
        wallet.staleBlock = await rpc('eth_getBlockByNumber', ['latest', false]);
        wallet.lagUntil = Infinity;
        const hash = await rpc(method, params);
        wallet.lagUntil = performance.now() + wallet.lagMs;
        return hash;
      }
      return rpc(method, params);
    },
    on(name, listener) { (listeners[name] ??= []).push(listener); },
    removeListener(name, listener) { listeners[name] = (listeners[name] ?? []).filter((l) => l !== listener); },
  };
  window.__wallet = wallet;
  const detail = { info: { uuid: 'fake-metamask', name: 'Fake MetaMask', icon: '', rdns: 'io.metamask' }, provider };
  const announce = () => window.dispatchEvent(new CustomEvent('eip6963:announceProvider', { detail }));
  window.addEventListener('eip6963:requestProvider', announce);
}

/** The console page with a fake wallet on `chainId`, not yet connected. */
export async function openConsole(env, { chainId = env.chain.chainId, unknownChain = false, permitted = [] } = {}) {
  const page = await newPage(env);
  await page.evaluateOnNewDocument(fakeWallet, { rpcUrl: env.chain.rpcUrl, account: env.chain.owner, chainId, unknownChain, permitted });
  await page.goto(env.consoleUrl, { waitUntil: 'networkidle0' });
  return page;
}

export async function connect(page) {
  await page.bringToFront();
  await page.click('#connect');
  await statusMatches(page, /^Connected\./);
}

export const sentCount = (page) => page.evaluate(() => window.__wallet.sent.length);

/** Clicks an action that needs the phone and returns the request text the console shows. */
export async function startRequest(page, id) {
  await page.bringToFront();
  await page.click(`#${id}`);
  await until(page, () => !document.getElementById('phone').hidden && document.getElementById('request-text').value !== '');
  return valueOf(page, '#request-text');
}

export async function submitResponse(page, response) {
  await page.bringToFront();
  await setValue(page, '#response', response);
  await page.click('#submit-response');
}

export const OUTCOME = /done\. Transaction|failed|not yet confirmed/;

/** Waits for the flow's outcome and requires it to be "<label> done". */
export async function expectDone(page, label) {
  await statusMatches(page, OUTCOME);
  assert.match(await text(page, '#status'), new RegExp(`^${label} done\\. Transaction 0x[0-9a-f]{64}$`));
}

/** One device-signed action through both pages. Checks the phone's lines and that one transaction went out. */
export async function signedAction(env, page, phone, id, label) {
  const before = await sentCount(page);
  const requestText = await startRequest(page, id);
  const lines = await review(env, phone, requestText);
  assert.deepEqual(lines, await expectedLines(env, requestText), `${label}: the lines on the phone`);
  await submitResponse(page, await approve(phone));
  await expectDone(page, label);
  assert.equal(await sentCount(page), before + 1, `${label}: exactly one transaction`);
}

/** A connected console that has enrolled `phone`'s key, with `guardian` if given. */
export async function enrolledConsole(env, phone, { guardian = '' } = {}) {
  const page = await openConsole(env);
  await connect(page);
  await setValue(page, '#device', phone.address);
  await setValue(page, '#guardian', guardian);
  await signedAction(env, page, phone, 'enroll', 'Enroll');
  return page;
}

export async function refreshState(page) {
  await page.bringToFront();
  await setText(page, '#status', '');   // an earlier "State refreshed." must not answer for this one
  await page.click('#refresh');
  await statusMatches(page, /^State refreshed\.$/);
}
