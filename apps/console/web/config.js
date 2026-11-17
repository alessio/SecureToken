// Deployment configuration. The test site generator writes the real values (scripts/site.mjs).
export const CONFIG = {
  chainId: 1337,
  rpcUrl: 'http://127.0.0.1:8545',
  owner: '0x0000000000000000000000000000000000000000',   // the account that deployed the token and holds the supply
  token: '0x0000000000000000000000000000000000000000',
  tokenMeta: { symbol: 'T2F', decimals: 18 },
  gas: 900000n,
};
