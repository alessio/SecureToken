// P3.D1 (#141): the real console page and the real phone page (apps/mobile-poc) in headless Chromium, on anvil with
// the real contract. Each test fails when a guard of either page is removed. The chain is reset after every test.
// Needs anvil on PATH and apps/console/web/vendor (npm run web:build). Research code, not audited, testnet only.
import { test, before, after, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { getAddress, ZeroAddress } from 'ethers';
import {
  ACTIONS, OUTCOME, VAULT_KEY, startEnv, closePages, newPage, chainTime, advanceTime, until, text, valueOf, setValue,
  setText, shown, disabled, sleep, statusMatches, screenIs, setPhoneClock, openPhone, createKey, review, approve, openConsole,
  connect, sentCount, startRequest, submitResponse, expectDone, signedAction, enrolledConsole, refreshState,
} from './poc-helpers.mjs';

const RECIPIENT = '0x00000000000000000000000000000000000000B0';
const AMOUNT = 25n * 10n ** 17n;   // 2.5 tokens
const LIMIT = { timeout: 120000 };

let env, snapshot, guardian;

before(async () => {
  env = await startEnv();
  guardian = env.chain.accounts[2];
}, LIMIT);
after(async () => { await env?.stop(); });
beforeEach(async () => { snapshot = await env.provider.send('evm_snapshot', []); });
afterEach(async () => {
  await closePages(env);
  await env.provider.send('evm_revert', [snapshot]);
  assert.deepEqual(env.pageErrors.splice(0), [], 'no page threw');
});

const authenticatorOf = async () => getAddress(await env.token.authenticatorOf(env.chain.owner));

/** The guardian proposes `device`. Returns the pending recovery's executeAfter. */
async function propose(device) {
  const signer = await env.provider.getSigner(guardian);
  await (await env.token.connect(signer).proposeRecovery(env.chain.owner, device)).wait();
  return Number((await env.token.pendingRecovery(env.chain.owner)).executeAfter);
}

/** Clicks a button that needs only the wallet, and waits until it is done. */
async function walletAction(page, id, label) {
  await page.bringToFront();
  const sent = await sentCount(page);
  await setText(page, '#status', '');
  await page.click(`#${id}`);
  await expectDone(page, label);
  assert.equal(await sentCount(page), sent + 1, `${label}: exactly one transaction`);
}

test('phone and console: enroll, send and rotate to a second phone', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await openConsole(env);
  await connect(page);
  await setValue(page, '#device', phone.address);
  await setValue(page, '#guardian', guardian);
  await signedAction(env, page, phone, 'enroll', 'Enroll');
  assert.equal(await authenticatorOf(), phone.address);
  assert.equal(getAddress(await env.token.guardianOf(env.chain.owner)), guardian);

  await setValue(page, '#to', RECIPIENT);
  await setValue(page, '#amount', '2.5');
  await signedAction(env, page, phone, 'send', 'Send');
  assert.equal(await env.token.balanceOf(RECIPIENT), AMOUNT);

  const second = await openPhone(env);
  assert.notEqual(second.address, phone.address);
  await setValue(page, '#new-device', second.address);
  await signedAction(env, page, phone, 'rotate', 'Rotate');
  assert.equal(await authenticatorOf(), second.address);
});

test('phone and console: a rejection gives no response, a cancel sends nothing', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await openConsole(env);
  await connect(page);
  await setValue(page, '#device', phone.address);
  const requestText = await startRequest(page, 'enroll');
  await review(env, phone, requestText);
  await phone.page.click('#reject');
  await screenIs(phone.page, 'home');
  assert.equal(await text(phone.page, '#status'), 'Rejected. No response was made.');
  assert.equal(await valueOf(phone.page, '#response'), '');

  await page.bringToFront();
  await page.click('#cancel-phone');
  await statusMatches(page, /^Enroll failed: cancelled on the console$/);
  assert.equal(await shown(page, '#phone'), false);
  assert.equal(await sentCount(page), 0);
  assert.equal(await authenticatorOf(), ZeroAddress);
});

test('phone: a second quick tap approves nothing', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await openConsole(env);
  await connect(page);
  await setValue(page, '#device', phone.address);
  const requestText = await startRequest(page, 'enroll');

  await phone.page.bringToFront();
  await setPhoneClock(env, phone.page);
  await setValue(phone.page, '#request', requestText);
  // Two taps on "Review request", then two on Approve: as soon as the approval is on screen, and 0.8 s later.
  // The page has already set its 1 s timer then, so the second tap comes first, however slow the machine is.
  const wasDisabled = await phone.page.evaluate(() => new Promise((resolve) => {
    const approval = document.getElementById('approval');
    const button = document.getElementById('approve');
    const tap = () => {
      const { disabled } = button;
      button.click();
      return disabled;
    };
    new MutationObserver((_, observer) => {
      if (approval.hidden) return;
      observer.disconnect();
      // A microtask later, so that the page has finished setting up the screen.
      queueMicrotask(() => {
        const first = tap();
        setTimeout(() => resolve([first, tap()]), 800);
      });
    }).observe(approval, { attributes: true, attributeFilter: ['hidden'] });
    document.getElementById('paste-button').click();
    document.getElementById('paste-button').click();
  }));
  assert.deepEqual(wasDisabled, [true, true], 'Approve is disabled when the approval appears, and 0.8 s later');
  await sleep(500);
  await screenIs(phone.page, 'approval');
  assert.equal(await valueOf(phone.page, '#response'), '');

  await approve(phone);   // a later tap makes the response
});

test('phone: a key deleted during an unlock never reaches the home screen', LIMIT, async () => {
  const phone = await openPhone(env);
  await phone.page.click('#lock');
  await screenIs(phone.page, 'unlock');
  await setValue(phone.page, '#passphrase', 'correct horse battery');
  await phone.page.evaluate(() => {
    const decrypt = crypto.subtle.decrypt.bind(crypto.subtle);
    crypto.subtle.decrypt = async (...args) => {
      const plain = await decrypt(...args);
      window.__decrypted = true;
      return plain;
    };
    window.confirm = () => true;
    document.getElementById('unlock-button').click();
    document.querySelector('#unlock .wipe').click();
  });
  await until(phone.page, () => window.__decrypted === true);
  await sleep(300);   // the unlock finishes after the decryption
  await screenIs(phone.page, 'create');
  assert.equal(await phone.page.evaluate((key) => localStorage.getItem(key), VAULT_KEY), null);
});

test('phone: no request and no policy violation from load to a signed response', LIMIT, async () => {
  const page = await openConsole(env);
  await connect(page);

  const phonePage = await newPage(env);
  await phonePage.evaluateOnNewDocument(() => {
    window.__violations = [];
    document.addEventListener('securitypolicyviolation', (e) => window.__violations.push(`${e.violatedDirective} ${e.blockedURI}`));
  });
  await phonePage.goto(env.phoneUrl, { waitUntil: 'networkidle0' });
  await screenIs(phonePage, 'create');
  const requests = [];
  phonePage.on('request', (request) => requests.push(request.url()));
  const phone = { page: phonePage, address: await createKey(phonePage) };

  await setValue(page, '#device', phone.address);
  const requestText = await startRequest(page, 'enroll');
  await review(env, phone, requestText);
  await approve(phone);
  await sleep(500);
  assert.deepEqual(requests, []);
  assert.deepEqual(await phonePage.evaluate(() => window.__violations), []);
});

test('phone: over plain HTTP on another name it does nothing', LIMIT, async () => {
  const page = await newPage(env);
  await page.goto(env.plainPhoneUrl, { waitUntil: 'networkidle0' });
  assert.equal(await page.evaluate(() => window.isSecureContext), false);
  await screenIs(page, 'unavailable');
  assert.match(await text(page, '#status'), /needs HTTPS or localhost/);
  assert.equal(await page.evaluate(() => localStorage.length), 0);
});

test('console: a wallet that shows no code at the token address is not connected', LIMIT, async () => {
  const page = await openConsole(env);
  await page.evaluate(() => { window.__wallet.noCode = true; });
  await page.click('#connect');
  await statusMatches(page, /no code at the token address/);
  assert.equal(await text(page, '#wallet'), 'not connected');
  await setValue(page, '#device', env.chain.accounts[3]);
  await page.click('#enroll');
  assert.equal(await text(page, '#status'), 'Connect a wallet first.');
  await sleep(500);
  assert.equal(await shown(page, '#phone'), false);
  assert.equal(await sentCount(page), 0);
});

test('console: a wallet on another chain is asked to switch once', LIMIT, async () => {
  const page = await openConsole(env, { chainId: 1 });
  await connect(page);
  assert.deepEqual(await page.evaluate(() => window.__wallet.switches), ['0x539']);
  assert.match(await text(page, '#wallet'), new RegExp(`${env.chain.owner} · chain ${env.chain.chainId}`));
});

test('console: after adding its chain to the wallet, one Connect is enough to send', LIMIT, async () => {
  const phone = await openPhone(env);
  // A first visit, and a page the wallet had already connected on another chain (#147).
  for (const permitted of [[], [1]]) {
    const snapshot = await env.provider.send('evm_snapshot', []);
    const page = await openConsole(env, { chainId: 1, unknownChain: true, permitted });
    await connect(page);
    await setValue(page, '#device', phone.address);
    await signedAction(env, page, phone, 'enroll', 'Enroll');
    await env.provider.send('evm_revert', [snapshot]);
  }
});

test('console: a send the wallet has not authorized is allowed after connecting again', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await openConsole(env, { permitted: [1] });   // connected on another chain, and now on the site's
  await connect(page);
  await setValue(page, '#device', phone.address);
  await review(env, phone, await startRequest(page, 'enroll'));
  await submitResponse(page, await approve(phone));
  await statusMatches(page, /^Enroll failed: .*not authorized.*Connect wallet again/);
  await connect(page);
  await signedAction(env, page, phone, 'enroll', 'Enroll');
});

/** An open console whose last send the wallet refused with code 4100. Its next Connect asks for the permission again. */
async function refusedConsole(phone) {
  const page = await openConsole(env, { permitted: [1] });
  await connect(page);
  await setValue(page, '#device', phone.address);
  await review(env, phone, await startRequest(page, 'enroll'));
  await submitResponse(page, await approve(phone));
  await statusMatches(page, /^Enroll failed: .*not authorized/);
  await page.evaluate(() => { window.__wallet.grantOnly = 1; });   // MetaMask itself is on chain 1
  return page;
}

test('console: the new permission names its chain, so the wallet stays there', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await refusedConsole(phone);
  await connect(page);
  assert.deepEqual(await page.evaluate(() => window.__wallet.switches), [], 'no network prompt');
  await signedAction(env, page, phone, 'enroll', 'Enroll');
});

test('console: a new permission that leaves out its chain still ends on its chain', LIMIT, async () => {
  const phone = await openPhone(env);
  for (const reject of [false, true]) {   // the user rejects the network prompt that follows, or not
    const before = await env.provider.send('evm_snapshot', []);
    const page = await refusedConsole(phone);
    await page.evaluate((rejectSwitch) => { Object.assign(window.__wallet, { ignoresNames: true, rejectSwitch }); }, reject);
    if (reject) {
      await page.click('#connect');
      await statusMatches(page, /^rejected in the wallet/);
      assert.equal(await text(page, '#wallet'), 'not connected');
    }
    await page.click('#connect');
    await statusMatches(page, /^(Connected\.|.*chain)/);
    assert.match(await text(page, '#status'), /^Connected\./);
    await signedAction(env, page, phone, 'enroll', 'Enroll');
    await env.provider.send('evm_revert', [before]);
  }
});

test('console: a late event for its own switch does not drop the wallet', LIMIT, async () => {
  const page = await openConsole(env, { chainId: 1 });
  await page.evaluate(() => { window.__wallet.eventDelay = 1500; });
  await connect(page);
  assert.equal(await page.evaluate(() => window.__wallet.chainEvents), 0, 'connected before the event');
  await until(page, () => window.__wallet.chainEvents === 1);
  assert.match(await text(page, '#status'), /^Connected\./);
  assert.match(await text(page, '#wallet'), new RegExp(env.chain.owner));
});

test('console: a rejected permission is asked for again, and a granted one is not', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await openConsole(env, { chainId: 1, unknownChain: true, permitted: [1] });
  await page.evaluate(() => { window.__wallet.rejectNext = true; });
  await page.click('#connect');
  await statusMatches(page, /^rejected in the wallet/);
  await connect(page);   // the chain is in the wallet now, so only the remembered question can ask again
  await setValue(page, '#device', phone.address);
  await signedAction(env, page, phone, 'enroll', 'Enroll');
  await page.evaluate(() => { document.getElementById('status').textContent = ''; });
  await connect(page);
  assert.equal(await page.evaluate(() => window.__wallet.asked), 2);
});

test('console: an account or chain change closes the phone request and drops the wallet', LIMIT, async () => {
  const phone = await openPhone(env);
  const events = [
    { name: 'accountsChanged', change: { account: env.chain.accounts[3] }, value: [env.chain.accounts[3]], reason: /changed its account/ },
    { name: 'chainChanged', change: { chainId: 1 }, value: '0x1', reason: /changed its chain/ },
  ];
  for (const { name, change, value, reason } of events) {
    const page = await openConsole(env);
    await connect(page);
    await setValue(page, '#device', phone.address);
    const requestText = await startRequest(page, 'enroll');
    await review(env, phone, requestText);
    const response = await approve(phone);

    await page.bringToFront();
    await page.evaluate((patch, event, detail) => {
      Object.assign(window.__wallet, patch);
      window.__wallet.emit(event, detail);
    }, change, name, value);
    await statusMatches(page, reason);
    assert.equal(await shown(page, '#phone'), false, `${name}: the request is closed`);
    assert.equal(await text(page, '#wallet'), 'not connected', `${name}: the wallet is dropped`);
    // A response that arrives now goes nowhere.
    await page.evaluate((signed) => {
      document.getElementById('response').value = signed;
      document.getElementById('submit-response').click();
    }, response);
    await sleep(500);
    assert.equal(await sentCount(page), 0, `${name}: nothing is sent`);
    assert.equal(await authenticatorOf(), ZeroAddress);
  }
});

test('console: one action at a time, and done only when the wallet shows the block', LIMIT, async () => {
  const phone = await openPhone(env);
  const page = await enrolledConsole(env, phone, { guardian });
  // A recovery past its wait, so that every button is enabled when nothing is running.
  const executeAfter = await propose(env.chain.accounts[3]);
  await advanceTime(env, executeAfter - await chainTime(env) + 1);
  await refreshState(page);
  for (const id of ACTIONS) assert.equal(await disabled(page, id), false, `${id} is enabled before the send`);

  await setValue(page, '#to', RECIPIENT);
  await setValue(page, '#amount', '2.5');
  const sent = await sentCount(page);
  const requestText = await startRequest(page, 'send');
  const lines = await text(page, '#lines');
  for (const id of ACTIONS) assert.equal(await disabled(page, id), true, `${id} is disabled while the phone is asked`);
  await page.click('#disable');
  // Even a click that gets through the disabled button starts nothing.
  await page.evaluate(() => {
    const button = document.getElementById('disable');
    button.disabled = false;
    button.click();
    button.disabled = true;
  });
  await sleep(500);
  assert.equal(await valueOf(page, '#request-text'), requestText);
  assert.equal(await text(page, '#lines'), lines);

  await review(env, phone, requestText);
  const response = await approve(phone);
  await page.evaluate(() => {
    window.__wallet.lagMs = 2000;
    const status = document.getElementById('status');
    new MutationObserver(() => {
      if (/^Send done/.test(status.textContent)) window.__doneAt ??= performance.now();
    }).observe(status, { childList: true });
  });
  await submitResponse(page, response);
  await statusMatches(page, /Send mined\..*Waiting for the wallet|Send done|failed/);
  assert.match(await text(page, '#status'), /^Send mined\./, 'not done while the wallet shows an old block');
  for (const id of ACTIONS) assert.equal(await disabled(page, id), true, `${id} stays disabled after the send`);
  await statusMatches(page, OUTCOME);
  await expectDone(page, 'Send');
  const [doneAt, lagUntil] = await page.evaluate(() => [window.__doneAt, window.__wallet.lagUntil]);
  assert.ok(doneAt >= lagUntil, `done at ${doneAt}, the wallet caught up at ${lagUntil}`);
  assert.equal(await sentCount(page), sent + 1);
  assert.equal(await env.token.balanceOf(RECIPIENT), AMOUNT);
});

test('console: veto, then execute a second recovery, and the new phone signs a send', LIMIT, async () => {
  const phone = await openPhone(env);
  const second = await openPhone(env);
  const page = await enrolledConsole(env, phone, { guardian });
  await refreshState(page);
  assert.equal(await disabled(page, 'veto'), true, 'nothing pending: no veto');
  assert.equal(await disabled(page, 'execute'), true, 'nothing pending: no execute');

  const first = await propose(second.address);
  const firstWait = first - await chainTime(env);
  await refreshState(page);
  assert.equal(await disabled(page, 'veto'), false);
  assert.equal(await disabled(page, 'execute'), true);
  await walletAction(page, 'veto', 'Veto');
  assert.equal((await env.token.pendingRecovery(env.chain.owner)).newAuthenticator, ZeroAddress);

  const executeAfter = await propose(second.address);
  const secondWait = executeAfter - await chainTime(env);
  assert.equal(secondWait, 2 * firstWait, 'the wait doubles after a veto');
  await advanceTime(env, secondWait + 1);
  await refreshState(page);
  assert.equal(await disabled(page, 'execute'), false);
  await walletAction(page, 'execute', 'Execute');
  assert.equal(await authenticatorOf(), second.address);

  await setValue(page, '#device', second.address);
  await setValue(page, '#to', RECIPIENT);
  await setValue(page, '#amount', '2.5');
  await signedAction(env, page, second, 'send', 'Send');
  assert.equal(await env.token.balanceOf(RECIPIENT), AMOUNT);
});

test('console: Execute does not install a device that the page has not shown', LIMIT, async () => {
  const phone = await openPhone(env);
  const [shownDevice, laterDevice] = [env.chain.accounts[3], env.chain.accounts[0]];
  const page = await enrolledConsole(env, phone, { guardian });
  await advanceTime(env, await propose(shownDevice) - await chainTime(env) + 1);
  await refreshState(page);
  assert.equal(await disabled(page, 'execute'), false);

  // Elsewhere, the owner vetoes it and the guardian proposes another device. The page stays open without a refresh.
  const owner = await env.provider.getSigner(env.chain.owner);
  await (await env.token.connect(owner).cancelRecovery(env.chain.owner)).wait();
  await advanceTime(env, await propose(laterDevice) - await chainTime(env) + 1);
  const sent = await sentCount(page);
  await page.click('#execute');
  await statusMatches(page, OUTCOME);
  assert.match(await text(page, '#status'), new RegExp(`^Execute failed: the pending device is now ${getAddress(laterDevice)}, not ${getAddress(shownDevice)}`));
  assert.equal(await sentCount(page), sent);
  assert.equal(await authenticatorOf(), phone.address);
  assert.match(await text(page, '#state'), new RegExp(getAddress(laterDevice)), 'the page now shows it');
});
