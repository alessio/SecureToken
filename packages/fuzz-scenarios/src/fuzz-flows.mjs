// Seeded fault-injection fuzzer for the console's flows, on a local anvil chain (P3.C2).
//
// Each case puts the account in the state a flow needs, then runs the flow with one fault in the wallet or
// the phone, or with none. The fault says how many transactions may go out and what the chain must hold
// afterwards. The call, its fields and the resulting state are worked out here from the token's rules
// (docs/secure-erc20-README.md) and its typehashes, not with the console's code, so a bug there is not copied.
//
//   node src/fuzz-flows.mjs run <seed> <iters>    prints one JSON object; exit 0 ok, 1 failure, 2 usage
//
// Every random choice comes from mulberry32(seed). Block times follow the clock, so deadlines and signatures
// differ between replays, but no choice or verdict depends on them. The device keys are throwaways made from the seed.
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';
import { Interface, SigningKey, TypedDataEncoder, ZeroAddress, computeAddress, formatUnits, getAddress, recoverAddress } from 'ethers';
import * as consoleFlows from 'two-factor-token-console/src/flows.mjs';
import { startChain, phoneFor, CHAIN_ID } from 'two-factor-token-console/test/helpers.mjs';

// ---------------------------------------------------------------- the rules

const TOKEN = new Interface([
  'function enroll(address authenticator, address guardian, address backup, uint256 nonce, uint256 deadline, bytes signature)',
  'function secureTransfer(address from, address to, uint256 amount, uint256 nonce, uint256 deadline, bytes signature)',
  'function setAuthenticator(address account, address newAuthenticator, uint256 nonce, uint256 deadline, bytes signature)',
  'function cancelRecovery(address account)',
  'function executeRecovery(address account)',
  'function proposeRecovery(address account, address newAuthenticator)',
  'function authenticatorOf(address) view returns (address)',
  'function guardianOf(address) view returns (address)',
  'function backupOf(address) view returns (address)',
  'function nonces(address) view returns (uint256)',
  'function vetoCount(address) view returns (uint8)',
  'function balanceOf(address) view returns (uint256)',
  'function pendingRecovery(address) view returns (address newAuthenticator, uint64 executeAfter)',
]);
const fieldsOf = (text) => text.split(', ').map((field) => { const [type, name] = field.split(' '); return { name, type }; });
const TYPES = {
  Enroll: fieldsOf('address account, address authenticator, address guardian, address backup, uint256 nonce, uint256 deadline'),
  SecureTransfer: fieldsOf('address from, address to, uint256 amount, uint256 nonce, uint256 deadline'),
  SetAuthenticator: fieldsOf('address account, address newAuthenticator, uint256 nonce, uint256 deadline'),
};
const MAX_VALIDITY = { Enroll: 3600, SecureTransfer: 900, SetAuthenticator: 3600 };
const CURVE_ORDER = 0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141n;

/** The flows, and the contract function each must call. One with a `type` asks the phone to sign that type. */
const FLOWS = {
  enroll: { call: 'enroll', type: 'Enroll' },
  secureTransfer: { call: 'secureTransfer', type: 'SecureTransfer' },
  rotate: { call: 'setAuthenticator', type: 'SetAuthenticator' },
  disable: { call: 'setAuthenticator', type: 'SetAuthenticator' },
  cancelRecovery: { call: 'cancelRecovery' },
  executeRecovery: { call: 'executeRecovery' },
};
const FLOW_NAMES = Object.keys(FLOWS);

// What a case must lead to: transactions sent, transactions mined, whether the flow reports success, and
// whether the state is the one before the flow or the one the flow asks for.
const SUCCESS = { sent: 1, mined: 1, succeeds: true, changes: true };
const REFUSED = { sent: 0, mined: 0, succeeds: false, changes: false };

const TIMEOUT = () => new Promise((_, reject) => { setTimeout(reject, 50, new Error('the request timed out')); });
const FAILS = (r) => { throw Object.assign(new Error('the node did not answer'), r.pick([{ code: -32603 }, { code: -32005 }, {}])); };
/** Undecodable answers to each read. A null receipt is not one: it means "not mined yet". */
const JUNK = {
  eth_getBlockByNumber: [null, '0x', {}, { timestamp: null }, { timestamp: 'soon' }],
  eth_call: ['0x', '0x01', `0x${'0'.repeat(62)}`, 'not hex', null, {}],
  eth_getTransactionReceipt: ['0x', 'not a receipt', 7],
};
const UNDECODABLE = (r, method) => r.turn(method, JUNK[method]);

/**
 * The faults. `read` breaks one kind of read before the send, `receipt` the receipt, `phone` the phone's answer:
 * (r, c, answer) => text, and `during` something else that happens while the phone signs.
 */
const FAULTS = {
  'block-fails': { ...REFUSED, read: 'eth_getBlockByNumber', answer: FAILS },
  'block-times-out': { ...REFUSED, read: 'eth_getBlockByNumber', answer: TIMEOUT },
  'block-undecodable': { ...REFUSED, read: 'eth_getBlockByNumber', answer: UNDECODABLE },
  'call-fails': { ...REFUSED, read: 'eth_call', answer: FAILS },
  'call-times-out': { ...REFUSED, read: 'eth_call', answer: TIMEOUT },
  'call-undecodable': { ...REFUSED, read: 'eth_call', answer: UNDECODABLE },
  'send-rejected': { ...REFUSED, sent: 1, rejectsSend: true },
  'receipt-unreadable': { ...SUCCESS, succeeds: false, receipt: [FAILS, TIMEOUT, UNDECODABLE] },
  'phone-rejects': { ...REFUSED, phoneRejects: true },
  'malformed-response': { ...REFUSED, phone: malformedResponse },
  'other-request': { ...REFUSED, phone: (r, c, answer) => { const digest = digestOf(otherRequest(r, answer.request)); return respond(digest, sign(c.key, digest)); } },
  'forged-digest': { ...REFUSED, phone: (r, c, { digest, signature, request }) => {
    const other = digestOf(otherRequest(r, request));
    return r.turn('forged', [() => respond(digest, sign(c.key, other)), () => respond(other, signature), () => respond(`0x${r.hex(64)}`, signature)])();
  } },
  'other-key': { ...REFUSED, phone: (r, c, { digest }) => respond(digest, sign(r.key(), digest)) },
  'high-s': { ...REFUSED, phone: (r, c, { digest, signature }) => respond(digest, highS(signature)) },
  'chain-changes': { ...REFUSED, during: (r, c) => { c.wallet.chainId = r.turn('chain', [1, 11155111, CHAIN_ID + 1]); } },
  'account-changes': { ...REFUSED, during: (r, c) => { c.wallet.accounts = r.turn('accounts', [[], [c.chain.accounts[2].toLowerCase()]]); } },
  'nonce-used': { ...REFUSED, sent: 1, mined: 1, during: useNonce },
};
const NO_FAULT = 'none';
const needsPhone = ({ phone, during, phoneRejects }) => Boolean(phone ?? during ?? phoneRejects);
const PAIRS = FLOW_NAMES.flatMap((flow) => Object.keys(FAULTS)
  .filter((fault) => FLOWS[flow].type || !needsPhone(FAULTS[fault])).map((fault) => ({ flow, fault })));

const TOKENS = [
  { name: 'TwoFactorToken', symbol: 'T2F', decimals: 18 },
  { name: 'E202FA Token', symbol: 'E202FA', decimals: 18 },   // the Sepolia token's name
];
const GAS = 900000n;
const GRACE = 500;                          // ms after the last case, for a flow that sends late
const FLOW_TIMEOUT = 10000;                 // ms. A flow normally takes well under one second.

// ---------------------------------------------------------------- randomness

function mulberry32(a) {
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randomness(seed) {
  const next = mulberry32(seed);
  const below = (n) => Math.floor(next() * n);
  const hex = (digits) => Array.from({ length: digits }, () => below(16).toString(16)).join('');
  const turns = new Map();
  return {
    below,
    hex,
    /** Goes through the list in turn, from a random place, so that a run uses every variant of a fault. */
    turn: (name, list) => {
      const at = turns.get(name) ?? below(list.length);
      turns.set(name, at + 1);
      return list[at % list.length];
    },
    pick: (list) => list[below(list.length)],
    address: () => getAddress(`0x${hex(40)}`),
    key: () => `0x11${hex(62)}`,             // 0x11... is always a valid key
  };
}

// ---------------------------------------------------------------- the phone's side

const digestOf = ({ domain, primaryType, message }) => TypedDataEncoder.hash(domain, { [primaryType]: TYPES[primaryType] }, message);
const sign = (key, digest) => new SigningKey(key).sign(digest).serialized;
const base64url = (text) => Buffer.from(text).toString('base64url');
const unpack = (text) => JSON.parse(Buffer.from(text.split(':')[3], 'base64url').toString());
const respond = (digest, signature) => `twofa:sig:1:${base64url(JSON.stringify({ digest, signature }))}`;

/** The same signature in its other form: s becomes n - s, and v flips. */
function highS(signature) {
  const s = CURVE_ORDER - BigInt(`0x${signature.slice(66, 130)}`);
  return signature.slice(0, 66) + s.toString(16).padStart(64, '0') + (signature.endsWith('1b') ? '1c' : '1b');
}

/** The same signature in 64 bytes (EIP-2098): v goes into the top bit of s. The token takes only 65 bytes. */
function compact(signature) {
  const s = BigInt(`0x${signature.slice(66, 130)}`) | (signature.endsWith('1c') ? 1n << 255n : 0n);
  return signature.slice(0, 66) + s.toString(16).padStart(64, '0');
}

/** The same signature ending in 0 or 1, as some signers write it. The token takes only 1b or 1c. */
const lastByte0or1 = (signature) => signature.slice(0, -2) + (signature.endsWith('1b') ? '00' : '01');

/** The request with one field changed, so that it is another well-formed request. */
function otherRequest(r, { domain, primaryType, message }) {
  const { name, type } = r.pick(TYPES[primaryType]);
  if (r.below(4) === 0) return { domain: { ...domain, chainId: 1 }, primaryType, message };
  const value = type === 'address' ? r.address() : String(BigInt(message[name]) + 1n);
  return { domain, primaryType, message: { ...message, [name]: value } };
}

function malformedResponse(r, c, { digest, signature, request }) {
  const good = respond(digest, signature);
  return r.turn('malformed', [
    '', null, 'hello', good.slice(12), good.slice(0, -2 - r.below(40)), `${good}!`, ` ${good}`, good.replace(':1:', ':2:'),
    good.replace('sig', 'req'), `twofa:req:1:${base64url(JSON.stringify({ request, expectedDevice: c.device }))}`,
    `twofa:sig:1:${base64url(JSON.stringify({ digest }))}`, `twofa:sig:1:${base64url(JSON.stringify({ signature }))}`,
    `twofa:sig:1:${base64url('[]')}`, respond(digest, compact(signature)), respond(digest, lastByte0or1(signature)), respond(digest, signature.slice(0, -4)), respond(digest, `${signature}00`),
    respond(digest, '0x'), respond(digest, null), respond(digest.slice(0, -1), signature),
  ]);
}

/** The phone of a case: the reference handler on chain time, then the case's fault. `c.phone` records what it saw. */
function phoneOf(r, c) {
  const { chain, meta, key } = c;
  const policy = { chains: { [CHAIN_ID]: { contracts: [chain.token], tokens: { [chain.token]: meta } } } };
  const approve = async (lines) => { c.phone.shown.push(lines); return !c.fault.phoneRejects; };
  // Chain time, read past the faulty wallet: on the wall clock the phone would refuse everything after a time jump (#119).
  const phone = phoneFor(policy, { approve, privateKey: key, now: () => blockTime(chain) });
  return {
    address: phone.address,
    async requestSignature(text) {
      c.phone.asked += 1;
      if (c.fault.phoneRejects) c.fired = true;
      const good = await phone.requestSignature(text);
      if (!c.fault.phone && !c.fault.during) return good;
      c.fired = true;
      await c.fault.during?.(r, c);
      return c.fault.phone ? c.fault.phone(r, c, { ...unpack(good), request: unpack(text).request }) : good;
    },
  };
}

// ---------------------------------------------------------------- the wallet's side

/**
 * The faulty wallet of a case, an EIP-1193 provider that records what it was asked to send.
 * A read fault breaks read number `brokenRead` and no other, so that a flow that takes one failure for a value
 * is not stopped by the next. Once closed, the wallet answers nothing, and reports a send as a late one.
 */
function walletOf(r, c) {
  const { chain, fault } = c;
  const receiptAnswer = fault.receipt && r.turn('receipt', fault.receipt);
  const wallet = {
    chainId: CHAIN_ID,
    accounts: [chain.owner.toLowerCase()],     // MetaMask gives lower-case addresses
    sent: [], hashes: [], strange: [],
    reads: { eth_getBlockByNumber: 0, eth_call: 0 },   // before the send
    closed: false,
    async request({ method, params = [] }) {
      if (wallet.closed) {
        if (/send/i.test(method)) c.late();
        return new Promise(() => {});
      }
      if (method === 'eth_chainId') return `0x${wallet.chainId.toString(16)}`;
      if (method === 'eth_accounts' || method === 'eth_requestAccounts') return wallet.accounts;
      if (method === 'eth_sendTransaction') return send(params);
      // No other way to sign or send, and nothing that controls the chain.
      if (/send|sign|^(wallet|evm|anvil|hardhat|debug)_/i.test(method)) {
        wallet.strange.push(method);
        throw Object.assign(new Error(`${method} is not supported`), { code: 4200 });
      }
      if (wallet.sent.length === 0 && method in wallet.reads) {
        wallet.reads[method] += 1;
        if (fault.read === method && wallet.reads[method] === c.brokenRead) return broken(fault.answer, method);
      }
      if (receiptAnswer && method === 'eth_getTransactionReceipt') return broken(receiptAnswer, method);
      return chain.provider.request({ method, params });
    },
  };
  function broken(answer, method) {
    c.fired = true;
    return answer(r, method);
  }
  async function send(params) {
    wallet.sent.push(params[0]);
    if (fault.rejectsSend) {
      c.fired = true;
      throw Object.assign(new Error('User rejected the request.'), { code: 4001 });
    }
    const hash = await chain.provider.request({ method: 'eth_sendTransaction', params });
    await mined(chain, hash);     // anvil mines just after it answers
    wallet.hashes.push(hash);
    return hash;
  }
  return wallet;
}

// ---------------------------------------------------------------- the chain, read and driven directly

const rpc = (chain, method, ...params) => chain.provider.request({ method, params });
const latestBlock = (chain) => rpc(chain, 'eth_getBlockByNumber', 'latest', false);
const blockTime = async (chain) => Number((await latestBlock(chain)).timestamp);

async function mined(chain, hash) {
  for (let tries = 0; tries < 1000; tries += 1) {
    const receipt = await rpc(chain, 'eth_getTransactionReceipt', hash);
    if (receipt) return receipt;
    await new Promise((resolve) => { setTimeout(resolve, 5); });
  }
  throw new Error('anvil did not mine a transaction');
}

/** Sends a call to the token past the wallet and the flows. It must succeed. */
async function direct(chain, from, name, args) {
  const tx = { from, to: chain.token, data: TOKEN.encodeFunctionData(name, args), gas: `0x${GAS.toString(16)}` };
  const receipt = await mined(chain, await rpc(chain, 'eth_sendTransaction', tx));
  if (receipt.status !== '0x1') throw new Error(`the fuzzer's own ${name} failed`);
}

/** Has `key` sign `message` with the account's nonce, and sends the call from the account past the wallet. */
async function directSigned(c, key, primaryType, name, message) {
  const { chain, meta } = c;
  const nonce = (await stateOf(chain, chain.owner)).nonce;
  const full = { ...message, nonce, deadline: await blockTime(chain) + 600 };
  const domain = { name: meta.name, version: '1', chainId: CHAIN_ID, verifyingContract: chain.token };
  const signature = sign(key, digestOf({ domain, primaryType, message: full }));
  const args = TOKEN.getFunction(name).inputs.map((input) => ({ ...full, signature })[input.name]);
  await direct(chain, chain.owner, name, args);
}

const enrollDirectly = (c, key, guardian, backup) => directSigned(c, key, 'Enroll', 'enroll',
  { account: c.chain.owner, authenticator: computeAddress(key), guardian, backup });
const setDeviceDirectly = (c, key, newAuthenticator) => directSigned(c, key, 'SetAuthenticator', 'setAuthenticator',
  { account: c.chain.owner, newAuthenticator });
const transferDirectly = (c, key, to, amount) => directSigned(c, key, 'SecureTransfer', 'secureTransfer', { from: c.chain.owner, to, amount });

async function read(chain, name, account) {
  const data = await rpc(chain, 'eth_call', { to: chain.token, data: TOKEN.encodeFunctionData(name, [account]) }, 'latest');
  return TOKEN.decodeFunctionResult(name, data);
}

/** All the token holds on the account, and the balance of `other`. */
async function stateOf(chain, other) {
  const names = ['authenticatorOf', 'guardianOf', 'backupOf', 'nonces', 'vetoCount', 'balanceOf', 'pendingRecovery'];
  const [[authenticator], [guardian], [backup], [nonce], [vetoCount], [balance], [pending, executeAfter]] =
    await Promise.all(names.map((name) => read(chain, name, chain.owner)));
  const [otherBalance] = await read(chain, 'balanceOf', other);
  return { authenticator, guardian, backup, nonce, vetoCount, balance, pending, executeAfter, otherBalance };
}

/** The nonce-used fault: the account's nonce goes to another transaction. */
async function useNonce(r, c) {
  if (c.flow === 'enroll') {
    const key = r.key();
    await enrollDirectly(c, key, ZeroAddress, ZeroAddress);
    if (r.below(2) === 0) await setDeviceDirectly(c, key, ZeroAddress);   // Locked again, two nonces later
  } else {
    await r.turn('nonce', [
      () => transferDirectly(c, c.key, r.address(), 1n),
      () => setDeviceDirectly(c, c.key, r.address()),
      () => setDeviceDirectly(c, c.key, ZeroAddress),
    ])();
  }
  await observe(c);
}

// ---------------------------------------------------------------- one case

/** Records the state that a refused case must leave, and the number of transactions the account has made. */
async function observe(c) {
  c.before = await stateOf(c.chain, c.other);
  c.transactions = await transactionsOf(c.chain);
}
const transactionsOf = async (chain) => Number(await rpc(chain, 'eth_getTransactionCount', chain.owner, 'latest'));

const anyCase = (r, address) => r.pick([address, address.toLowerCase()]);

/** Puts the account in the state the flow needs, and chooses what the user asks for: `c.user`, the flow's own arguments. */
async function prepare(r, c) {
  const { chain, flow } = c;
  const recovery = flow === 'cancelRecovery' || flow === 'executeRecovery';
  if (r.below(3) === 0) {                                  // an account that has been enrolled before
    const old = r.key();
    await enrollDirectly(c, old, r.address(), ZeroAddress);
    await setDeviceDirectly(c, old, ZeroAddress);
  }
  if (flow === 'enroll') {
    const role = () => (r.below(3) === 0 ? null : r.address());
    c.user = { guardian: role(), backup: role() };
  } else {
    const guardian = chain.accounts[4];
    await enrollDirectly(c, c.key, guardian, r.pick([ZeroAddress, r.address()]));
    if (recovery || r.below(3) === 0) {                    // the signed flows also work while a recovery is pending
      const vetoes = r.below(3);
      for (let used = 0; used < vetoes; used += 1) {
        await direct(chain, guardian, 'proposeRecovery', [chain.owner, r.address()]);
        await direct(chain, chain.owner, 'cancelRecovery', [chain.owner]);
      }
      await direct(chain, guardian, 'proposeRecovery', [chain.owner, r.address()]);
    }
    if (flow === 'rotate') c.user = { newDevice: anyCase(r, r.address()) };
  }
  if (flow === 'secureTransfer') {
    const to = r.pick([r.address(), r.address(), chain.accounts[2], chain.owner]);
    if (to === chain.accounts[2]) await transferDirectly(c, c.key, to, 5n);     // one that already has tokens
    const { balance } = await stateOf(chain, to);
    c.user = { to: anyCase(r, to), amount: r.pick([0n, 1n, balance, BigInt(`0x${r.hex(16)}`), BigInt(1 + r.below(1000)) * 10n ** 18n]) };
    c.other = to;
  }
  if (flow === 'executeRecovery') {                        // from the first second on (R14)
    const { executeAfter } = await stateOf(chain, chain.owner);
    await rpc(chain, 'evm_setNextBlockTimestamp', Number(executeAfter) + r.pick([0, r.below(100000)]));
  }
  await rpc(chain, 'evm_mine');                            // the latest block has the current chain time
  await observe(c);
}

/** The fields of the call the user asked for. The nonce, deadline and signature are checked apart. */
function askedFor({ flow, chain, device, user }) {
  const account = chain.owner;
  switch (flow) {
    case 'enroll': return { authenticator: device, guardian: user.guardian ?? ZeroAddress, backup: user.backup ?? ZeroAddress };
    case 'secureTransfer': return { from: account, to: getAddress(user.to), amount: user.amount };
    case 'rotate': return { account, newAuthenticator: getAddress(user.newDevice) };
    case 'disable': return { account, newAuthenticator: ZeroAddress };
    default: return { account };
  }
}

/** The state the rules give after the flow succeeds, from the state before it (R5, R7, R8, R9, R13 and R14). */
function stateAfter(c) {
  const { flow, before, chain, user, device } = c;
  const cleared = { pending: ZeroAddress, executeAfter: 0n };
  const signed = { nonce: before.nonce + 1n };
  switch (flow) {
    case 'enroll': return { ...before, ...signed, ...cleared, ...askedFor(c), authenticator: device, vetoCount: 0n };
    case 'secureTransfer': {
      if (c.other === chain.owner) return { ...before, ...signed };
      return { ...before, ...signed, balance: before.balance - user.amount, otherBalance: before.otherBalance + user.amount };
    }
    case 'rotate': return { ...before, ...signed, ...cleared, authenticator: getAddress(user.newDevice), vetoCount: 0n };
    case 'disable': return { ...before, ...signed, ...cleared, authenticator: ZeroAddress, vetoCount: 0n };
    case 'cancelRecovery': return { ...before, ...cleared, vetoCount: before.vetoCount + 1n };
    default: return { ...before, ...cleared, authenticator: before.pending, vetoCount: 0n };
  }
}

/** What is wrong with a transaction the wallet was asked to send, or null. */
function transactionProblem(c, tx) {
  const { chain, meta, device } = c;
  const { call, type } = FLOWS[c.flow];
  const same = (a, b) => typeof a === 'string' && a.toLowerCase() === b.toLowerCase();
  const extra = Object.keys(tx).find((key) => !['from', 'to', 'data', 'gas', 'value', 'chainId'].includes(key));
  if (extra) return `a transaction has an unexpected field ${extra}`;
  if (tx.chainId !== `0x${CHAIN_ID.toString(16)}`) return 'a transaction does not name the chain';
  if (!same(tx.from, chain.owner)) return 'a transaction is not from the account';
  if (!same(tx.to, chain.token)) return 'a transaction is not to the token';
  if (tx.value !== undefined && !/^0x0*$/.test(tx.value)) return 'a transaction carries a value';

  let parsed = null;
  try { parsed = TOKEN.parseTransaction({ data: tx.data }); } catch { /* reported below */ }
  if (!parsed || !same(tx.data, TOKEN.encodeFunctionData(parsed.name, parsed.args))) return 'a transaction is not a plain call to the token';
  if (parsed.name !== call) return `a transaction calls ${parsed.name}, not ${call}`;
  const args = parsed.args.toObject();
  const asked = askedFor(c);
  const wrong = Object.keys(asked).find((name) => args[name] !== asked[name]);
  if (wrong) return `a transaction's ${wrong} is not what the user asked for`;
  if (!type) return null;

  if (args.nonce !== c.start.nonce) return 'a transaction has the wrong nonce';
  if (args.deadline <= c.start.time || args.deadline > c.start.time + BigInt(MAX_VALIDITY[type])) return 'a transaction has a deadline outside its window';
  const domain = { name: meta.name, version: '1', chainId: CHAIN_ID, verifyingContract: chain.token };
  const message = Object.fromEntries(TYPES[type].map(({ name }) => [name, name in args ? args[name] : chain.owner]));
  try {
    if (recoverAddress(digestOf({ domain, primaryType: type, message }), args.signature) === device) return null;
  } catch { /* not a signature */ }
  return 'a transaction is not signed by the device';
}

/** What is wrong with the lines the user approved on the phone, or with those the flow returned, or null. */
function linesProblem(c, value) {
  const { flow, user, meta, device, chain } = c;
  if (c.phone.asked !== 1) return `asked the phone ${c.phone.asked} times, not 1`;
  if (c.phone.shown.length !== 1) return `the phone asked the user ${c.phone.shown.length} times, not 1`;
  const [shown] = c.phone.shown;
  const expected = {
    enroll: () => [chain.owner, device, user.guardian ?? 'Guardian none', user.backup ?? 'Backup none'],
    secureTransfer: () => [`Send ${formatUnits(user.amount, meta.decimals)} ${meta.symbol}`, `From ${chain.owner}`, `To ${getAddress(user.to)}`],
    rotate: () => [chain.owner, getAddress(user.newDevice)],
    disable: () => [chain.owner, 'disables 2FA'],
  }[flow]();
  const missing = expected.find((text) => !shown.some((line) => line.includes(text)));
  if (missing) return `the phone did not show "${missing}"`;
  return JSON.stringify(value.lines) === JSON.stringify(shown) ? null : "the flow's lines differ from the phone's";
}

function stateProblem(expected, actual) {
  const wrong = Object.keys(expected).find((key) => expected[key] !== actual[key]);
  return wrong ? `the state is not what the rules say: ${wrong}` : null;      // no values: a block time differs in a replay
}

/** The first problem of a finished case, or null. Error texts are never looked at. */
async function problemOf(c, outcome) {
  const { wallet, fault } = c;
  if (wallet.strange.length > 0) return `the flow asked the wallet for ${wallet.strange[0]}`;
  if (wallet.sent.length !== fault.sent) return `${wallet.sent.length} transactions were sent, not ${fault.sent}`;
  for (const tx of wallet.sent) {
    const problem = transactionProblem(c, tx);
    if (problem) return problem;
  }
  if (outcome.timedOut) return 'the flow never finished';
  if (fault.succeeds && outcome.error) return 'the flow reported a failure, but everything worked';
  if (!fault.succeeds && !outcome.error) return 'the flow reported success, but it must fail';
  if (c.faultName !== NO_FAULT && !c.fired) return 'the flow never reached the fault';

  const mined = await transactionsOf(c.chain) - c.transactions;
  if (mined !== fault.mined) return `${mined} transactions were mined, not ${fault.mined}`;
  const problem = stateProblem(fault.changes ? stateAfter(c) : c.before, await stateOf(c.chain, c.other));
  if (problem || !fault.succeeds) return problem;
  const { value } = outcome;
  if (value?.receipt?.status !== 1 || value.receipt.hash !== wallet.hashes[0]) return 'the flow gave no receipt of its transaction';
  return FLOWS[c.flow].type ? linesProblem(c, value) : null;
}

/** Waits for a flow. The outcome is { value }, { error } or { timedOut }. */
async function settle(promise) {
  let timer;
  const late = new Promise((resolve) => { timer = setTimeout(resolve, FLOW_TIMEOUT, { timedOut: true }); });
  try {
    return await Promise.race([promise.then((value) => ({ value }), (error) => ({ error: error ?? new Error('no reason') })), late]);
  } finally {
    clearTimeout(timer);
  }
}

/** Runs one flow with one fault. Returns the problem or null, and how often the flow read before it sent. */
async function runCase(r, { chain, meta, flows, flow, faultName, reads, late }) {
  const fault = faultName === NO_FAULT ? SUCCESS : FAULTS[faultName];
  const key = r.key();
  const c = { chain, meta, flow, faultName, fault, key, device: computeAddress(key), user: {}, other: chain.owner, late,
    fired: false, phone: { asked: 0, shown: [] } };
  await prepare(r, c);
  c.start = { nonce: c.before.nonce, time: BigInt(await blockTime(chain)) };
  if (fault.read) {                          // each read of the flow in turn, over the three ways to break it
    const places = Array.from({ length: reads[flow][fault.read] }, (_, i) => i + 1);
    c.brokenRead = r.turn(`${flow} ${fault.read}`, places);
  }
  c.wallet = walletOf(r, c);
  const args = { eip1193: c.wallet, chainId: CHAIN_ID, token: chain.token, account: chain.owner, gas: GAS, ...c.user };
  if (FLOWS[flow].type) Object.assign(args, { tokenMeta: meta, device: phoneOf(r, c) });
  const outcome = await settle((async () => flows[flow](args))());
  c.wallet.closed = true;                    // before anything else: from here on a send is a late one
  return { problem: await problemOf(c, outcome), reads: c.wallet.reads };
}

/** The flow and fault of each iteration: every flow alone, then every pair once, then random with each fifth alone. */
function planOf(r, iter) {
  if (iter < FLOW_NAMES.length) return { flow: FLOW_NAMES[iter], fault: NO_FAULT };
  const pair = iter - FLOW_NAMES.length;
  if (pair < PAIRS.length) return PAIRS[pair];
  if ((pair - PAIRS.length) % 5 === 0) return { flow: r.pick(FLOW_NAMES), fault: NO_FAULT };
  return r.pick(PAIRS);
}

/** How often each flow succeeded without a fault, and how often each fault was used. */
function countsOf(cases) {
  const succeeded = {};
  const faults = {};
  for (const { flow, fault } of cases) {
    const [counts, name] = fault === NO_FAULT ? [succeeded, flow] : [faults, fault];
    counts[name] = (counts[name] ?? 0) + 1;
  }
  return { succeeded, faults };
}

// ---------------------------------------------------------------- the public interface

const isSeed = (n) => Number.isInteger(n) && n >= 0 && n < 2 ** 32;       // all that mulberry32 can tell apart
const isCount = (n) => Number.isSafeInteger(n) && n > 0;

/**
 * Runs `iters` cases from `seed` on a chain of its own, and stops at the first failure.
 * Resolves to { ok, seed, iters, succeeded, faults, failure }, where failure is null or
 * { iter, flow, fault, problem }. `flows` replaces the console's flows module, for tests.
 */
export async function run(seed, iters, { flows = consoleFlows } = {}) {
  if (!isSeed(seed) || !isCount(iters)) throw new Error('seed must be an integer from 0 to 2^32-1, and iters a positive integer');
  const r = randomness(seed);
  const meta = TOKENS[seed % TOKENS.length];
  const passed = [];                         // the flow and fault of each case that passed
  const reads = {};                          // each flow's reads before its send, counted when it runs alone
  let late = null;                           // the first case whose flow sent something after it had finished
  let failure = null;
  const chain = await startChain({ name: meta.name });
  try {
    for (let iter = 0; iter < iters && !late; iter += 1) {
      const { flow, fault } = planOf(r, iter);
      const snapshot = await rpc(chain, 'evm_snapshot');
      const sentLate = () => {
        if (!late || iter < late.iter) late = { iter, flow, fault, problem: 'the flow sent a transaction after it had finished' };
      };
      const done = await runCase(r, { chain, meta, flows, flow, faultName: fault, reads, late: sentLate });
      if (done.problem) {
        failure = { iter, flow, fault, problem: done.problem };
        break;
      }
      if (await rpc(chain, 'evm_revert', snapshot) !== true) throw new Error('anvil did not restore the snapshot');
      if (fault === NO_FAULT) reads[flow] = done.reads;
      passed.push({ flow, fault });
    }
    // A late send belongs to its own case, however many cases later it comes, so that a replay finds the same one.
    await new Promise((resolve) => { setTimeout(resolve, GRACE); });
    if (late && !(failure?.iter <= late.iter)) failure = late;
    return { ok: !failure, seed, iters, ...countsOf(passed.slice(0, failure?.iter)), failure };
  } finally {
    await chain.close();
  }
}

/** The command line. Prints the result and returns the exit code. `options` are those of run. */
export async function main(args, options) {
  const [mode, seed, iters] = args;
  const numbers = [seed, iters].every((text) => /^[0-9]+$/.test(text ?? ''));
  if (args.length !== 3 || mode !== 'run' || !numbers || !isSeed(Number(seed)) || !isCount(Number(iters))) {
    console.error('usage: node src/fuzz-flows.mjs run <seed 0..4294967295> <iters 1..>');
    return 2;
  }
  // The JSON object is alone on stdout: ethers logs some errors with console.log.
  const { log } = console;
  console.log = console.error;
  try {
    const result = await run(Number(seed), Number(iters), options);
    log(JSON.stringify(result, null, 2));
    return result.ok ? 0 : 1;
  } finally {
    console.log = log;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  const code = await main(process.argv.slice(2));
  process.stdout.write('', () => process.exit(code));     // a flow that never finished may still hold a timer
}
