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

/** The number in a JSON-RPC quantity ('0x1f'), or null if it is not one or is too large to be exact. */
function quantity(value) {
  const number = typeof value === 'string' && /^0x[0-9a-f]+$/i.test(value) ? Number(value) : NaN;
  return Number.isSafeInteger(number) ? number : null;
}

/** The wallet's latest block: { tag (its number, as a block parameter), time (seconds) }. Throws if it cannot be decoded. */
export async function latestBlock(eip1193) {
  const block = await eip1193.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  const time = quantity(block?.timestamp);
  if (quantity(block?.number) === null || time === null) throw new Error('the wallet gave an unreadable block');
  return { tag: block.number, time };
}

/** eth_call of one view function at `block`, asked of the provider directly so that nothing is cached. */
export async function call(eip1193, to, name, args, block) {
  const data = iface.encodeFunctionData(name, args);
  const result = await eip1193.request({ method: 'eth_call', params: [{ to, data }, block] });
  return iface.decodeFunctionResult(name, result);
}

const roleOrNull = (address) => (address === ZeroAddress ? null : address);

/** An account's 2FA and recovery state. Every value is read at the same block. */
export async function accountState(eip1193, token, account) {
  const to = getAddress(token);
  const who = getAddress(account);
  const block = await latestBlock(eip1193);
  const read = (name) => call(eip1193, to, name, [who], block.tag);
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
    blockTime: block.time,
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

/** The transaction went out, but what became of it is not known. Neither a success nor a failure. */
export class UnconfirmedTransaction extends Error {
  constructor(hash) {
    super(`the transaction was sent, not yet confirmed: look up ${hash} before you send it again`);
    this.name = 'UnconfirmedTransaction';
    this.hash = hash;
  }
}

const REFUSED = [4001, 4100];       // EIP-1193: rejected by the user, not authorized. Nothing was sent
const POLL = 500;                  // ms between two reads after a send
const ANSWER_TIMEOUT = 2500;       // ms for the wallet to answer one read
const TRIES = 3;                   // reads in a row that may fail: 3 * 2.5 s + 2 * 0.5 s = 8.5 s at most
const RECEIPT_TIMEOUT = 5 * 60000; // ms to wait for a transaction to be mined
const CATCH_UP = 25000;            // ms to wait for the wallet's latest block: MetaMask asks for a new one every 20 s

const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/** The promise's result, or a rejection if it takes longer than ANSWER_TIMEOUT. */
async function answered(promise) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(reject, ANSWER_TIMEOUT, new Error('the wallet did not answer')); });
  try {
    return await Promise.race([promise, late]);
  } finally {
    clearTimeout(timer);
  }
}

/** The result of `read`, an async function, after the transaction `hash` went out. If it keeps failing, throws UnconfirmedTransaction within 10 s. */
export async function readAfterSend(hash, read) {
  for (let tries = 1; ; tries++) {
    try {
      return await answered(read());
    } catch {
      if (tries === TRIES) throw new UnconfirmedTransaction(hash);
    }
    await sleep(POLL);
  }
}

/** Waits until the wallet's latest block is `blockNumber` or a later one. Gives up after 25 s, or when a block cannot be read. */
export async function caughtUp(eip1193, blockNumber) {
  const end = Date.now() + CATCH_UP;
  while (Date.now() < end) {
    const latest = await answered(latestBlock(eip1193)).catch(() => null);
    if (latest === null || Number(latest.tag) >= blockNumber) return;
    await sleep(POLL);
  }
}

/** The receipt of `hash` as { hash, status, blockNumber }, or null if it is not mined yet. Throws if the answer cannot be decoded. */
async function readReceipt(eip1193, hash) {
  const raw = await eip1193.request({ method: 'eth_getTransactionReceipt', params: [hash] });
  if (raw === null) return null;
  const status = { '0x0': 0, '0x1': 1 }[raw?.status];
  const blockNumber = quantity(raw?.blockNumber);
  if (raw?.transactionHash?.toLowerCase() !== hash.toLowerCase() || status === undefined || blockNumber === null) {
    throw new Error('the wallet gave an unreadable receipt');
  }
  return { hash, status, blockNumber };
}

/**
 * Sends a transaction through the wallet and waits for the receipt: { hash, status, blockNumber }.
 * Names `chainId` in it, but a wallet may ignore that: MetaMask does not always refuse another chain.
 * Throws the wallet's own error if it refused, if it failed in another way an error
 * that says to send again only if `unsentIf` holds (MetaMask can list a transaction as failed although it went out, #137),
 * an error if the transaction reverted, and UnconfirmedTransaction if it is not mined after `receiptTimeout` ms or the receipt cannot be read.
 */
export async function sendThroughWallet(eip1193, { from, to, data, gas, chainId, receiptTimeout = RECEIPT_TIMEOUT, unsentIf = 'it is not on the chain' }) {
  const tx = { from, to, data, chainId: '0x' + BigInt(chainId).toString(16) };
  if (gas !== undefined) tx.gas = '0x' + BigInt(gas).toString(16);
  let hash;
  try {
    hash = await eip1193.request({ method: 'eth_sendTransaction', params: [tx] });
  } catch (error) {
    if (REFUSED.includes(error?.code)) throw error;
    const reason = String(error?.message ?? error).replace(/\.$/, '');
    throw new Error(`${reason}. The transaction may still go out, even if the wallet shows it as failed: `
      + `wait a minute, refresh the state, and send again only if ${unsentIf}`, { cause: error });
  }
  const end = Date.now() + receiptTimeout;
  for (;;) {
    const receipt = await readAfterSend(hash, () => readReceipt(eip1193, hash));
    if (receipt?.status === 1) return receipt;
    if (receipt) throw new Error(`transaction failed: ${hash}`);
    if (Date.now() >= end) throw new UnconfirmedTransaction(hash);
    await sleep(POLL);
  }
}
