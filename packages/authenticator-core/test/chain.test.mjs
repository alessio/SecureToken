// End-to-end: the reference core signs EIP-712 messages, and the real contract (v5) must accept or reject them.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import solc from 'solc';
import { ethers } from 'ethers';
import testChain from '../../../tools/test-chain/index.cjs';
const { startAnvil } = testChain;
import { signRequest, deviceAddress } from '../src/core.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const CONTRACT_PATH = path.join(here, '..', '..', '..', 'contracts', 'src', 'TwoFactorToken.sol');
const DEVICE_KEY = '0x' + '11'.repeat(32);
const GAS = { gasLimit: 900000n };

function compile() {
  const src = fs.readFileSync(CONTRACT_PATH, 'utf8');
  const out = JSON.parse(solc.compile(JSON.stringify({
    language: 'Solidity',
    sources: { 'TwoFactorToken.sol': { content: src } },
    settings: { outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } },
  }), { import: (p) => ({ contents: fs.readFileSync(path.join(here, '..', '..', '..', 'node_modules', p), 'utf8') }) }));
  const errs = (out.errors || []).filter((e) => e.severity === 'error');
  assert.equal(errs.length, 0, errs.map((e) => e.formattedMessage).join('\n'));
  return out.contracts['TwoFactorToken.sol'].TwoFactorToken;
}

let provider0, provider, token, owner, guardian, backup, attacker, tokenAddr, chainId;

before(async () => {
  const art = compile();
  provider0 = await startAnvil({ chainId: 1337, hardfork: 'shanghai', accounts: 6, balance: 1000 });
  provider = new ethers.BrowserProvider(provider0);
  const s = await Promise.all([0, 1, 2, 3].map((i) => provider.getSigner(i)));
  [owner, guardian, backup, attacker] = s;
  const factory = new ethers.ContractFactory(art.abi, '0x' + art.evm.bytecode.object, owner);
  token = await factory.deploy('TwoFactorToken', 'T2F', ethers.parseEther('1000000'), 2 * 86400, { gasLimit: 8000000n });
  await token.waitForDeployment();
  tokenAddr = await token.getAddress();
  chainId = 1337;
});

after(() => provider0?.stop());

const chainNow = async () => parseInt((await provider0.request({ method: 'eth_getBlockByNumber', params: ['latest', false] })).timestamp, 16);
const policyNow = async () => ({
  now: await chainNow(),
  chains: { [chainId]: { contracts: [tokenAddr], tokens: { [tokenAddr]: { symbol: 'T2F', decimals: 18 } } } },
});
const domainFor = () => ({ name: 'TwoFactorToken', version: '1', chainId, verifyingContract: tokenAddr });
const ownerAddr = () => owner.getAddress();

test('the core signs Enroll and the contract enrolls the owner', async () => {
  const now = await policyNow();
  const deviceAddr = deviceAddress(DEVICE_KEY);
  const guardianAddr = await guardian.getAddress();
  const backupAddr = await backup.getAddress();
  const req = {
    domain: domainFor(), primaryType: 'Enroll',
    message: { account: await ownerAddr(), authenticator: deviceAddr, guardian: guardianAddr, backup: backupAddr, nonce: '0', deadline: String(now.now + 1800) },
  };
  const out = signRequest(req, now, DEVICE_KEY);
  assert.equal(out.ok, true, out.errors?.join('; '));
  await (await token.connect(owner).enroll(deviceAddr, guardianAddr, backupAddr, 0, now.now + 1800, out.signature, GAS)).wait();
  assert.equal((await token.authenticatorOf(await ownerAddr())).toLowerCase(), deviceAddr.toLowerCase());
});

test('the core signs a transfer and the contract moves the tokens', async () => {
  // fund the account first: the owner holds the supply, so send 100 tokens to the attacker address
  // using the core's signature (the account is enrolled from the previous test)
  const now = await policyNow();
  const from = await ownerAddr(), to = await attacker.getAddress();
  const nonce = await token.nonces(from);
  const req = {
    domain: domainFor(), primaryType: 'SecureTransfer',
    message: { from, to, amount: ethers.parseEther('100').toString(), nonce: nonce.toString(), deadline: String(now.now + 600) },
  };
  const out = signRequest(req, now, DEVICE_KEY);
  assert.equal(out.ok, true, out.errors?.join('; '));
  assert.equal(out.lines[0], 'Send 100.0 T2F');
  await (await token.connect(attacker).secureTransfer(from, to, ethers.parseEther('100'), nonce, now.now + 600, out.signature, GAS)).wait();
  assert.equal(await token.balanceOf(to), ethers.parseEther('100'));
});

test('a relayer that changes the amount after signing is rejected by the contract', async () => {
  const now = await policyNow();
  const from = await ownerAddr(), to = await attacker.getAddress();
  const nonce = await token.nonces(from);
  const req = {
    domain: domainFor(), primaryType: 'SecureTransfer',
    message: { from, to, amount: ethers.parseEther('5').toString(), nonce: nonce.toString(), deadline: String(now.now + 600) },
  };
  const out = signRequest(req, now, DEVICE_KEY);
  await assert.rejects(
    token.connect(attacker).secureTransfer(from, to, ethers.parseEther('50'), nonce, now.now + 600, out.signature, GAS).then((tx) => tx.wait()),
  );
  assert.equal(await token.balanceOf(to), ethers.parseEther('100'), 'balance must be unchanged');
});

test('a replayed transfer is rejected by the contract', async () => {
  const now = await policyNow();
  const from = await ownerAddr(), to = await attacker.getAddress();
  const nonce = await token.nonces(from);
  const req = {
    domain: domainFor(), primaryType: 'SecureTransfer',
    message: { from, to, amount: ethers.parseEther('1').toString(), nonce: nonce.toString(), deadline: String(now.now + 600) },
  };
  const out = signRequest(req, now, DEVICE_KEY);
  await (await token.connect(attacker).secureTransfer(from, to, ethers.parseEther('1'), nonce, now.now + 600, out.signature, GAS)).wait();
  await assert.rejects(
    token.connect(attacker).secureTransfer(from, to, ethers.parseEther('1'), nonce, now.now + 600, out.signature, GAS).then((tx) => tx.wait()),
  );
});

test('the core refuses to sign a transfer for another chain, so nothing reaches the contract', async () => {
  const now = await policyNow();
  const req = {
    domain: { ...domainFor(), chainId: 1 }, primaryType: 'SecureTransfer',
    message: { from: await ownerAddr(), to: await attacker.getAddress(), amount: '1', nonce: '0', deadline: String(now.now + 600) },
  };
  assert.equal(signRequest(req, now, DEVICE_KEY).ok, false);
});
