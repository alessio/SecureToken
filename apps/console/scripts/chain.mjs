// Local test chain: anvil serving JSON-RPC, with the real v5 contract deployed by account 1 (the owner).
// The keys and mnemonic below are PUBLIC test values, well known from local-chain examples. Never send real value to them.
import testChain from '../../../tools/test-chain/index.cjs';
const { startAnvil } = testChain;
import { JsonRpcProvider, ContractFactory, Wallet, getAddress } from 'ethers';
import { compileToken, CHAIN_ID } from '../test/helpers.mjs';

// The mnemonic TEST_KEYS come from (m/44'/60'/0'/0/i). Public: never for real value.
export const TEST_MNEMONIC = 'myth like bonus scare over problem client lizard pioneer submit female collect';

export const TEST_KEYS = [
  '0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d',
  '0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1',
  '0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c',
  '0x646f1ce2fdad0e6deeeb5c7e8e5543bdde65e86029e2fd9fc169899c440a7913',
];

export async function startLocalChain(port = 8545) {
  const chain = await startAnvil({ chainId: CHAIN_ID, hardfork: 'shanghai', accounts: 4, balance: 1000, mnemonic: TEST_MNEMONIC, port });
  const { rpcUrl } = chain;
  const provider = new JsonRpcProvider(rpcUrl, CHAIN_ID, { staticNetwork: true });
  const accounts = (await provider.send('eth_accounts', [])).map(getAddress);
  const expected = TEST_KEYS.map((k) => new Wallet(k).address);
  if (accounts.join() !== expected.join()) {
    await chain.stop();
    throw new Error('the local chain\'s accounts are not the TEST_KEYS accounts');
  }
  const owner = accounts[1];
  const signer = await provider.getSigner(owner);
  const art = compileToken();
  const factory = new ContractFactory(art.abi, '0x' + art.evm.bytecode.object, signer);
  const token = await factory.deploy('TwoFactorToken', 'T2F', 10n ** 24n, 2 * 86400, { gasLimit: 8000000n });
  await token.waitForDeployment();
  return {
    rpcUrl, owner, ownerKey: TEST_KEYS[1], accounts, chainId: CHAIN_ID,
    token: getAddress(await token.getAddress()),
    stop: () => chain.stop(),
  };
}
