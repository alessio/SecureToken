// Builds the static phone app: the page, a config.js for one deployment, and the vendored browser modules.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const APP_FILES = ['index.html', 'app.mjs', 'vault.mjs', 'policy.mjs', 'qr.mjs', 'manifest.webmanifest', 'icon.svg'];

function text(value, name) {
  if (typeof value !== 'string') throw new Error(`config.${name} must be a string`);
  return JSON.stringify(value);
}

function integer(value, name) {
  if (!Number.isSafeInteger(value) || value < 0) throw new Error(`config.${name} must be a non-negative integer`);
  return String(value);
}

function configSource(config) {
  const optional = (value, name) => (value === null ? 'null' : text(value, name));
  if (typeof config.gas !== 'bigint' || config.gas < 0n) throw new Error('config.gas must be a non-negative bigint');
  return `// The one deployment this build signs for. Written by build.mjs.
export const CONFIG = {
  chainId: ${integer(config.chainId, 'chainId')},
  chainName: ${text(config.chainName, 'chainName')},
  rpcUrl: ${optional(config.rpcUrl, 'rpcUrl')},
  owner: ${optional(config.owner, 'owner')},
  token: ${text(config.token, 'token')},
  tokenMeta: { name: ${text(config.tokenMeta.name, 'tokenMeta.name')}, symbol: ${text(config.tokenMeta.symbol, 'tokenMeta.symbol')}, decimals: ${integer(config.tokenMeta.decimals, 'tokenMeta.decimals')} },
  gas: ${config.gas}n,
};
`;
}

/** Writes the app for `config` into `outDir`, which must be missing or empty. Returns outDir. */
export function buildMobile(outDir, config) {
  if (fs.existsSync(outDir) && fs.readdirSync(outDir).length) throw new Error(`${outDir} is not empty`);
  const source = configSource(config);
  const vendor = path.join(outDir, 'vendor');
  fs.mkdirSync(vendor, { recursive: true });
  for (const name of APP_FILES) fs.copyFileSync(path.join(here, name), path.join(outDir, name));
  fs.writeFileSync(path.join(outDir, 'config.js'), source);
  // Each package's browser bundle sits beside the entry point that Node resolves.
  fs.copyFileSync(path.join(path.dirname(require.resolve('ethers')), '..', 'dist', 'ethers.js'), path.join(vendor, 'ethers.js'));
  fs.copyFileSync(path.join(path.dirname(require.resolve('qr-creator')), 'qr-creator.es6.min.js'), path.join(vendor, 'qr-creator.es6.min.js'));
  const core = path.dirname(require.resolve('two-factor-authenticator-core/core.mjs'));
  fs.cpSync(core, path.join(vendor, 'authenticator-core'), { recursive: true });
  return outDir;
}
