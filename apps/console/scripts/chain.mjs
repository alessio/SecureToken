// Local test chain: ganache serving JSON-RPC, with the real v5 contract deployed by account 1 (the owner).
// The keys below are PUBLIC test keys, well known from ganache and Hardhat examples. Never send real value to them.
import ganache from 'ganache';
import { JsonRpcProvider, ContractFactory, getAddress } from 'ethers';
import { compileToken, CHAIN_ID } from '../test/helpers.mjs';

export const TEST_KEYS = [
  '0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d',
  '0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1',
  '0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c',
  '0x646f1ce2fdad0e6deeeb5c7e8e5543bdde65e86029e2fd9fc169899c440a7913',
];

export async function startLocalChain(port = 8545) {
  const server = ganache.server({
    chain: { chainId: CHAIN_ID },
    wallet: { accounts: TEST_KEYS.map((k) => ({ secretKey: k, balance: 1000 * 1e18 })) },
    logging: { quiet: true },
  });
  await server.listen(port);
  const rpcUrl = `http://127.0.0.1:${port}`;
  const provider = new JsonRpcProvider(rpcUrl, CHAIN_ID, { staticNetwork: true });
  const accounts = (await provider.send('eth_accounts', [])).map(getAddress);
  const owner = accounts[1];
  const signer = await provider.getSigner(owner);
  const art = compileToken();
  const factory = new ContractFactory(art.abi, '0x' + art.evm.bytecode.object, signer);
  const token = await factory.deploy('TwoFactorToken', 'T2F', 10n ** 24n, 2 * 86400, { gasLimit: 8000000n });
  await token.waitForDeployment();
  return {
    rpcUrl, owner, ownerKey: TEST_KEYS[1], accounts, chainId: CHAIN_ID,
    token: getAddress(await token.getAddress()),
    stop: () => server.close(),
  };
}
