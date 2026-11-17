// Starts the whole local test stack and keeps it running: chain, token, site.
// Open the console at http://localhost:8080/?testwallet=1 and the phone at http://localhost:8080/phone.html
import os from 'node:os';
import path from 'node:path';
import { startLocalChain } from './chain.mjs';
import { buildSite, serveSite } from './site.mjs';

const PORT = Number(process.env.PORT || 8080);
const chain = await startLocalChain(8545);
const siteDir = path.join(os.tmpdir(), 'twofa-site');
buildSite(siteDir, chain);
await serveSite(siteDir, PORT);
console.log(`chain   ${chain.rpcUrl}  chainId ${chain.chainId}`);
console.log(`token   ${chain.token}`);
console.log(`owner   ${chain.owner}`);
console.log(`owner key (PUBLIC TEST KEY, for importing into a test wallet): ${chain.ownerKey}`);
console.log(`console http://localhost:${PORT}/?testwallet=1`);
console.log(`phone   http://localhost:${PORT}/phone.html`);
console.log('Press Ctrl-C to stop.');
