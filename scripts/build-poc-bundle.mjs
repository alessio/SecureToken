// Builds the PoC release bundle (#142): the console and the phone page for one public deployment, with the
// licences of the third-party code they ship and checksums over every file. Run `npm ci` first.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { buildSite, configFromRecord } from '../apps/console/scripts/site.mjs';
import { buildMobile } from '../apps/mobile-poc/build.mjs';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const PAGES = ['console', 'mobile-poc'];
const SUMS = 'SHA256SUMS';

// ethers' browser bundle holds code from the packages it depends on, so their licences go with it.
const ETHERS_DEPENDENCIES = [
  ['@noble/curves', 'noble-curves', 'LICENSE'],
  ['@noble/hashes', 'noble-hashes', 'LICENSE'],
  ['aes-js', 'aes-js', 'LICENSE.txt'],
  ['@adraffy/ens-normalize', 'adraffy-ens-normalize', 'LICENSE'],
];

/** The folder of package `name` as Node would find it from `from`. */
function packageDir(name, from) {
  for (let dir = from; ; dir = path.dirname(dir)) {
    const found = path.join(dir, 'node_modules', name);
    if (fs.existsSync(path.join(found, 'package.json'))) return found;
    if (dir === path.dirname(dir)) throw new Error(`${name} is not installed: run npm ci`);
  }
}

/** [source file, name in licences/] for the repository and every third-party package in the bundle. */
function licenceFiles() {
  const ethers = packageDir('ethers', root);
  return [
    [path.join(root, 'LICENSE'), 'LICENSE'],
    [path.join(ethers, 'LICENSE.md'), 'ethers.LICENSE.md'],
    [path.join(packageDir('qr-creator', root), 'LICENSE'), 'qr-creator.LICENSE'],
    ...ETHERS_DEPENDENCIES.map(([name, slug, file]) =>
      [path.join(packageDir(name, ethers), file), `${slug}.${file}`]),
  ];
}

const isEmptyOrAbsent = (dir) => !fs.existsSync(dir)
  || (fs.statSync(dir).isDirectory() && fs.readdirSync(dir).length === 0);

/** Writes SHA256SUMS over every file under `dir`, sorted by path, as `sha256sum --check --strict` reads it. */
function writeSums(dir) {
  const lines = fs.readdirSync(dir, { recursive: true })
    .map((file) => file.split(path.sep).join('/'))
    .filter((file) => !fs.statSync(path.join(dir, file)).isDirectory())
    .sort()
    .map((file) => `${createHash('sha256').update(fs.readFileSync(path.join(dir, file))).digest('hex')}  ${file}\n`);
  fs.writeFileSync(path.join(dir, SUMS), lines.join(''));
}

/**
 * Builds the bundle for a deployment record (deployments/README.md) into `outDir`, which must be missing or
 * empty. Throws before writing for a bad record or an `outDir` that holds anything. Returns outDir.
 */
export async function buildBundle({ record, outDir }) {
  const config = configFromRecord(record);
  const out = path.resolve(outDir);
  if (!isEmptyOrAbsent(out)) throw new Error(`${out} exists and is not an empty directory`);
  const licences = licenceFiles();
  execFileSync(process.execPath, [path.join(root, 'apps', 'console', 'web', 'build.mjs')], { stdio: 'pipe' });
  buildSite(path.join(out, 'console'), config);
  buildMobile(path.join(out, 'mobile-poc'), config);
  for (const page of PAGES) {
    const dir = path.join(out, page, 'licences');
    fs.mkdirSync(dir);
    for (const [source, name] of licences) fs.copyFileSync(source, path.join(dir, name));
  }
  writeSums(out);
  return out;
}

const USAGE = 'usage: node scripts/build-poc-bundle.mjs --record <file> --out <dir>';

/** Exit codes: 0 built, 1 bad record, 2 usage, an unreadable file or an --out that is not empty. */
async function main(argv) {
  const fail = (code, message) => {
    console.error(`error: ${message}`);
    return code;
  };
  let values;
  try {
    ({ values } = parseArgs({ args: argv, options: { record: { type: 'string' }, out: { type: 'string' } } }));
  } catch (e) {
    return fail(2, `${e.message}\n${USAGE}`);
  }
  if (!values.record || !values.out) return fail(2, USAGE);

  let text, record;
  try {
    text = fs.readFileSync(values.record, 'utf8');
  } catch (e) {
    return fail(2, `cannot read --record: ${e.message}`);
  }
  try {
    record = JSON.parse(text);
    configFromRecord(record);   // only to tell a bad record (exit 1) from a failed build (exit 2)
  } catch (e) {
    return fail(1, `bad record ${values.record}: ${e.message}`);
  }
  try {
    const out = await buildBundle({ record, outDir: values.out });
    console.log(`built ${out}`);
    return 0;
  } catch (e) {
    return fail(2, e.message);
  }
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = await main(process.argv.slice(2));
}
