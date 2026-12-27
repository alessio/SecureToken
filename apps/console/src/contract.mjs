// Contract calls for the console. Reads go through the wallet's EIP-1193 provider; writes are encoded
// here and sent by the wallet (eth_sendTransaction), so the wallet key signs them.
import { Interface, BrowserProvider, Contract, getAddress, ZeroAddress } from 'ethers';
import abi from './abi.mjs';

export const iface = new Interface(abi);

export function reader(eip1193, address) {
  const runner = new BrowserProvider(eip1193);
  return new Contract(getAddress(address), abi, runner);
}

export const encode = {
  enroll: (a, g, b, nonce, deadline, sig) => iface.encodeFunctionData('enroll', [a, g, b, nonce, deadline, sig]),
  secureTransfer: (from, to, amount, nonce, deadline, sig) =>
    iface.encodeFunctionData('secureTransfer', [from, to, amount, nonce, deadline, sig]),
  setAuthenticator: (account, newAuth, nonce, deadline, sig) =>
    iface.encodeFunctionData('setAuthenticator', [account, newAuth, nonce, deadline, sig]),
  cancelRecovery: (account) => iface.encodeFunctionData('cancelRecovery', [account]),
  executeRecovery: (account) => iface.encodeFunctionData('executeRecovery', [account]),
};

const MAX_WALLET_VETOES = 3;   // the contract's MAX_WALLET_VETOES

/** eth_call of one view function at `block`, asked of the provider directly so that nothing is cached. */
async function call(eip1193, to, name, args, block) {
  const data = iface.encodeFunctionData(name, args);
  const result = await eip1193.request({ method: 'eth_call', params: [{ to, data }, block] });
  return iface.decodeFunctionResult(name, result);
}

const roleOrNull = (address) => (address === ZeroAddress ? null : address);

/** An account's 2FA and recovery state. Every value is read at the same block. */
export async function accountState(eip1193, token, account) {
  const to = getAddress(token);
  const who = getAddress(account);
  const block = await eip1193.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  const read = (name) => call(eip1193, to, name, [who], block.number);
  const [[auth], [guardian], [backup], [nonce], [balance], [vetoes], recovery] = await Promise.all(
    ['authenticatorOf', 'guardianOf', 'backupOf', 'nonces', 'balanceOf', 'vetoCount', 'pendingRecovery'].map(read));
  const [newAuthenticator, executeAfter] = recovery;
  const authenticator = roleOrNull(auth);
  const pending = newAuthenticator === ZeroAddress ? null : { newAuthenticator, executeAfter: Number(executeAfter) };
  const vetoCount = Number(vetoes);
  return {
    status: !authenticator ? 'Locked' : pending ? 'Recovering' : 'Enrolled',
    authenticator, guardian: roleOrNull(guardian), backup: roleOrNull(backup),
    nonce, balance,
    vetoCount, vetoesLeft: MAX_WALLET_VETOES - vetoCount,
    pending,
    blockTime: Number(block.timestamp),
  };
}

/** Throws unless the wallet is on the config's chain and the config's token is there under its pinned domain. */
export async function checkDeployment(eip1193, config) {
  const token = getAddress(config.token);
  const chainId = Number(await eip1193.request({ method: 'eth_chainId' }));
  if (chainId !== config.chainId) throw new Error(`wrong chain: the wallet is on ${chainId}, not ${config.chainId}`);
  const code = await eip1193.request({ method: 'eth_getCode', params: [token, 'latest'] });
  if (code === '0x') throw new Error(`no code at the token address ${token}`);
  const domain = await call(eip1193, token, 'eip712Domain', [], 'latest');
  // By position: fields, name, version, chainId, verifyingContract, salt, extensions.
  const [, name, version, domainChain, contract] = domain;
  if (name !== config.tokenMeta.name) throw new Error(`the token's domain name is not ${config.tokenMeta.name}`);
  if (version !== '1') throw new Error('the token\'s domain version is not 1');
  if (domainChain !== BigInt(config.chainId)) throw new Error(`the token's domain chain id is not ${config.chainId}`);
  if (getAddress(contract) !== token) throw new Error('the token\'s domain address is not the token address');
}

/** Sends a transaction through the wallet and waits for the receipt. Returns the receipt. */
export async function sendThroughWallet(eip1193, { from, to, data, gas }) {
  const tx = { from, to, data };
  if (gas !== undefined) tx.gas = '0x' + BigInt(gas).toString(16);
  const hash = await eip1193.request({ method: 'eth_sendTransaction', params: [tx] });
  const receipt = await new BrowserProvider(eip1193).waitForTransaction(hash);
  if (!receipt || receipt.status !== 1) throw new Error(`transaction failed: ${hash}`);
  return receipt;
}
