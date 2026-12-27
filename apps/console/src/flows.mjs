// The three user flows. Each one follows the same path:
//   1. build the request from chain state (nonce, time) and the user's inputs
//   2. validate and render it (the core), and ask the device to sign it (QR round trip)
//   3. check the device's response on the console side: digest and signer must both match
//   4. only then send the wallet transaction that carries the signature
import { verifyTypedData, getAddress, ZeroAddress, BrowserProvider } from 'ethers';
import { digest, validateRequest, summarize, TYPES } from './core.mjs';
import { encodeRequest, decodeResponse } from './transport.mjs';
import { reader, encode, sendThroughWallet } from './contract.mjs';

// Each window is 300 s under the device's MAX_VALIDITY (core.mjs), so a phone whose clock is behind the chain still signs.
const ENROLL_WINDOW = 3300;
const TRANSFER_WINDOW = 600;

/** Chain time from the wallet's latest block. */
export async function chainNow(eip1193) {
  const block = await eip1193.request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
  return parseInt(block.timestamp, 16);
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

function domainOf({ chainId, token }) {
  return { name: 'TwoFactorToken', version: '1', chainId, verifyingContract: getAddress(token) };
}

/** Enroll the account: wallet key submits, device signs the roles. */
export async function enroll({ eip1193, chainId, token, tokenMeta, account, device, guardian, backup, gas }) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + ENROLL_WINDOW;
  const request = {
    domain: domainOf({ chainId, token }),
    primaryType: 'Enroll',
    message: {
      account: getAddress(account), authenticator: getAddress(device.address),
      guardian: guardian ? getAddress(guardian) : ZeroAddress, backup: backup ? getAddress(backup) : ZeroAddress,
      nonce: nonce.toString(), deadline: String(deadline),
    },
  };
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.enroll(device.address, request.message.guardian, request.message.backup, nonce, deadline, signature);
  const receipt = await sendThroughWallet(eip1193, { from: account, to: token, data, gas });
  const onChain = await reader(eip1193, token).authenticatorOf(getAddress(account));
  if (getAddress(onChain) !== getAddress(device.address)) throw new Error('enrollment did not take effect on chain');
  return { receipt, lines };
}

/** Send tokens from an enrolled account. The device signs the payload; the wallet key pays gas. */
export async function secureTransfer({ eip1193, chainId, token, tokenMeta, account, device, to, amount, gas }) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + TRANSFER_WINDOW;
  const request = {
    domain: domainOf({ chainId, token }),
    primaryType: 'SecureTransfer',
    message: { from: getAddress(account), to: getAddress(to), amount: String(amount), nonce: nonce.toString(), deadline: String(deadline) },
  };
  const before = await reader(eip1193, token).balanceOf(getAddress(to));
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.secureTransfer(getAddress(account), getAddress(to), amount, nonce, deadline, signature);
  const receipt = await sendThroughWallet(eip1193, { from: account, to: token, data, gas });
  const after = await reader(eip1193, token).balanceOf(getAddress(to));
  if (after - before !== BigInt(amount)) throw new Error('recipient balance did not change by the amount signed');
  return { receipt, lines };
}

/** Disable 2FA: the device signs setAuthenticator(0). The account returns to Locked. */
export async function disable({ eip1193, chainId, token, tokenMeta, account, device, gas }) {
  const now = await chainNow(eip1193);
  const policy = policyFor({ now, chainId, token, tokenMeta });
  const nonce = await reader(eip1193, token).nonces(getAddress(account));
  const deadline = now + ENROLL_WINDOW;
  const request = {
    domain: domainOf({ chainId, token }),
    primaryType: 'SetAuthenticator',
    message: { account: getAddress(account), newAuthenticator: ZeroAddress, nonce: nonce.toString(), deadline: String(deadline) },
  };
  const { signature, lines } = await requestDeviceSignature({ policy, request, device });
  const data = encode.setAuthenticator(getAddress(account), ZeroAddress, nonce, deadline, signature);
  const receipt = await sendThroughWallet(eip1193, { from: account, to: token, data, gas });
  const onChain = await reader(eip1193, token).authenticatorOf(getAddress(account));
  if (onChain !== ZeroAddress) throw new Error('disable did not take effect on chain');
  return { receipt, lines };
}
