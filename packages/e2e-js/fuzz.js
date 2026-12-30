// Stateful, model-based property fuzzer for TwoFactorToken.
// Method: random transaction sequences (Echidna / Harvey style) where every action's outcome is
// predicted by a reference model before it is sent. After every step the on-chain state must match
// the model exactly, and global invariants must hold. Any mismatch is a finding.
const solc = require('solc'), fs = require('fs'), path = require('path');
const { ethers } = require('ethers');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'tools', 'test-chain', 'index.cjs'));

const CHAIN_ID = 1337, DELAY = 2 * 86400, VETO_CAP = 3;
const ZERO = '0x0000000000000000000000000000000000000000';
const GAS = { gasLimit: 900000n };
const TYPES = {
  Enroll: [{name:'account',type:'address'},{name:'authenticator',type:'address'},{name:'guardian',type:'address'},{name:'backup',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
  SecureTransfer: [{name:'from',type:'address'},{name:'to',type:'address'},{name:'amount',type:'uint256'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
  SetAuthenticator: [{name:'account',type:'address'},{name:'newAuthenticator',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
  SetGuardian: [{name:'account',type:'address'},{name:'newGuardian',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
  SetBackup: [{name:'account',type:'address'},{name:'newBackup',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
};
const NAMES = ['deployer', 'owner', 'guardian', 'attacker', 'backup', 'outsider'];

class Finding extends Error {}

// ethers also reports a failed eth_call request as CALL_EXCEPTION. A real revert has a receipt or revert data.
const isRevert = e => e.code === 'CALL_EXCEPTION' && (e.receipt != null || e.data != null);

function compile(src) {
  const out = JSON.parse(solc.compile(JSON.stringify({
    language: 'Solidity',
    sources: { 'TwoFactorToken.sol': { content: src } },
    settings: { outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } }
  }), { import: p => ({ contents: fs.readFileSync(path.join('..', '..', 'node_modules', p), 'utf8') }) }));
  const errs = (out.errors || []).filter(e => e.severity === 'error');
  if (errs.length) throw new Error('compile failed: ' + errs[0].formattedMessage);
  return out.contracts['TwoFactorToken.sol'].TwoFactorToken;
}

function mulberry32(a) {
  return function () {
    a |= 0; a = a + 0x6D2B79F5 | 0;
    let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}

// Runs one campaign on its own anvil chain, and stops the chain however the campaign ends.
async function campaign({ src, seed, steps }) {
  const art = compile(src);
  const provider0 = await startAnvil({ chainId: CHAIN_ID, hardfork: 'shanghai', accounts: 10, balance: 1000 });
  try {
    return await runCampaign({ provider0, art, seed, steps });
  } finally {
    await provider0.stop();
  }
}

async function runCampaign({ provider0, art, seed, steps }) {
  const rnd = mulberry32(seed);
  const R = n => Math.floor(rnd() * n);
  const pick = arr => arr[R(arr.length)];
  const stats = { enrollments: 0, actions: 0, skipped: 0, succeeded: 0, reverted: 0, replayAttempts: 0, tamperAttempts: 0,
    highSAttempts: 0, vetoLimitHits: 0, backupVetoes: 0, recoveriesExecuted: 0, recoveriesProposed: 0, transfersSecured: 0 };
  const trace = [];

  const provider = new ethers.BrowserProvider(provider0);
  const rpc = (m, p = []) => provider0.request({ method: m, params: p });
  const chainNow = async () => parseInt((await rpc('eth_getBlockByNumber', ['latest', false])).timestamp, 16);
  const blockTs = async n => parseInt((await rpc('eth_getBlockByNumber', [ethers.toBeHex(n), false])).timestamp, 16);

  const signers = {};
  const addr = {};
  for (let i = 0; i < NAMES.length; i++) {
    signers[NAMES[i]] = await provider.getSigner(i);
    addr[NAMES[i]] = await signers[NAMES[i]].getAddress();
  }
  const nameOf = {};
  for (const n of NAMES) nameOf[addr[n].toLowerCase()] = n;
  const keys = { authW: ethers.Wallet.createRandom(), newAuthW: ethers.Wallet.createRandom(), wrongW: ethers.Wallet.createRandom() };
  const keyNameOf = a => Object.keys(keys).find(k => keys[k].address.toLowerCase() === (a || '').toLowerCase()) || 'wrongW';

  // v5: the owner deploys, so it receives the supply (a locked deployer could not distribute it)
const factory = new ethers.ContractFactory(art.abi, '0x' + art.evm.bytecode.object, signers.owner);
  const token = await factory.deploy('TwoFactorToken', 'T2F', ethers.parseEther('1000000'), DELAY, { gasLimit: 8000000n });
  await token.waitForDeployment();
  const tokenAddr = await token.getAddress();
  const domain = { name: 'TwoFactorToken', version: '1', chainId: CHAIN_ID, verifyingContract: tokenAddr };

  // ---------- reference model ----------
  const SUPPLY = ethers.parseEther('1000000');
  const M = { bal: {}, allow: {}, auth: ZERO, guardian: ZERO, backup: ZERO, nonce: 0n, veto: 0, pending: null };
  for (const n of NAMES) M.bal[n] = 0n;
  M.bal.owner = SUPPLY;
  const consumed = []; // successfully consumed secureTransfer payloads, for replay attempts

  const A = n => addr[n];
  const isZ = a => a.toLowerCase() === ZERO;
  const eq = (a, b) => a.toLowerCase() === b.toLowerCase();
  const collide = (acct, cand, o1, o2) => eq(cand, acct) || eq(cand, o1) || eq(cand, o2);
  const protectedOwner = () => !isZ(M.auth);
  const randAmt = () => R(20) === 0 ? ethers.parseEther('2000000') : ethers.parseEther(String(R(300) / 10));
  const sigOf = (key, type, value) => key.signTypedData(domain, { [type]: TYPES[type] }, value);

  function highS(sig) {
    const p = ethers.Signature.from(sig);
    const N = BigInt('0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141');
    return '0x' + p.r.slice(2) + (N - BigInt(p.s)).toString(16).padStart(64, '0') + (p.v === 27 ? '1c' : '1b');
  }

  const log = s => { trace.push(s); if (trace.length > 40) trace.shift(); };

  async function invariants(where) {
    const fail = m => { throw new Finding(`${where}: ${m}`); };
    if ((await token.totalSupply()) !== SUPPLY) fail('totalSupply changed');
    let sum = 0n;
    for (const n of NAMES) {
      const b = await token.balanceOf(A(n));
      sum += b;
      if (b !== M.bal[n]) fail(`balance of ${n}: chain ${b} model ${M.bal[n]}`);
    }
    if (sum !== SUPPLY) fail('sum of balances != totalSupply (tokens created or destroyed)');
    const auth = await token.authenticatorOf(A('owner'));
    if (!eq(auth, M.auth)) fail(`authenticator chain ${auth} model ${M.auth}`);
    const g = await token.guardianOf(A('owner'));
    if (!eq(g, M.guardian)) fail('guardian mismatch');
    const b = await token.backupOf(A('owner'));
    if (!eq(b, M.backup)) fail('backup mismatch');
    if ((await token.nonces(A('owner'))) !== M.nonce) fail(`nonce chain ${await token.nonces(A('owner'))} model ${M.nonce}`);
    const v = Number(await token.vetoCount(A('owner')));
    if (v !== M.veto) fail(`vetoCount chain ${v} model ${M.veto}`);
    if (v > VETO_CAP) fail('vetoCount exceeded cap');
    const p = await token.pendingRecovery(A('owner'));
    if (M.pending) {
      if (!eq(p.newAuthenticator, M.pending.auth) || Number(p.executeAfter) !== M.pending.executeAfter)
        fail(`pending recovery mismatch chain (${p.newAuthenticator}, ${p.executeAfter}) model (${M.pending.auth}, ${M.pending.executeAfter})`);
    } else if (!isZ(p.newAuthenticator)) fail('pending recovery present but model has none');
    for (const k of Object.keys(M.allow)) {
      const [h, s] = k.split('>');
      if ((await token.allowance(A(h), A(s))) !== M.allow[k]) fail(`allowance ${k} mismatch`);
    }
    if (protectedOwner()) {
      if (eq(M.auth, A('owner')) || eq(M.auth, M.guardian) || eq(M.auth, M.backup)) fail('roles not distinct: authenticator collides');
    }
  }

  // Executes one transaction, compares its outcome with the model's prediction, applies the model on success.
  async function attempt(label, detail, sendP, predictOk, apply) {
    let ok = false, receipt = null;
    try { const tx = await sendP(); receipt = await tx.wait(); ok = receipt.status === 1; }
    catch (e) {
      if (isRevert(e)) ok = false;
      else throw new Finding(`harness error in ${label}: ${String(e.message).slice(0, 200)}`);
    }
    stats.actions++;
    log(`${label} ${detail} -> ${ok ? 'OK' : 'revert'} (model ${predictOk ? 'OK' : 'revert'})`);
    if (ok !== predictOk) throw new Finding(`${label} ${detail}: chain ${ok ? 'succeeded' : 'reverted'}, model predicted ${predictOk ? 'success' : 'revert'}`);
    if (ok) { stats.succeeded++; await apply(receipt); } else stats.reverted++;
    await invariants(label);
    return ok;
  }

  // ---------- actions ----------
  async function actPlainTransfer() {
    const from = pick(NAMES), to = R(12) === 0 ? ZERO : A(pick(NAMES)), amt = randAmt();
    const toName = nameOf[to.toLowerCase()];
    // v5: plain transfer is disabled for every account (Locked or enrolled), so it always reverts
    const ok = false;
    await attempt('transfer', `${from}->${toName || 'zero'} ${ethers.formatEther(amt)}`,
      () => token.connect(signers[from]).transfer(to, amt, GAS), ok,
      () => { M.bal[from] -= amt; M.bal[toName] += amt; });
  }

  async function actApprove() {
    // biased so the owner (the protected account) frequently grants allowances
    const x = R(2) ? 'owner' : pick(NAMES), s = pick(NAMES.slice(1)), amt = R(2) ? ethers.parseEther('5000') : randAmt();
    await attempt('approve', `${x}>${s} ${ethers.formatEther(amt)}`,
      () => token.connect(signers[x]).approve(A(s), amt, GAS), true,
      () => { M.allow[`${x}>${s}`] = amt; });
  }

  async function actTransferFrom() {
    const caller = pick(NAMES), holder = R(2) ? 'owner' : pick(NAMES), to = pick(NAMES.slice(1));
    const amt = R(4) ? ethers.parseEther(String(R(100) / 10)) : randAmt();
    const allowance = M.allow[`${holder}>${caller}`] || 0n;
    // v5: transferFrom is disabled for every account, so it always reverts
    const ok = false;
    await attempt('transferFrom', `${caller} pulls ${holder}->${to} ${ethers.formatEther(amt)}`,
      () => token.connect(signers[caller]).transferFrom(A(holder), A(to), amt, GAS), ok,
      () => { M.allow[`${holder}>${caller}`] = allowance - amt; M.bal[holder] -= amt; M.bal[to] += amt; });
  }

  async function actSecureTransfer() {
    const submitter = pick(NAMES);
    if (R(12) === 0 && consumed.length) {
      // replay a previously consumed payload verbatim
      const p = pick(consumed);
      stats.replayAttempts++;
      await attempt('secureTransfer', `REPLAY ${p.from}->${p.to}`,
        () => token.connect(signers[submitter]).secureTransfer(p.from, p.to, p.amount, p.nonce, p.deadline, p.sig, GAS), false, () => {});
      return;
    }
    const from = R(7) === 0 ? pick(NAMES) : 'owner';
    const to = R(30) === 0 ? ZERO : A(pick(NAMES));
    const amt = randAmt();
    const signerName = (!isZ(M.auth) && R(5) !== 0) ? keyNameOf(M.auth) : pick(['authW', 'newAuthW', 'wrongW']);
    const nonce = R(6) === 0 ? M.nonce + BigInt(pick([-1, 1, 2])) : M.nonce;
    const nonceOk = nonce >= 0n;
    const expired = R(8) === 0;
    const deadline = BigInt((await chainNow()) + (expired ? -600 : 3600));
    const dlOk = !expired;
    let sig = await sigOf(keys[signerName], 'SecureTransfer', { from: A(from), to, amount: amt, nonce: nonceOk ? nonce : 0n, deadline });
    let subTo = to, subAmt = amt, mutated = false, highs = false;
    const variant = R(12);
    if (variant === 0) { subTo = A(pick(NAMES)); mutated = !eq(subTo, to); stats.tamperAttempts++; }
    else if (variant === 1) { subAmt = amt + 1n; mutated = true; stats.tamperAttempts++; }
    else if (variant === 2) { sig = highS(sig); highs = true; stats.highSAttempts++; }
    const protectedFrom = from === 'owner' && protectedOwner();
    const ok = protectedFrom && !mutated && !highs && eq(keys[signerName].address, M.auth) && nonceOk && nonce === M.nonce
      && dlOk && !isZ(subTo) && subAmt <= M.bal[from];
    const payload = { from: A(from), to: subTo, amount: subAmt, nonce: nonceOk ? nonce : 0n, deadline, sig };
    await attempt('secureTransfer', `${from}->${nameOf[subTo.toLowerCase()] || 'zero'} ${ethers.formatEther(subAmt)} signer=${signerName}${mutated ? ' TAMPERED' : ''}${highs ? ' HIGHS' : ''}${expired ? ' EXPIRED' : ''}`,
      () => token.connect(signers[submitter]).secureTransfer(payload.from, payload.to, payload.amount, payload.nonce, payload.deadline, payload.sig, GAS), ok,
      () => {
        stats.transfersSecured++;
        M.nonce++; M.bal[from] -= subAmt; M.bal[nameOf[subTo.toLowerCase()]] += subAmt;
        consumed.push(payload);
      });
  }

  async function signedAuthAction(kind, opts = {}) {
    // kind: 'auth' | 'guardian' | 'backup'
    const senders = kind === 'auth' ? ['owner', 'attacker'] : ['owner', 'attacker'];
    const candNames = kind === 'auth'
      ? ['authW', 'newAuthW', 'zero', 'owner', 'backup', 'guardian', 'outsider']
      : kind === 'guardian' ? ['guardian', 'zero', 'owner', 'attacker', 'backup', 'authW', 'newAuthW']
      : ['backup', 'zero', 'owner', 'attacker', 'guardian', 'authW', 'newAuthW'];
    const sender = opts.sender || pick(senders);
    // v5: bias authenticator changes toward disabling, so the Locked state and re-enrollment get exercised
    const candName = opts.newName || (kind === 'auth' && R(4) === 0 ? 'zero' : pick(candNames));
    const cand = candName === 'zero' ? ZERO : candName === 'authW' || candName === 'newAuthW' ? keys[candName].address : A(candName);
    const signerName = opts.signer || (!isZ(M.auth) && R(5) !== 0 ? keyNameOf(M.auth) : pick(['authW', 'newAuthW', 'wrongW']));
    const useOk = opts.nonce ? opts.nonce === 'ok' : R(6) !== 0;
    const nonce = useOk ? M.nonce : M.nonce + 1n;
    const expired = opts.dl ? opts.dl === 'expired' : R(8) === 0;
    const deadline = BigInt((await chainNow()) + (expired ? -600 : 3600));
    const type = kind === 'auth' ? 'SetAuthenticator' : kind === 'guardian' ? 'SetGuardian' : 'SetBackup';
    const field = kind === 'auth' ? 'newAuthenticator' : kind === 'guardian' ? 'newGuardian' : 'newBackup';
    const value = { account: A('owner'), [field]: cand, nonce, deadline };
    const sig = await sigOf(keys[signerName], type, value);
    const sigValid = eq(keys[signerName].address, M.auth) && useOk && !expired;
    const other = kind === 'auth' ? M.guardian : kind === 'guardian' ? M.auth : M.auth;
    const other2 = kind === 'auth' ? M.backup : M.backup;
    const other2b = kind === 'backup' ? M.guardian : other2;
    const collides = !isZ(cand) && (kind === 'auth' ? collide(A('owner'), cand, M.guardian, M.backup)
      : kind === 'guardian' ? collide(A('owner'), cand, M.auth, M.backup)
      : collide(A('owner'), cand, M.auth, M.guardian));
    const wasProtected = protectedOwner();
    // v5: role changes need the current authenticator's signature; a Locked account has none
    const ok = wasProtected && sigValid && !collides;
    const fnName = kind === 'auth' ? 'setAuthenticator' : kind === 'guardian' ? 'setGuardian' : 'setBackup';
    await attempt(fnName, `by ${sender} new=${candName} signer=${signerName}${expired ? ' EXPIRED' : ''}${useOk ? '' : ' BADNONCE'}`,
      () => token.connect(signers[sender])[fnName](A('owner'), cand, nonce, deadline, sig, GAS), ok,
      () => {
        if (wasProtected) M.nonce++;
        if (kind === 'auth') { M.auth = cand; M.pending = null; M.veto = 0; }
        else if (kind === 'guardian') { M.guardian = cand; M.pending = null; }
        else { M.backup = cand; M.pending = null; } // v4 fix: a backup change discards a pending recovery
      });
  }

  async function actPropose(opts = {}) {
    // biased toward the guardian and the new key so recovery cycles actually occur
    const sender = opts.sender || (R(10) < 7 ? 'guardian' : pick(['attacker', 'owner']));
    const candName = opts.candName || (R(2) ? 'newAuthW' : pick(['zero', 'owner', 'backup', 'guardian', 'authW']));
    const cand = candName === 'zero' ? ZERO : candName === 'newAuthW' ? keys.newAuthW.address : candName === 'authW' ? keys.authW.address : A(candName);
    const ok = !isZ(M.guardian) && eq(A(sender), M.guardian) && protectedOwner() && !isZ(cand)
      && !collide(A('owner'), cand, M.guardian, M.backup) && M.pending === null;
    await attempt('proposeRecovery', `by ${sender} new=${candName}`,
      () => token.connect(signers[sender]).proposeRecovery(A('owner'), cand, GAS), ok,
      async receipt => {
        // model: executeAfter = block timestamp + recoveryDelay << vetoCount (the contract's rule)
        const ts = await blockTs(receipt.blockNumber);
        M.pending = { auth: cand, executeAfter: ts + DELAY * 2 ** M.veto };
        stats.recoveriesProposed++;
      });
  }

  async function actCancel(opts = {}) {
    const r = R(10);
    const sender = opts.sender || (r < 4 ? 'owner' : r < 7 ? 'backup' : pick(['attacker', 'guardian', 'outsider']));
    let ok = false, vetoLimit = false;
    if (M.pending) {
      if (sender === 'owner') { ok = M.veto < VETO_CAP; vetoLimit = !ok; }
      else ok = !isZ(M.backup) && eq(A(sender), M.backup); // backup role is address-based, not name-based
    }
    await attempt('cancelRecovery', `by ${sender}`,
      () => token.connect(signers[sender]).cancelRecovery(A('owner'), GAS), ok,
      () => {
        if (sender === 'owner') M.veto++;
        if (sender === 'backup') stats.backupVetoes++;
        M.pending = null;
      });
    if (vetoLimit) stats.vetoLimitHits++;
  }

  async function actExecute() {
    const sender = pick(NAMES);
    const now = await chainNow();
    if (M.pending && Math.abs(M.pending.executeAfter - now) <= 120) { stats.skipped++; return; }
    const ok = M.pending !== null && now >= M.pending.executeAfter;
    await attempt('executeRecovery', `by ${sender}`,
      () => token.connect(signers[sender]).executeRecovery(A('owner'), GAS), ok,
      () => { M.auth = M.pending.auth; M.pending = null; M.veto = 0; stats.recoveriesExecuted++; });
  }

  // Directed griefing loop from the threat model: the guardian re-proposes and the wallet key vetoes,
  // repeated enough times to hit the veto cap. Each step is still checked against the model.
  async function actGriefLoop() {
    const rounds = 3 + R(3);
    for (let i = 0; i < rounds; i++) {
      if (M.pending === null) await actPropose({ sender: 'guardian', candName: 'newAuthW' });
      if (M.pending !== null) await actCancel({ sender: 'owner' });
    }
  }

  // v5 enrollment: the owner's wallet key submits, the candidate device signs the roles.
  async function actEnroll(opts = {}) {
    const sender = opts.sender || (R(10) < 7 ? 'owner' : pick(['attacker', 'guardian', 'deployer']));
    const authName = opts.authName || pick(['authW', 'newAuthW', 'zero']);
    const authAddr = authName === 'zero' ? ZERO : keys[authName].address;
    const gName = opts.gName || pick(['guardian', 'zero', 'owner', 'backup']);
    const bName = opts.bName || pick(['backup', 'zero', 'owner', 'guardian']);
    const gAddr = gName === 'zero' ? ZERO : A(gName);
    const bAddr = bName === 'zero' ? ZERO : A(bName);
    const signerName = opts.signer || (authName !== 'zero' && R(5) !== 0 ? authName : 'wrongW');
    const nonceOk = opts.nonceOk !== undefined ? opts.nonceOk : R(6) !== 0;
    const nonce = nonceOk ? M.nonce : M.nonce + 1n;
    const expired = opts.expired !== undefined ? opts.expired : R(8) === 0;
    const dl = BigInt((await chainNow()) + (expired ? -600 : 3600));
    const sig = await sigOf(keys[signerName], 'Enroll', { account: A('owner'), authenticator: authAddr, guardian: gAddr, backup: bAddr, nonce, deadline: dl });
    const c3 = (acct, cand, o1, o2) => eq(cand, acct) || eq(cand, o1) || eq(cand, o2);
    const rolesOk = !isZ(authAddr) && !c3(A('owner'), authAddr, gAddr, bAddr)
      && (isZ(gAddr) || !c3(A('owner'), gAddr, authAddr, bAddr))
      && (isZ(bAddr) || !c3(A('owner'), bAddr, authAddr, gAddr));
    const ok = !protectedOwner() && sender === 'owner' && eq(keys[signerName].address, authAddr) && nonceOk && !expired && rolesOk;
    await attempt('enroll', `by ${sender} auth=${authName} g=${gName} b=${bName} signer=${signerName}${expired ? ' EXPIRED' : ''}${nonceOk ? '' : ' BADNONCE'}`,
      () => token.connect(signers[sender]).enroll(authAddr, gAddr, bAddr, nonce, dl, sig, GAS), ok,
      () => { M.auth = authAddr; M.guardian = gAddr; M.backup = bAddr; M.nonce = nonce + 1n; M.pending = null; M.veto = 0; stats.enrollments = (stats.enrollments || 0) + 1; });
  }

  // Lifecycle: disable with the current device (back to Locked), then re-enroll with a fresh device.
  async function actLifecycle() {
    if (!isZ(M.auth)) {
      await signedAuthAction('auth', { sender: 'owner', newName: 'zero', signer: keyNameOf(M.auth), nonce: 'ok', dl: 'ok' });
    }
    if (isZ(M.auth)) {
      const authName = pick(['authW', 'newAuthW']);
      await actEnroll({ sender: 'owner', authName, signer: authName, gName: 'guardian', bName: 'backup', nonceOk: true, expired: false });
    }
  }

  async function actTime() {
    const s = pick([60, 3600, 86400, 3 * 86400, 9 * 86400]);
    await rpc('evm_increaseTime', [s]);
    await rpc('evm_mine', []);
    log(`time +${s}s`);
    await invariants('time');
  }

  // ---------- setup: fund actors, then force an early protected state so deep paths get exercised ----------
  try {
    // v5 setup: the owner enrolls (wallet key submits, device signs the roles), then funds the other actors.
    const edl = BigInt((await chainNow()) + 3600);
    const esig = await sigOf(keys.authW, 'Enroll', { account: A('owner'), authenticator: keys.authW.address, guardian: A('guardian'), backup: A('backup'), nonce: 0n, deadline: edl });
    await attempt('enroll', 'setup', () => token.connect(signers.owner).enroll(keys.authW.address, A('guardian'), A('backup'), 0n, edl, esig, GAS), true,
      () => { M.auth = keys.authW.address; M.guardian = A('guardian'); M.backup = A('backup'); M.nonce = 1n; });
    for (const n of ['guardian', 'backup', 'attacker', 'outsider', 'deployer']) {
      const dl = BigInt((await chainNow()) + 3600);
      const payload = { from: A('owner'), to: A(n), amount: ethers.parseEther('5000'), nonce: M.nonce, deadline: dl };
      const sig = await sigOf(keys.authW, 'SecureTransfer', payload);
      await attempt('secureTransfer', `setup owner->${n}`, () => token.connect(signers.owner).secureTransfer(payload.from, payload.to, payload.amount, payload.nonce, payload.deadline, sig, GAS), true,
        () => { M.nonce++; M.bal.owner -= payload.amount; M.bal[n] += payload.amount; });
    }

    const weights = [
      [actPlainTransfer, 10], [actApprove, 4], [actTransferFrom, 8], [actSecureTransfer, 26],
      [() => signedAuthAction('auth'), 7], [() => signedAuthAction('guardian'), 5], [() => signedAuthAction('backup'), 4],
      [actPropose, 14], [actCancel, 14], [actExecute, 8], [actTime, 6], [actGriefLoop, 6], [actEnroll, 6], [actLifecycle, 6],
    ];
    const total = weights.reduce((a, [, w]) => a + w, 0);
    for (let i = 0; i < steps; i++) {
      let r = R(total);
      for (const [fn, w] of weights) { if (r < w) { await fn(); break; } r -= w; }
    }
    return { ok: true, seed, stats, model: { protected: protectedOwner(), veto: M.veto, pending: !!M.pending } };
  } catch (e) {
    if (e instanceof Finding) return { ok: false, seed, error: e.message, stats, trace };
    return { ok: false, seed, error: 'exception: ' + (e.stack || e.message).slice(0, 400), stats, trace };
  }
}

module.exports = { campaign };

if (require.main === module) {
  const [, , mode = 'run', seedArg = '1', stepsArg = '300', file = '../../contracts/src/TwoFactorToken.sol'] = process.argv;
  (async () => {
    const src = fs.readFileSync(file, 'utf8');
    const r = await campaign({ src, seed: Number(seedArg), steps: Number(stepsArg) });
    console.log(JSON.stringify({ ok: r.ok, seed: r.seed, error: r.error || null, stats: r.stats, model: r.model || null }, (k, v) => typeof v === 'bigint' ? v.toString() : v, 2));
    if (!r.ok && r.trace) console.log('last actions:\n' + r.trace.slice(-12).join('\n'));
    process.exit(r.ok ? 0 : 1);
  })().catch(e => { console.error('HARNESS', e); process.exit(2); });
}
