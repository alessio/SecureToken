// Copies the browser dependencies into web/vendor. Run once before serving: node web/build.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..');
const vendor = path.join(here, 'vendor');
fs.rmSync(vendor, { recursive: true, force: true });
fs.mkdirSync(vendor, { recursive: true });
// ethers' single-file browser bundle (no Node-only imports). lib.esm pulls in node:http and fails in browsers.
fs.mkdirSync(path.join(vendor, 'ethers'), { recursive: true });
fs.copyFileSync(path.join(root, '..', '..', 'node_modules', 'ethers', 'dist', 'ethers.js'), path.join(vendor, 'ethers', 'index.js'));
fs.mkdirSync(path.join(vendor, 'qr'), { recursive: true });
fs.copyFileSync(path.join(root, '..', '..', 'node_modules', 'qr-creator', 'dist', 'qr-creator.es6.min.js'), path.join(vendor, 'qr', 'qr-creator.js'));
fs.cpSync(path.join(root, 'src'), path.join(vendor, 'console'), { recursive: true, filter: (p) => !p.endsWith('build-abi.mjs') });
console.log('web/vendor ready');
