// The console's session with the wallet: which chain it is on, what changed in it, and what its errors mean.
import { UnconfirmedTransaction } from './contract.mjs';

const USER_REJECTED = 4001;     // EIP-1193
const UNAUTHORIZED = 4100;      // EIP-1193
const UNKNOWN_CHAIN = 4902;     // EIP-3085; some MetaMask versions nest it in data.originalError
const LOCAL_CHAIN_IDS = [1337, 31337];

const isUnknownChain = (error) => error?.code === UNKNOWN_CHAIN || error?.data?.originalError?.code === UNKNOWN_CHAIN;

/** Throws unless the wallet is on `chainId` and, when `account` is given, still shares that account. */
export async function checkWallet(provider, { chainId, account }) {
  const current = Number(await provider.request({ method: 'eth_chainId' }));
  if (current !== chainId) throw new Error(`the wallet is on chain ${current}, not ${chainId}`);
  if (account === undefined) return;
  const accounts = await provider.request({ method: 'eth_accounts' });
  if (!accounts.some((a) => a.toLowerCase() === account.toLowerCase())) {
    throw new Error(`the wallet no longer shares the account ${account}`);
  }
}

/** True when the wallet refused because the page may not use the account here. */
export const isUnauthorized = (error) => error?.code === UNAUTHORIZED;

/** Puts the wallet on the config's chain, adding the chain first if the config has an RPC URL for it. Throws if it is
 * not there afterwards. Returns true when it added the chain. */
export async function ensureChain(provider, { chainId, chainName, rpcUrl }) {
  const hex = '0x' + chainId.toString(16);
  const switchChain = () => provider.request({ method: 'wallet_switchEthereumChain', params: [{ chainId: hex }] });
  if (Number(await provider.request({ method: 'eth_chainId' })) === chainId) return false;
  let added = false;
  try {
    await switchChain();
  } catch (error) {
    if (!isUnknownChain(error)) throw error;
    if (rpcUrl === null) throw new Error(`enable ${chainName} in MetaMask (show test networks), then connect again`);
    await provider.request({ method: 'wallet_addEthereumChain', params: [{
      chainId: hex, chainName, rpcUrls: [rpcUrl], nativeCurrency: { name: 'Ether', symbol: 'ETH', decimals: 18 },
    }] });
    added = true;
    await switchChain();
  }
  await checkWallet(provider, { chainId });
  return added;
}

/** Asks the user to let this page use an account on `chainId`. Naming the chain matters: without it, MetaMask can leave
 * it out of the permission and move to another network (#137). A wallet that ignores the name still can. */
export async function requestPermission(provider, { chainId }) {
  const chains = { caveats: [{ type: 'restrictNetworkSwitching', value: ['0x' + chainId.toString(16)] }] };
  await provider.request({ method: 'wallet_requestPermissions', params: [{ eth_accounts: {}, 'endowment:permitted-chains': chains }] });
}

/** Calls onChange({ kind: 'accounts' }) or onChange({ kind: 'chain', chainId }) on each wallet event. Returns a function that stops it. */
export function watchWallet(provider, onChange) {
  if (typeof provider.on !== 'function') return () => {};   // the test wallet has no events
  const onAccounts = () => onChange({ kind: 'accounts' });
  const onChain = (chainId) => onChange({ kind: 'chain', chainId: Number(chainId) });
  provider.on('accountsChanged', onAccounts);
  provider.on('chainChanged', onChain);
  return () => {
    provider.removeListener('accountsChanged', onAccounts);
    provider.removeListener('chainChanged', onChain);
  };
}

/** The text to show for an error from the wallet or a flow. */
export function walletError(error) {
  if (error?.code === USER_REJECTED) return 'rejected in the wallet';
  if (isUnauthorized(error)) return 'the wallet has not authorized this account on this network: click Connect wallet again';
  return error?.message || (typeof error === 'string' && error) || 'unknown error';
}

/** The text to show when the flow `label` threw. A transaction that went out unconfirmed is not called a failure. */
export function flowProblem(label, error) {
  return error instanceof UnconfirmedTransaction ? `${label}: ${error.message}` : `${label} failed: ${walletError(error)}`;
}

/** The test wallet loads only when the page asks for it with ?testwallet=1, and only on a local chain. */
export function usesTestWallet(search, chainId) {
  return new URLSearchParams(search).get('testwallet') === '1' && LOCAL_CHAIN_IDS.includes(chainId);
}
