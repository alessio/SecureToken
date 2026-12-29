// Browser wiring for the console. Imports the flows and transport from vendor/console (a copy of src/).
// Text reaches the page only through textContent and form values.
import { getAddress } from 'ethers';
import { selectMetaMask } from 'console/discovery.mjs';
import { enroll, secureTransfer, rotate, disable, cancelRecovery, executeRecovery, vetoProblem, executeProblem } from 'console/flows.mjs';
import { accountState, checkDeployment, caughtUp, UnconfirmedTransaction } from 'console/contract.mjs';
import { checkWallet, ensureChain, requestPermission, watchWallet, walletError, flowProblem, isUnauthorized } from 'console/session.mjs';
import { canScan, scanQr } from 'console/scan.mjs';
import { RESPONSE_PREFIX } from 'console/transport.mjs';
import QrCreator from 'qr-creator';
import { CONFIG } from './config.js';

const $ = (id) => document.getElementById(id);
const ACTIONS = ['connect', 'refresh', 'enroll', 'send', 'rotate', 'disable', 'veto', 'execute'];
const camera = { mediaDevices: navigator.mediaDevices, Detector: globalThis.BarcodeDetector };

// The connected wallet: { provider, name, account, changed (AbortController), stopWatching }, or null.
// It exists only after the deployment check has passed, and it is dropped on every wallet event.
let session = null;
let state = null;    // accountState of the session's account, or null
let busy = false;    // one connect, flow or refresh at a time
let askAgain = false;   // the wallet's permission for this page does not cover the site's chain (#147)

function status(msg, bad = false) {
  $('status').textContent = msg;
  $('status').className = bad ? 'bad' : 'ok';
}

const element = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
const utc = (seconds) => new Date(seconds * 1000).toISOString();

/** Draws the wallet line, the account's state and the buttons from session, state and busy. */
function render() {
  $('wallet').textContent = session ? `${session.name} · ${session.account} · chain ${CONFIG.chainId} (${CONFIG.chainName})` : 'not connected';
  const rows = state ? [
    ['Status', state.status],
    ['Device', state.authenticator ?? 'none'],
    ['Guardian', state.guardian ?? 'none'],
    ['Backup', state.backup ?? 'none'],
    ['Nonce', String(state.nonce)],
    ['Vetoes left', String(state.vetoesLeft)],
    ['Pending device', state.pending ? `${state.pending.newAuthenticator}, can execute from ${utc(state.pending.executeAfter)}` : 'none'],
    ['Last block', utc(state.blockTime)],
  ] : [];
  $('state').replaceChildren(...rows.flatMap(([name, value]) => [element('dt', name), element('dd', value)]));
  $('state').hidden = !state;

  for (const id of ACTIONS) $(id).disabled = busy;
  const veto = state && vetoProblem(state);
  const execute = state && executeProblem(state);
  if (!state || veto) $('veto').disabled = true;
  if (!state || execute) $('execute').disabled = true;
  $('recovery-note').textContent = [...new Set([veto, execute])].filter(Boolean).join('; ');
}

/** Reads the account's state. Returns the text of a failed read, which leaves no old state on the page. */
async function refresh() {
  const current = session;
  if (!current) return null;
  let next = null, problem = null;
  try {
    next = await accountState(current.provider, CONFIG.token, current.account);
  } catch (e) {
    problem = `Cannot read the account state: ${walletError(e)}`;
  }
  if (session !== current) return null;   // the wallet changed meanwhile
  state = next;
  return problem;
}

/** Runs one action with every button disabled. It returns the status to show, as [text, bad], or nothing to leave it. */
async function exclusive(action) {
  if (busy) return;
  busy = true;
  render();
  const outcome = await action();
  busy = false;
  render();
  if (outcome) status(...outcome);
}

/** Drops the wallet and cancels a phone request that is waiting for it. */
function forget(reason) {
  const old = session;
  session = null;
  state = null;
  old?.stopWatching();
  old?.changed.abort(new Error(reason));
  render();
}

function onWalletEvent({ kind, chainId }) {
  if (kind === 'chain' && chainId === CONFIG.chainId) return;   // connect()'s own switch: MetaMask reports it late (#137)
  const reason = `the wallet changed its ${kind === 'chain' ? 'chain' : 'account'}: connect again`;
  forget(reason);
  status(reason, true);
}

async function connect() {
  forget('connecting again');
  try {
    const { provider, info } = await selectMetaMask(window);
    // The chain first: MetaMask authorizes no account on a chain that was added after the account was shared (#147).
    // A page that was already connected needs the permission asked for again.
    if (await ensureChain(provider, CONFIG)) askAgain = true;
    if (askAgain) {
      await requestPermission(provider, CONFIG);
      // A wallet that ignores the named chain can have moved to another one: go back (#151).
      askAgain = await ensureChain(provider, CONFIG);
    }
    const [first] = await provider.request({ method: 'eth_requestAccounts' });
    if (!first) throw new Error('the wallet shared no account');
    const account = getAddress(first);
    await checkDeployment(provider, CONFIG);
    // Watch first, then check: a change during the steps above is found by the check, a later one by the watch.
    const stopWatching = watchWallet(provider, onWalletEvent);
    session = { provider, name: info.name, account, changed: new AbortController(), stopWatching };
    const { signal } = session.changed;
    await checkWallet(provider, { chainId: CONFIG.chainId, account });
    const problem = await refresh();
    signal.throwIfAborted();
    return problem ? [problem, true] : ['Connected. Enter the phone device address, then start a flow.'];
  } catch (e) {
    forget('not connected');
    return [walletError(e), true];
  }
}

/** Shows the request (as a QR code and as text), then waits for the phone's response, pasted or scanned. */
function askPhone(requestText, lines, changed) {
  changed.throwIfAborted();
  $('lines').replaceChildren(...lines.map((line) => element('div', line)));
  $('request-text').value = requestText;
  $('response').value = '';
  // The largest request is about 690 characters: a low error correction and a large code keep it readable by a phone.
  QrCreator.render({ text: requestText, radius: 0, ecLevel: 'L', quiet: 4, fill: '#000', background: '#fff', size: 420 }, $('qr'));
  $('phone').hidden = false;
  status('Waiting for the phone response. Check the lines against the phone screen.');
  return new Promise((resolve, reject) => {
    let scan = null;   // AbortController of the running scan
    const close = () => {
      scan?.abort(new Error('closed'));
      changed.removeEventListener('abort', onChanged);
      $('phone').hidden = true;
      for (const id of ['submit-response', 'scan-response', 'cancel-phone']) $(id).onclick = null;
    };
    const answer = (text) => {
      close();
      status('Checking the response. Then confirm the transaction in the wallet.');
      resolve(text);
    };
    const cancel = (error) => {
      close();
      reject(error);
    };
    const onChanged = () => cancel(changed.reason);
    changed.addEventListener('abort', onChanged);
    $('submit-response').onclick = () => answer($('response').value.trim());
    $('cancel-phone').onclick = () => cancel(new Error('cancelled on the console'));
    $('scan-response').onclick = async () => {
      if (scan) return;
      scan = new AbortController();
      const { signal } = scan;
      $('camera').hidden = false;
      try {
        answer(await scanQr({ video: $('camera'), prefix: RESPONSE_PREFIX, signal, ...camera }));
      } catch (e) {
        if (!signal.aborted) status(`Cannot scan: ${walletError(e)}. Paste the response instead.`, true);
      } finally {
        scan = null;
        $('camera').hidden = true;
      }
    };
  });
}

/** Runs one flow. `needsDevice` flows get the phone's address as it is when they start. */
function run(label, needsDevice, flow) {
  if (!session) return status('Connect a wallet first.', true);
  const address = $('device').value.trim();
  if (needsDevice && !address) return status('Enter the phone device address first.', true);
  const { provider, account, changed } = session;
  const args = { eip1193: provider, chainId: CONFIG.chainId, token: CONFIG.token, account, gas: CONFIG.gas };
  if (needsDevice) {
    args.tokenMeta = CONFIG.tokenMeta;
    args.device = { address, requestSignature: (text, lines) => askPhone(text, lines, changed.signal) };
  }
  return exclusive(async () => {
    let outcome;
    try {
      status(needsDevice ? `${label}: asking the phone to sign…` : `${label}: confirm the transaction in the wallet…`);
      const { receipt } = await flow(args);
      status(`${label} mined. Transaction ${receipt.hash}. Waiting for the wallet to see the new block…`);
      await caughtUp(provider, receipt.blockNumber);   // before that, the page would show the old state and the next flow would sign it
      outcome = [`${label} done. Transaction ${receipt.hash}`];
    } catch (e) {
      if (isUnauthorized(e)) askAgain = true;
      outcome = [flowProblem(label, e), true];
      if (e instanceof UnconfirmedTransaction) status(...outcome);   // now: a wallet that does not answer also holds up the refresh
    }
    const problem = await refresh();
    return problem ? [`${outcome[0]}. ${problem}`, true] : outcome;
  });
}

/** Whole tokens with up to 18 decimals, converted exactly with BigInt (no floating point). */
function parseAmount(text) {
  const [whole, frac = '', ...rest] = text.split('.');
  if (rest.length || !/^\d+$/.test(whole) || !/^\d{0,18}$/.test(frac)) throw new Error('amount must be a number with at most 18 decimals');
  return BigInt(whole) * 10n ** 18n + BigInt(frac.padEnd(18, '0'));
}

const field = (id) => $(id).value.trim();

$('copy-request').onclick = () => navigator.clipboard?.writeText($('request-text').value);
$('connect').onclick = () => exclusive(connect);
$('refresh').onclick = () => {
  if (!session) return status('Connect a wallet first.', true);
  return exclusive(async () => {
    const problem = await refresh();
    if (problem) return [problem, true];
    return session ? ['State refreshed.'] : undefined;   // dropped meanwhile: the wallet event has set the status
  });
};

$('enroll').onclick = () => run('Enroll', true, (args) => enroll({ ...args, guardian: field('guardian') || null, backup: field('backup') || null }));
$('send').onclick = () => run('Send', true, async (args) => secureTransfer({ ...args, to: field('to'), amount: parseAmount(field('amount')) }));
$('rotate').onclick = () => run('Rotate', true, (args) => rotate({ ...args, newDevice: field('new-device') }));
$('disable').onclick = () => run('Disable', true, disable);
$('veto').onclick = () => run('Veto', false, cancelRecovery);
$('execute').onclick = () => run('Execute', false, (args) => executeRecovery({ ...args, expectedDevice: state.pending.newAuthenticator }));

render();
if (await canScan({ isSecureContext, ...camera })) {
  $('scan-response').hidden = false;
  $('scan-note').hidden = true;
}
