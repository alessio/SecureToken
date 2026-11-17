// TEST WALLET. Not MetaMask. Announces itself through EIP-6963 with the MetaMask identifier (io.metamask)
// so the console's MetaMask selection runs unchanged, and forwards every call to a local JSON-RPC node.
// It uses that node's unlocked accounts, so it can send transactions. Use only on a local test chain.
import { CONFIG } from './config.js';

const provider = {
  async request({ method, params = [] }) {
    // The owner (the account that holds the supply) is the connected account.
    if (method === 'eth_requestAccounts') return [CONFIG.owner];
    const res = await fetch(CONFIG.rpcUrl, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: Date.now(), method, params }),
    });
    const body = await res.json();
    if (body.error) {
      const err = new Error(body.error.message);
      err.code = body.error.code;
      throw err;
    }
    return body.result;
  },
};

const info = { uuid: '4f6a1d2e-test-wallet', name: 'TEST WALLET (not MetaMask)', icon: '', rdns: 'io.metamask' };
const announce = () => window.dispatchEvent(new CustomEvent('eip6963:announceProvider', { detail: { info, provider } }));
window.addEventListener('eip6963:requestProvider', announce);
announce();
