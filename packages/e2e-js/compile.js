const solc = require('solc');
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync('../../contracts/src/TwoFactorToken.sol', 'utf8');
const input = {
  language: 'Solidity',
  sources: { 'TwoFactorToken.sol': { content: src } },
  settings: { outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } }
};
function findImports(p) {
  const f = path.join('..', '..', 'node_modules', p);
  if (fs.existsSync(f)) return { contents: fs.readFileSync(f, 'utf8') };
  return { error: 'not found: ' + p };
}
const out = JSON.parse(solc.compile(JSON.stringify(input), { import: findImports }));
const errs = (out.errors || []).filter(e => e.severity === 'error');
const warns = (out.errors || []).filter(e => e.severity !== 'error');
console.log('errors:', errs.length, 'warnings:', warns.length);
errs.forEach(e => console.log(e.formattedMessage));
warns.forEach(w => console.log('WARN:', w.message.split('\n')[0]));
if (!errs.length) console.log('bytecode bytes:', out.contracts['TwoFactorToken.sol'].TwoFactorToken.evm.bytecode.object.length / 2);
