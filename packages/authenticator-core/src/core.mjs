// Reference signing core for the TwoFactorToken device key (factor 2).
// Mirrors the contract's typed data exactly. Native apps must reproduce the outputs in vectors/.
import { TypedDataEncoder, SigningKey, isAddress, getAddress, formatUnits, computeAddress, N } from 'ethers';

export const DOMAIN_NAME = 'TwoFactorToken';
export const DOMAIN_VERSION = '1';

// Field order and types must match the contract's *_TYPEHASH strings.
export const TYPES = {
  Enroll: [
    { name: 'account', type: 'address' }, { name: 'authenticator', type: 'address' },
    { name: 'guardian', type: 'address' }, { name: 'backup', type: 'address' },
    { name: 'nonce', type: 'uint256' }, { name: 'deadline', type: 'uint256' },
  ],
  SecureTransfer: [
    { name: 'from', type: 'address' }, { name: 'to', type: 'address' },
    { name: 'amount', type: 'uint256' }, { name: 'nonce', type: 'uint256' },
    { name: 'deadline', type: 'uint256' },
  ],
  SetAuthenticator: [
    { name: 'account', type: 'address' }, { name: 'newAuthenticator', type: 'address' },
    { name: 'nonce', type: 'uint256' }, { name: 'deadline', type: 'uint256' },
  ],
  SetGuardian: [
    { name: 'account', type: 'address' }, { name: 'newGuardian', type: 'address' },
    { name: 'nonce', type: 'uint256' }, { name: 'deadline', type: 'uint256' },
  ],
  SetBackup: [
    { name: 'account', type: 'address' }, { name: 'newBackup', type: 'address' },
    { name: 'nonce', type: 'uint256' }, { name: 'deadline', type: 'uint256' },
  ],
};

// Maximum time a request may stay valid, in seconds. Transfers are shortest.
export const MAX_VALIDITY = { Enroll: 3600, SecureTransfer: 900, SetAuthenticator: 3600, SetGuardian: 3600, SetBackup: 3600 };

const UINT256_MAX = (1n << 256n) - 1n;
const ZERO_ADDR = '0x0000000000000000000000000000000000000000';  // addresses are strings, not BigInts

/** A request value for an error message. An object is never converted: its own toString could throw. */
function show(value) {
  return value !== null && typeof value === 'object' ? '(not a string or number)' : String(value);
}

/** Only a string names a type: an array such as ['Enroll'] would otherwise coerce to a known key. */
function isPrimaryType(value) {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(TYPES, value);
}

function toUint(value) {
  if (typeof value === 'bigint') return value;
  if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) return BigInt(value);
  if (typeof value === 'string' && /^(0|[1-9][0-9]*)$/.test(value)) return BigInt(value);
  return null;
}

/** Parse and type-check a message for a known primaryType. Returns { errors, value }. */
export function parseMessage(primaryType, message) {
  const errors = [];
  if (!isPrimaryType(primaryType)) return { errors: ['unknown primaryType'], value: null };
  if (!message || typeof message !== 'object') return { errors: ['missing message'], value: null };
  const expected = TYPES[primaryType].map((f) => f.name).sort().join(',');
  const got = Object.keys(message).sort().join(',');
  if (got !== expected) errors.push(`message fields must be exactly ${expected} (got ${got})`);
  const value = {};
  for (const f of TYPES[primaryType]) {
    const v = message[f.name];
    if (f.type === 'address') {
      if (!isAddress(v)) errors.push(`${f.name} is not an address`);
      else value[f.name] = getAddress(v);
    } else {
      const n = toUint(v);
      if (n === null || n > UINT256_MAX) errors.push(`${f.name} must be a non-negative integer below 2^256`);
      else value[f.name] = n;
    }
  }
  return { errors, value };
}

/**
 * Validate a signing request against the policy. Returns { ok, errors, value }.
 * request: { domain: {name, version, chainId, verifyingContract}, primaryType, message }
 * policy:  { now (seconds), chains: { [chainId]: { contracts: [addr], tokens: { [addr]: {name?, symbol, decimals} } } } }
 * A token's `name` is its EIP-712 domain name. It comes only from the policy, and defaults to DOMAIN_NAME.
 * Returns errors for any JSON value in `request`; it never throws on one.
 */
export function validateRequest(request, policy) {
  const errors = [];
  const fail = (m) => errors.push(m);
  if (!request || typeof request !== 'object') return { ok: false, errors: ['request is not an object'] };

  const { domain, primaryType, message } = request;
  if (!isPrimaryType(primaryType)) fail(`unknown primaryType: ${show(primaryType)}`);

  // Domain: exact field set, pinned name and version, chain and contract on the allowlist.
  if (!domain || typeof domain !== 'object') fail('missing domain');
  else {
    const keys = Object.keys(domain).sort().join(',');
    if (keys !== 'chainId,name,verifyingContract,version') fail(`domain fields must be exactly name, version, chainId, verifyingContract (got ${keys})`);
    const chainId = toUint(domain.chainId);
    const chain = chainId !== null ? policy.chains[chainId.toString()] : undefined;
    const listed = chain && isAddress(domain.verifyingContract) ? tokenKeys(chain, domain.verifyingContract) : [];
    const name = (listed.length > 0 ? chain.tokens[listed[0]]?.name : undefined) ?? DOMAIN_NAME;
    if (listed.length > 1) fail('the policy lists this token more than once');
    else if (domain.name !== name) fail(`domain.name must be ${name}`);
    if (domain.version !== DOMAIN_VERSION) fail(`domain.version must be ${DOMAIN_VERSION}`);
    if (!chain) fail(`chainId ${show(domain.chainId)} is not on the allowlist`);
    else if (!isAddress(domain.verifyingContract) || !chain.contracts.map((a) => a.toLowerCase()).includes(domain.verifyingContract.toLowerCase())) {
      fail('verifyingContract is not on the allowlist for this chain');
    }
  }

  // Message: exact field set and types for the declared type.
  const parsed = parseMessage(primaryType, message);
  errors.push(...parsed.errors);
  const value = parsed.value;

  // Time window: the deadline must be in the future and no further away than the type's maximum.
  if (value && value.deadline !== undefined) {
    const now = BigInt(policy.now);
    if (value.deadline <= now) fail('deadline has passed');
    else if (value.deadline > now + BigInt(MAX_VALIDITY[primaryType])) fail(`deadline is more than ${MAX_VALIDITY[primaryType]} seconds away for ${primaryType}`);
  }

  return { ok: errors.length === 0, errors, value };
}

/** The policy's keys for a token, compared case-insensitively. A valid policy has at most one. */
function tokenKeys(chain, address) {
  const want = address.toLowerCase();
  return Object.keys(chain.tokens ?? {}).filter((k) => k.toLowerCase() === want);
}

/** Token metadata lookup. Keys are compared case-insensitively. Returns undefined if the token is not listed. */
export function tokenFor(chain, address) {
  const [key] = tokenKeys(chain, address);
  return key === undefined ? undefined : chain.tokens[key];
}

/**
 * Human-readable lines computed from the validated fields (never from text supplied with the request).
 */
export function summarize(request, policy) {
  const { ok, errors, value } = validateRequest(request, policy);
  if (!ok) throw new Error(`cannot summarize an invalid request: ${errors.join('; ')}`);
  const chain = policy.chains[BigInt(request.domain.chainId).toString()];
  const lines = [];
  switch (request.primaryType) {
    case 'SecureTransfer': {
      const token = tokenFor(chain, request.domain.verifyingContract);
      if (token) lines.push(`Send ${formatUnits(value.amount, token.decimals)} ${token.symbol}`);
      else lines.push(`Send ${value.amount} base units of an unlisted token (${getAddress(request.domain.verifyingContract)})`);
      lines.push(`From ${value.from}`);
      lines.push(`To ${value.to}`);
      lines.push(`Nonce ${value.nonce}, expires at ${new Date(Number(value.deadline) * 1000).toISOString()}`);
      break;
    }
    case 'Enroll':
      lines.push(`Enroll account ${value.account}`);
      lines.push(`Device ${value.authenticator}`);
      lines.push(`Guardian ${value.guardian === ZERO_ADDR ? 'none' : value.guardian}`);
      lines.push(`Backup ${value.backup === ZERO_ADDR ? 'none' : value.backup}`);
      break;
    case 'SetAuthenticator':
      lines.push(`Change device for ${value.account}`);
      lines.push(`New device ${value.newAuthenticator === ZERO_ADDR ? 'none (disables 2FA, account becomes Locked)' : value.newAuthenticator}`);
      break;
    case 'SetGuardian':
      lines.push(`Change guardian for ${value.account}`);
      lines.push(`New guardian ${value.newGuardian === ZERO_ADDR ? 'none' : value.newGuardian}`);
      break;
    case 'SetBackup':
      lines.push(`Change backup for ${value.account}`);
      lines.push(`New backup ${value.newBackup === ZERO_ADDR ? 'none' : value.newBackup}`);
      break;
  }
  return lines;
}

/**
 * EIP-712 digest. Equals the contract's _hashTypedDataV4(structHash) for the same fields.
 * It hashes request.domain.name, so callers validate the request against their policy first.
 */
export function digest(request) {
  const { errors, value } = parseMessage(request.primaryType, request.message);
  if (errors.length) throw new Error(`cannot hash an invalid message: ${errors.join('; ')}`);
  return TypedDataEncoder.hash(
    { name: request.domain.name, version: DOMAIN_VERSION, chainId: BigInt(request.domain.chainId), verifyingContract: getAddress(request.domain.verifyingContract) },
    { [request.primaryType]: TYPES[request.primaryType] },
    value,
  );
}

/**
 * The signing key for `privateKey`, or an error that does not quote it. ethers' own errors can hold the whole key,
 * so it never sees a malformed one.
 */
function signingKey(privateKey) {
  if (typeof privateKey !== 'string' || !/^0x[0-9a-fA-F]{64}$/.test(privateKey)) {
    throw new Error('private key must be 0x and 64 hex digits');
  }
  const scalar = BigInt(privateKey);
  if (scalar === 0n || scalar >= N) throw new Error('private key is out of range');
  return new SigningKey(privateKey);
}

/**
 * Validate, render, and sign. The caller must have shown `lines` to the user and received approval
 * (biometric check in the app) before calling sign. `privateKey` is 0x and 64 hex digits: any other value throws.
 */
export function signRequest(request, policy, privateKey) {
  const check = validateRequest(request, policy);
  if (!check.ok) return { ok: false, errors: check.errors };
  const lines = summarize(request, policy);
  const d = digest(request);
  const sig = signingKey(privateKey).sign(d);
  return { ok: true, lines, digest: d, signature: sig.serialized };
}

/** Address of a device key (the value enrolled as the authenticator). */
export function deviceAddress(privateKey) {
  return computeAddress(signingKey(privateKey));
}
