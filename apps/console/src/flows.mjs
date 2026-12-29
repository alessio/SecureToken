// The user flows. Each device-signed one (enroll, secureTransfer, rotate, disable) follows the same path:
//   1. build the request from chain state (nonce, time) and the user's inputs
//   2. validate and render it (the core), and ask the device to sign it (QR round trip)
//   3. check the device's response on the console side: digest and signer must both match
//   4. check that the wallet is still on the same chain and account, and only then send the transaction
//   5. read the new state back; if that or the receipt cannot be read, throw UnconfirmedTransaction (contract.mjs)
// The recovery flows (cancelRecovery, executeRecovery) need no device: they check the pending recovery, then do step 4.
// `receiptTimeout` (ms, optional) is how long a flow waits for its transaction to be mined.
import { verifyTypedData, getAddress, Signature, ZeroAddress } from 'ethers';
import { digest, validateRequest, summarize, TYPES, DOMAIN_NAME } from './core.mjs';
import { encodeRequest, decodeResponse } from './transport.mjs';
import { reader, encode, accountState, latestBlock, call, readAfterSend, sendThroughWallet } from './contract.mjs';
import { checkWallet } from './session.mjs';

// Each window is 300 s under the device's MAX_VALIDITY (core.mjs), so a phone up to 300 s behind the chain still signs.
const ENROLL_WINDOW = 3300;
const TRANSFER_WINDOW = 600;

/** Chain time from the wallet's latest block. */
export async function chainNow(eip1193) {
  return (await latestBlock(eip1193)).time;
}

/** Policy the console uses to validate and render. It is the same allowlist the phone app holds. */
export function policyFor({ now, chainId, token, tokenMeta }) {
  return {
    now,
    chains: {
      [chainId]: {
        contracts: [getAddress(token)],
        tokens: { [getAddress(token)]: tokenMeta },
      },
    },
  };
}

/** Values in the form ethers' signTypedData/verifyTypedData expect (uints as bigints). */
function typedValue(primaryType, message) {
  const out = {};
  for (const f of TYPES[primaryType]) {
    out[f.name] = f.type === 'address' ? getAddress(message[f.name]) : BigInt(message[f.name]);
  }
  return out;
}

/**
 * Ask the device to sign and check the answer. Throws unless the digest matches what the console built
 * AND the recovered signer is the expected device. Returns the signature and the lines the user saw.
 */
export async function requestDeviceSignature({ policy, request, device }) {
  const v = validateRequest(request, policy);
  if (!v.ok) throw new Error(`invalid request: ${v.errors.join('; ')}`);
  const lines = summarize(request, policy);
  const expectedDigest = digest(request);

  const responseText = await device.requestSignature(encodeRequest({ request, expectedDevice: device.address }), lines);
  const { digest: gotDigest, signature } = decodeResponse(responseText);

  if (gotDigest.toLowerCase() !== expectedDigest.toLowerCase()) {
    throw new Error('device signed a different digest than the console built');
  }
  // ethers also reads 64-byte signatures and a last byte of 0 or 1. The token refuses both, and the user would pay for the revert.
  if (Signature.from(signature).serialized !== signature.toLowerCase()) {
    throw new Error('the response is not a 65-byte signature that ends in 1b or 1c');
  }
  const signer = verifyTypedData(
    { name: request.domain.name, version: request.domain.version, chainId: BigInt(request.domain.chainId),
      verifyingContract: getAddress(request.domain.verifyingContract) },
    { [request.primaryType]: TYPES[request.primaryType] },
    typedValue(request.primaryType, request.message),
    signature,
  );
  if (getAddress(signer) !== getAddress(device.address)) {
    throw new Error(`signature is from ${signer}, not the enrolled device ${device.address}`);
  }
  return { signature, lines, digest: expectedDigest };  // digest is 0x-hex
}

function domainOf({ chainId, token, tokenMeta }) {
  return { name: tokenMeta.name ?? DOMAIN_NAME, version: '1', chainId, verifyingContract: getAddress(token) };
}

/** When it is safe to send again after an unclear error. Names the number: the page can already show the new nonce by then. */
const nonceIsStill = (nonce) => `the nonce is still ${nonce}`;

/** Sends from `account`, after checking that the wallet still has the chain and the account the flow started with. */
async function send({ eip1193, chainId, token, account, gas, receiptTimeout }, data, unsentIf) {
  await checkWallet(eip1193, { chainId, account });
  return sendThroughWallet(eip1193, { from: account, to: token, data, gas, chainId, receiptTimeout, unsentIf });
}

/** One value of the token's state in the receipt's block, or in `blockNumber`. The wallet's `latest` can still be an older block. */
async function readBack({ eip1193, token }, receipt, name, account, blockNumber = receipt.blockNumber) {
  const block = '0x' + blockNumber.toString(16);
  const [value] = await readAfterSend(receipt.hash, () => call(eip1193, getAddress(token), name, [getAddress(account)], block));
  return value;
}

/** Enroll the account: wallet key submits, device signs the roles. */
export async function enroll({ eip1193, chainId, token, tokenMeta, account, device, guardian, backup, gas, receiptTimeout }) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + ENROLL_WINDOW;
  const request = {
    domain: domainOf({ chainId, token, tokenMeta }),
    primaryType: 'Enroll',
    message: {
      account: getAddress(account), authenticator: getAddress(device.address),
      guardian: guardian ? getAddress(guardian) : ZeroAddress, backup: backup ? getAddress(backup) : ZeroAddress,
      nonce: nonce.toString(), deadline: String(deadline),
    },
  };
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.enroll(device.address, request.message.guardian, request.message.backup, nonce, deadline, signature);
  const receipt = await send({ eip1193, chainId, token, account, gas, receiptTimeout }, data, nonceIsStill(nonce));
  const onChain = await readBack({ eip1193, token }, receipt, 'authenticatorOf', account);
  if (getAddress(onChain) !== getAddress(device.address)) throw new Error('enrollment did not take effect on chain');
  return { receipt, lines };
}

/** Send tokens from an enrolled account. The device signs the payload; the wallet key pays gas. */
export async function secureTransfer({ eip1193, chainId, token, tokenMeta, account, device, to, amount, gas, receiptTimeout }) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + TRANSFER_WINDOW;
  const request = {
    domain: domainOf({ chainId, token, tokenMeta }),
    primaryType: 'SecureTransfer',
    message: { from: getAddress(account), to: getAddress(to), amount: String(amount), nonce: nonce.toString(), deadline: String(deadline) },
  };
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.secureTransfer(getAddress(account), getAddress(to), amount, nonce, deadline, signature);
  const receipt = await send({ eip1193, chainId, token, account, gas, receiptTimeout }, data, nonceIsStill(nonce));
  // The block before, not the balance before the phone signed: someone else can pay the same recipient meanwhile.
  const before = await readBack({ eip1193, token }, receipt, 'balanceOf', to, receipt.blockNumber - 1);
  const after = await readBack({ eip1193, token }, receipt, 'balanceOf', to);
  const expected = getAddress(to) === getAddress(account) ? 0n : BigInt(amount);   // to oneself, nothing moves
  if (after - before !== expected) throw new Error('recipient balance did not change by the amount signed');
  return { receipt, lines };
}

/** The current device signs SetAuthenticator for `newAuthenticator`, and the wallet sends it. */
async function setAuthenticator({ eip1193, chainId, token, tokenMeta, account, device, gas, receiptTimeout }, newAuthenticator, failure) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + ENROLL_WINDOW;
  const request = {
    domain: domainOf({ chainId, token, tokenMeta }),
    primaryType: 'SetAuthenticator',
    message: { account: getAddress(account), newAuthenticator, nonce: nonce.toString(), deadline: String(deadline) },
  };
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.setAuthenticator(getAddress(account), newAuthenticator, nonce, deadline, signature);
  const receipt = await send({ eip1193, chainId, token, account, gas, receiptTimeout }, data, nonceIsStill(nonce));
  const onChain = await readBack({ eip1193, token }, receipt, 'authenticatorOf', account);
  if (onChain !== newAuthenticator) throw new Error(failure);
  return { receipt, lines };
}

/** Replace the device: the current device signs setAuthenticator(newDevice). */
export async function rotate({ newDevice, ...args }) {
  const next = getAddress(newDevice);
  if (next === ZeroAddress) throw new Error('the new device is the zero address: use disable to turn 2FA off');
  return setAuthenticator(args, next, 'the new device did not take effect on chain');
}

/** Disable 2FA: the device signs setAuthenticator(0). The account returns to Locked. */
export async function disable(args) {
  return setAuthenticator(args, ZeroAddress, 'disable did not take effect on chain');
}

const NONE_PENDING = 'no recovery is pending';
const utc = (seconds) => new Date(seconds * 1000).toISOString();

/** Why the wallet key cannot veto in this state (accountState), or null if it can. */
export function vetoProblem({ pending, vetoesLeft }) {
  if (!pending) return NONE_PENDING;
  return vetoesLeft > 0 ? null : 'no veto left for the wallet key: only the backup key can veto now';
}

/** Why a recovery cannot execute in this state (accountState), or null if it can. Time is block time. */
export function executeProblem({ pending, blockTime }) {
  if (!pending) return NONE_PENDING;
  return blockTime >= pending.executeAfter ? null
    : `the recovery cannot execute before ${utc(pending.executeAfter)} (the last block is at ${utc(blockTime)})`;
}

async function recoveryCall({ eip1193, chainId, token, account, gas, receiptTimeout }, problemOf, encodeCall) {
  const problem = problemOf(await accountState(eip1193, token, account));
  if (problem) throw new Error(problem);
  const receipt = await send({ eip1193, chainId, token, account, gas, receiptTimeout }, encodeCall(getAddress(account)),
    'the recovery is still pending');   // the nonce does not change here
  return { receipt };
}

/** Veto the pending recovery with the account's wallet key (R13: at most 3 per cycle). No device signature. */
export async function cancelRecovery(args) {
  return recoveryCall(args, vetoProblem, encode.cancelRecovery);
}

/**
 * Execute the pending recovery once its wait is over (R14). No device signature.
 * With `expectedDevice`, the device the user saw, it refuses if another one is pending now.
 */
export async function executeRecovery({ expectedDevice, ...args }) {
  const problemOf = (state) => {
    const problem = executeProblem(state);
    if (problem || expectedDevice === undefined) return problem;
    const [now, seen] = [getAddress(state.pending.newAuthenticator), getAddress(expectedDevice)];
    return now === seen ? null : `the pending device is now ${now}, not ${seen}: check it before you execute`;
  };
  return recoveryCall(args, problemOf, encode.executeRecovery);
}
