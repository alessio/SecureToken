// Builds a runnable site folder: the web app, the vendored browser dependencies, and a config for one deployment.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..');
const webDir = path.join(root, 'web');

/** Copies web/ and its vendored dependencies (build them first with `npm run web:build`) into outDir. */
export function buildSite(outDir, deployment) {
  fs.rmSync(outDir, { recursive: true, force: true });
  fs.mkdirSync(outDir, { recursive: true });
  for (const name of fs.readdirSync(webDir)) {
    if (name === 'build.mjs' || name === 'serve.mjs' || name === 'vendor') continue;
    fs.cpSync(path.join(webDir, name), path.join(outDir, name), { recursive: true });
  }
  fs.cpSync(path.join(webDir, 'vendor'), path.join(outDir, 'vendor'), { recursive: true });
  const config = `// Generated for a local test deployment. Not for production.
export const CONFIG = {
  chainId: ${deployment.chainId},
  chainName: 'Local 2FA test chain',
  rpcUrl: ${JSON.stringify(deployment.rpcUrl)},
  owner: ${JSON.stringify(deployment.owner)},
  token: ${JSON.stringify(deployment.token)},
  tokenMeta: { symbol: 'T2F', decimals: 18 },
  gas: 900000n,
};
`;
  fs.writeFileSync(path.join(outDir, 'config.js'), config);
  return outDir;
}

/** Minimal static file server for the built site. Refuses paths outside the site folder. */
export async function serveSite(dir, port) {
  const http = await import('node:http');
  const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };
  const server = http.createServer((req, res) => {
    const urlPath = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    const file = path.join(dir, urlPath === '/' ? 'index.html' : urlPath);
    if (!file.startsWith(dir) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      res.writeHead(404).end('not found');
      return;
    }
    res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  });
  await new Promise((resolve) => server.listen(port, resolve));
  return server;
}
