// Browser wiring for the console. Imports the flows and transport from vendor/console (a copy of src/).
import { selectMetaMask } from 'console/discovery.mjs';
import { enroll, secureTransfer, disable } from 'console/flows.mjs';
import { encodeRequest } from 'console/transport.mjs';
import QrCreator from 'qr-creator';
import { CONFIG } from './config.js';

const $ = (id) => document.getElementById(id);
let wallet = null, account = null;

function status(msg, bad = false) {
  $('status').textContent = msg;
  $('status').className = bad ? 'bad' : 'ok';
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** Shows the request (as a QR code and as text), then waits for the phone's response, pasted by the user. */
function askPhone(requestText, lines) {
  $('phone').hidden = false;
  $('lines').innerHTML = lines.map((l) => `<div>${esc(l)}</div>`).join('');
  $('request-text').value = requestText;
  QrCreator.render({ text: requestText, radius: 0, ecLevel: 'M', fill: '#000', background: '#fff', size: 260 }, $('qr'));
  status('Waiting for the phone response. Check the lines against the phone screen.');
  return new Promise((resolve, reject) => {
    const close = () => {
      $('phone').hidden = true;
      $('submit-response').onclick = null;
      $('cancel-phone').onclick = null;
    };
    $('submit-response').onclick = () => {
      const v = $('response').value.trim();
      close();
      resolve(v);
    };
    $('cancel-phone').onclick = () => {
      close();
      reject(new Error('cancelled on the console'));
    };
  });
}

/** The phone's device address is read from the field at the moment a flow starts. */
const device = {
  get address() { return $('device').value.trim(); },
  requestSignature: (text, lines) => askPhone(text, lines),
};

$('copy-request').onclick = () => navigator.clipboard?.writeText($('request-text').value);

$('connect').onclick = async () => {
  try {
    const sel = await selectMetaMask(window);
    wallet = sel.provider;
    [account] = await wallet.request({ method: 'eth_requestAccounts' });
    const chain = parseInt(await wallet.request({ method: 'eth_chainId' }), 16);
    if (chain !== CONFIG.chainId) await useChain(wallet);
    $('wallet').textContent = `${sel.info.name} · ${account} · chain ${CONFIG.chainId}`;
    status('Connected. Enter the phone device address, then start a flow.');
  } catch (e) {
    status(e.message, true);
  }
};

/** Switch to the deployment chain; if the wallet does not know it yet, add it (EIP-3085), then retry. */
async function useChain(w) {
  const hex = '0x' + CONFIG.chainId.toString(16);
  try {
    await w.request({ method: 'wallet_switchEthereumChain', params: [{ chainId: hex }] });
  } catch (e) {
    if (e.code !== 4902) throw e;
    await w.request({ method: 'wallet_addEthereumChain', params: [{
      chainId: hex, chainName: CONFIG.chainName || 'Local 2FA test chain',
      rpcUrls: [CONFIG.rpcUrl], nativeCurrency: { name: 'Ether', symbol: 'ETH', decimals: 18 },
    }] });
    await w.request({ method: 'wallet_switchEthereumChain', params: [{ chainId: hex }] });
  }
}

function base() {
  return { eip1193: wallet, chainId: CONFIG.chainId, token: CONFIG.token, tokenMeta: CONFIG.tokenMeta, account, device };
}

async function run(label, fn) {
  if (!wallet) return status('Connect a wallet first.', true);
  if (!device.address) return status('Enter the phone device address first.', true);
  try {
    status(`${label}: asking the phone to sign…`);
    const result = await fn();
    status(`${label} done. Transaction ${result.receipt.hash}`);
  } catch (e) {
    status(`${label} failed: ${e.message}`, true);
  } finally {
    $('phone').hidden = true;
  }
}

$('enroll').onclick = () => run('Enroll', () => enroll({
  ...base(),
  guardian: $('guardian').value.trim() || null,
  backup: $('backup').value.trim() || null,
  gas: CONFIG.gas,
}));

$('send').onclick = () => run('Send', () => {
  const amount = $('amount').value.trim();
  // Whole tokens with up to 18 decimals, converted exactly with BigInt (no floating point).
  const [whole, frac = ''] = amount.split('.');
  if (!/^\d+$/.test(whole) || !/^\d{0,18}$/.test(frac)) throw new Error('amount must be a number with at most 18 decimals');
  const units = BigInt(whole) * 10n ** 18n + BigInt((frac + '0'.repeat(18)).slice(0, 18));
  return secureTransfer({ ...base(), to: $('to').value.trim(), amount: units, gas: CONFIG.gas });
});

$('disable').onclick = () => run('Disable', () => disable({ ...base(), gas: CONFIG.gas }));
