// Contract calls for the console. Reads go through the wallet's EIP-1193 provider; writes are encoded
// here and sent by the wallet (eth_sendTransaction), so the wallet key signs them.
import { Interface, BrowserProvider, Contract, getAddress } from 'ethers';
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
};

/** Sends a transaction through the wallet and waits for the receipt. Returns the receipt. */
export async function sendThroughWallet(eip1193, { from, to, data, gas }) {
  const tx = { from, to, data };
  if (gas !== undefined) tx.gas = '0x' + BigInt(gas).toString(16);
  const hash = await eip1193.request({ method: 'eth_sendTransaction', params: [tx] });
  const receipt = await new BrowserProvider(eip1193).waitForTransaction(hash);
  if (!receipt || receipt.status !== 1) throw new Error(`transaction failed: ${hash}`);
  return receipt;
}
