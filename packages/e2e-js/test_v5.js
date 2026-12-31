// End-to-end checks for TwoFactorToken v5 on a local anvil chain (tools/test-chain), with EIP-712 signing in JS.
// Covers: locked accounts, device-signed enrollment, signed transfers (replay, tamper, expiry, high-s),
// device-signed role changes, disable and re-enrollment, and guardian recovery with the veto budget.
const solc = require('solc'), fs = require('fs'), path = require('path');
const { ethers } = require('ethers');
const { startAnvil } = require(path.join(__dirname, '..', '..', 'tools', 'test-chain', 'index.cjs'));

const SRC = path.join(__dirname, '..', '..', 'contracts', 'src', 'TwoFactorToken.sol');
const out = JSON.parse(solc.compile(JSON.stringify({
  language: 'Solidity',
  sources: { 'TwoFactorToken.sol': { content: fs.readFileSync(SRC, 'utf8') } },
  settings: { outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } }
}), { import: p => ({ contents: fs.readFileSync(path.join(__dirname, '..', '..', 'node_modules', p), 'utf8') }) }));
const art = out.contracts['TwoFactorToken.sol'].TwoFactorToken;

const CHAIN_ID = 1337, DAY = 86400, GAS = { gasLimit: 900000n };
let provider0, provider;   // the chain and its ethers provider, set at the start of the main function
const rpc = (m, p = []) => provider0.request({ method: m, params: p });
const now = async () => parseInt((await rpc('eth_getBlockByNumber', ['latest', false])).timestamp, 16);
const travel = async s => { await rpc('evm_increaseTime', [s]); await rpc('evm_mine', []); };

let passed = 0, failed = 0;
const check = (name, cond, detail = '') => {
  if (cond) { passed++; console.log('  PASS', name); }
  else { failed++; console.log('  FAIL', name, detail); }
};
// ethers also reports a failed eth_call request as CALL_EXCEPTION. A real revert has a receipt or revert data.
const isRevert = e => e.code === 'CALL_EXCEPTION' && (e.receipt != null || e.data != null);
// A revert is either thrown at send, or mined with status 0 (ethers throws CALL_EXCEPTION on wait()).
async function reverts(name, send) {
  let ok = false, detail = '';
  try { const tx = await send(); await tx.wait(); detail = '(succeeded)'; }
  catch (e) {
    if (isRevert(e)) ok = true;
    else detail = '(harness error) ' + String(e.message).slice(0, 160);
  }
  check(name, ok, detail);
}

(async () => {
  provider0 = await startAnvil({ chainId: CHAIN_ID, hardfork: 'shanghai', accounts: 8, balance: 1000 });
  provider = new ethers.BrowserProvider(provider0);
  const S = await Promise.all([0, 1, 2, 3, 4, 5].map(i => provider.getSigner(i)));
  const [, owner, guardian, attacker, backup, alice] = S;
  const A = {
    owner: await owner.getAddress(), guardian: await guardian.getAddress(), attacker: await attacker.getAddress(),
    backup: await backup.getAddress(), alice: await alice.getAddress(),
  };
  const devA = ethers.Wallet.createRandom(), devB = ethers.Wallet.createRandom(), wrong = ethers.Wallet.createRandom();

  // The owner deploys, so it holds the supply. Plain transfer is disabled, so distribution goes through secureTransfer.
  const factory = new ethers.ContractFactory(art.abi, '0x' + art.evm.bytecode.object, owner);
  const token = await factory.deploy('TwoFactorToken', 'T2F', ethers.parseEther('1000000'), 2 * DAY, { gasLimit: 8000000n });
  await token.waitForDeployment();
  const domain = { name: 'TwoFactorToken', version: '1', chainId: CHAIN_ID, verifyingContract: await token.getAddress() };
  const T = {
    Enroll: [{name:'account',type:'address'},{name:'authenticator',type:'address'},{name:'guardian',type:'address'},{name:'backup',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
    SecureTransfer: [{name:'from',type:'address'},{name:'to',type:'address'},{name:'amount',type:'uint256'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
    SetAuthenticator: [{name:'account',type:'address'},{name:'newAuthenticator',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
    SetGuardian: [{name:'account',type:'address'},{name:'newGuardian',type:'address'},{name:'nonce',type:'uint256'},{name:'deadline',type:'uint256'}],
  };
  const sign = (wallet, type, value) => wallet.signTypedData(domain, { [type]: T[type] }, value);
  const ZERO = ethers.ZeroAddress;
  const later = async (h = 3600) => (await now()) + h;
  const c = (signer) => token.connect(signer);

  console.log('\n[1] A new account is Locked');
  await reverts('owner plain transfer reverts while Locked', async () => c(owner).transfer(A.alice, 1n, GAS));
  await reverts('owner secureTransfer reverts while Locked', async () => c(owner).secureTransfer(A.owner, A.alice, 1n, 0, await later(), '0x', GAS));

  console.log('\n[2] Enrollment');
  const enrollDl = await later(30 * DAY);
  const enrollSig = await sign(devA, 'Enroll', { account: A.owner, authenticator: devA.address, guardian: A.guardian, backup: A.backup, nonce: 0n, deadline: enrollDl });
  await reverts('another account submitting the owner\'s device signature is rejected',
    async () => c(attacker).enroll(devA.address, A.guardian, A.backup, 0, enrollDl, enrollSig, GAS));
  const wrongSig = await sign(wrong, 'Enroll', { account: A.owner, authenticator: devA.address, guardian: A.guardian, backup: A.backup, nonce: 0n, deadline: enrollDl });
  await reverts('a signature from a different key is rejected',
    async () => c(owner).enroll(devA.address, A.guardian, A.backup, 0, enrollDl, wrongSig, GAS));
  await (await c(owner).enroll(devA.address, A.guardian, A.backup, 0, enrollDl, enrollSig, GAS)).wait();
  check('owner enrolled with device, guardian and backup',
    (await token.authenticatorOf(A.owner)) === devA.address && (await token.guardianOf(A.owner)) === A.guardian
    && (await token.backupOf(A.owner)) === A.backup);
  await reverts('enrolled account cannot enroll again', async () => c(owner).enroll(devB.address, A.guardian, A.backup, 1, enrollDl, '0x', GAS));
  await reverts('plain transfer reverts after enrollment', async () => c(owner).transfer(A.alice, 1n, GAS));

  console.log('\n[3] Device-signed transfers');
  const t1 = { from: A.owner, to: A.alice, amount: ethers.parseEther('100'), nonce: 1n, deadline: await later() };
  const sig1 = await sign(devA, 'SecureTransfer', t1);
  await (await c(attacker).secureTransfer(t1.from, t1.to, t1.amount, t1.nonce, t1.deadline, sig1, GAS)).wait();
  check('device-signed transfer succeeds; the locked recipient received tokens',
    (await token.balanceOf(A.alice)) === t1.amount);
  await reverts('replay of the same signed transfer is rejected',
    async () => c(attacker).secureTransfer(t1.from, t1.to, t1.amount, t1.nonce, t1.deadline, sig1, GAS));

  const t2 = { ...t1, nonce: 2n, deadline: await later() };
  const sig2 = await sign(devA, 'SecureTransfer', t2);
  await reverts('amount changed by a relayer is rejected',
    async () => c(attacker).secureTransfer(t2.from, t2.to, ethers.parseEther('999'), t2.nonce, t2.deadline, sig2, GAS));
  await reverts('recipient changed by a relayer is rejected',
    async () => c(attacker).secureTransfer(t2.from, A.attacker, t2.amount, t2.nonce, t2.deadline, sig2, GAS));

  const t3 = { ...t2, deadline: (await now()) - 60 };
  const sig3 = await sign(devA, 'SecureTransfer', t3);
  await reverts('expired signature is rejected',
    async () => c(attacker).secureTransfer(t3.from, t3.to, t3.amount, t3.nonce, t3.deadline, sig3, GAS));

  const N = BigInt('0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141');
  const p = ethers.Signature.from(sig2);
  const highS = '0x' + p.r.slice(2) + (N - BigInt(p.s)).toString(16).padStart(64, '0') + (p.v === 27 ? '1c' : '1b');
  await reverts('high-s form of a valid signature is rejected',
    async () => c(attacker).secureTransfer(t2.from, t2.to, t2.amount, t2.nonce, t2.deadline, highS, GAS));
  await (await c(attacker).secureTransfer(t2.from, t2.to, t2.amount, t2.nonce, t2.deadline, sig2, GAS)).wait();
  check('the untampered original succeeds exactly once',
    (await token.balanceOf(A.alice)) === t1.amount + t2.amount);

  console.log('\n[4] Device-signed role changes');
  const gdl = await later();
  await reverts('guardian change without the device signature is rejected',
    async () => c(owner).setGuardian(A.owner, A.attacker, 3, gdl, await sign(wrong, 'SetGuardian', { account: A.owner, newGuardian: A.attacker, nonce: 3n, deadline: gdl }), GAS));
  await (await c(owner).setGuardian(A.owner, A.guardian, 3, gdl, await sign(devA, 'SetGuardian', { account: A.owner, newGuardian: A.guardian, nonce: 3n, deadline: gdl }), GAS)).wait();
  check('guardian re-set with the device signature', (await token.guardianOf(A.owner)) === A.guardian);

  console.log('\n[5] Disable returns to Locked; re-enrollment needs a fresh device signature');
  const ddl = await later();
  await (await c(owner).setAuthenticator(A.owner, ZERO, 4, ddl, await sign(devA, 'SetAuthenticator', { account: A.owner, newAuthenticator: ZERO, nonce: 4n, deadline: ddl }), GAS)).wait();
  check('account is Locked again after disable', (await token.authenticatorOf(A.owner)) === ZERO);
  const t4 = { from: A.owner, to: A.alice, amount: 1n, nonce: 5n, deadline: await later() };
  await reverts('transfer signed by the old device is rejected while Locked',
    async () => c(owner).secureTransfer(t4.from, t4.to, t4.amount, t4.nonce, t4.deadline, sig2, GAS));
  await reverts('old enrollment signature cannot be replayed after disable',
    async () => c(owner).enroll(devA.address, A.guardian, A.backup, 0, enrollDl, enrollSig, GAS));
  const e2dl = await later(30 * DAY);
  const e2 = await sign(devB, 'Enroll', { account: A.owner, authenticator: devB.address, guardian: A.guardian, backup: A.backup, nonce: 5n, deadline: e2dl });
  await (await c(owner).enroll(devB.address, A.guardian, A.backup, 5, e2dl, e2, GAS)).wait();
  check('re-enrolled with the new device', (await token.authenticatorOf(A.owner)) === devB.address);

  console.log('\n[6] Guardian recovery with the veto budget');
  const propose = () => c(guardian).proposeRecovery(A.owner, devA.address, GAS);
  await reverts('attacker cannot propose recovery', async () => c(attacker).proposeRecovery(A.owner, devA.address, GAS));
  await (await propose()).wait();
  for (let i = 1; i <= 3; i++) {
    await (await c(owner).cancelRecovery(A.owner, GAS)).wait();
    check(`owner veto ${i} accepted`, (await token.vetoCount(A.owner)) === BigInt(i));
    if (i < 3) await (await propose()).wait();
  }
  await (await propose()).wait();   // now the wait is 8x
  await reverts('fourth wallet-key veto is refused', async () => c(owner).cancelRecovery(A.owner, GAS));
  await reverts('attacker cannot veto', async () => c(attacker).cancelRecovery(A.owner, GAS));
  check('pending recovery survives refused vetoes', (await token.pendingRecovery(A.owner)).newAuthenticator === devA.address);
  await (await c(backup).cancelRecovery(A.owner, GAS)).wait();
  check('backup key vetoes without a limit', (await token.pendingRecovery(A.owner)).newAuthenticator === ZERO);
  check('backup veto leaves the wallet-key count at 3', (await token.vetoCount(A.owner)) === 3n);

  await (await propose()).wait();
  const ex = (await token.pendingRecovery(A.owner)).executeAfter;
  await travel(Number(ex) - (await now()) + 3600);   // the wait is 8x = 16 days after three vetoes
  check('recovery is past its 8x wait', BigInt(await now()) >= ex);
  await (await c(attacker).executeRecovery(A.owner, GAS)).wait();
  check('anyone can execute after the wait; device replaced', (await token.authenticatorOf(A.owner)) === devA.address);
  check('veto budget reset after execution', (await token.vetoCount(A.owner)) === 0n);
  await reverts('old device (devB) no longer signs transfers',
    async () => c(attacker).secureTransfer(A.owner, A.alice, 1n, await token.nonces(A.owner), await later(), await sign(devB, 'SecureTransfer', { from: A.owner, to: A.alice, amount: 1n, nonce: await token.nonces(A.owner), deadline: await later() }), GAS));

  console.log(`\nResult: ${passed} passed, ${failed} failed`);
  await provider0.stop();
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error('HARNESS ERROR', e); process.exit(2); });
