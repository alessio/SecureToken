// Test harness: a local chain with the real contract, a stand-in for MetaMask (EIP-1193 over anvil's
// unlocked accounts), and a phone stand-in that runs the reference device handler with a test key.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import solc from 'solc';
import testChain from '../../../tools/test-chain/index.cjs';
const { startAnvil } = testChain;
import { ContractFactory, getAddress, BrowserProvider } from 'ethers';
import { deviceAddress } from '../src/core.mjs';
import { handleRequest } from '../src/device-app.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
export const DEVICE_KEY = '0x' + '22'.repeat(32);   // public test key, never for real value
export const TOKEN_META = { symbol: 'T2F', decimals: 18 };
export const CHAIN_ID = 1337;

export function compileToken() {
  const src = fs.readFileSync(path.join(here, '..', '..', '..', 'contracts', 'src', 'TwoFactorToken.sol'), 'utf8');
  const out = JSON.parse(solc.compile(JSON.stringify({
    language: 'Solidity',
    sources: { 'TwoFactorToken.sol': { content: src } },
    settings: { outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } },
  }), { import: (p) => ({ contents: fs.readFileSync(path.join(here, '..', '..', '..', 'node_modules', p), 'utf8') }) }));
  const errs = (out.errors || []).filter((e) => e.severity === 'error');
  if (errs.length) throw new Error(errs.map((e) => e.formattedMessage).join('\n'));
  return out.contracts['TwoFactorToken.sol'].TwoFactorToken;
}

/** Stand-in for MetaMask: an EIP-1193 provider over anvil. Only the methods the console uses. */
export function mockMetaMask(chain) {
  const accounts = chain.accounts;
  return {
    async request({ method, params = [] }) {
      if (method === 'eth_requestAccounts' || method === 'eth_accounts') return [chain.owner];
      if (method === 'eth_chainId') return '0x' + CHAIN_ID.toString(16);
      return chain.provider.request({ method, params });
    },
  };
}

const wallClock = () => Math.floor(Date.now() / 1000);

/**
 * Stand-in for the phone: runs the reference handler, approves everything, uses DEVICE_KEY.
 * `now` returns seconds, and may be async. Pass chain time, `() => chainNow(wallet)`, unless the clock is under test.
 */
export function phoneFor(policy, { approve = async () => true, privateKey = DEVICE_KEY, now = wallClock } = {}) {
  return {
    address: deviceAddress(privateKey),
    async requestSignature(requestText) {
      // The phone reads its clock for each request, as a real device does. It never uses a time captured earlier.
      const phoneNow = await now();
      return handleRequest(requestText, { privateKey, policy: { ...policy, now: phoneNow }, approve });
    },
  };
}

/** `name` is the token's ERC-20 name, which is also its EIP-712 domain name. */
export async function startChain({ name = 'TwoFactorToken' } = {}) {
  const provider = await startAnvil({ chainId: CHAIN_ID, hardfork: 'shanghai', accounts: 6, balance: 1000 });
  const runner = new BrowserProvider({ request: (a) => provider.request(a) });
  const accounts = (await provider.request({ method: 'eth_accounts', params: [] })).map(getAddress);
  const art = compileToken();
  const factory = new ContractFactory(art.abi, '0x' + art.evm.bytecode.object, await runner.getSigner(accounts[1]));
  const token = await factory.deploy(name, 'T2F', 10n ** 24n, 2 * 86400, { gasLimit: 8000000n });
  await token.waitForDeployment();
  return { provider, accounts, owner: accounts[1], token: getAddress(await token.getAddress()), close: () => provider.stop() };
}
