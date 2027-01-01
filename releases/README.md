# Releases

One folder per release, named by its version tag (`v0.1.0-testnet`, ...). A release is a commit, a tag, and the files here. Nothing in this folder is generated at build time; files are copied in on purpose and checked by their checksums.

```
releases/
  _template/            copy this to start a release
  v0.1.0-testnet/
    RELEASE.md          notes, checklist, deployment links
    artefacts/          ABI, standard-JSON input, bytecode, SHA256SUMS
  v0.2.0-poc/
    RELEASE.md          notes, checklist, known limits, the owner's smoke test
    bundle/             the console and the phone page, their licences, SHA256SUMS
```

Rules:

- A folder is named `v` and three numbers, then optionally `-`, one lower-case word and a number: `v0.2.0`, `v0.1.0-testnet`, `v1.10.0-rc.1`. No number is longer than 4 digits and no word longer than 16 letters. `deploy_tool.py check` and `record build --release` refuse any other name.
- Every release note starts with the notice: **research code, not audited, testnet only**, until an independent audit is complete (#15).
- The checklist is `skills/best-practice/SKILL.md` "Release checklist". Tick each item with evidence (CI run, PR, issue).
- `artefacts/` holds only these five files, written by `tools/deploy` from the build (raw build output stays in the top-level `artefacts/`, gitignored):
  - `TwoFactorToken.abi.json`;
  - `TwoFactorToken.standard-input.json`: the standard-JSON compiler input, with the sources inline;
  - `TwoFactorToken.bytecode.hex`: the creation code, `0x` plus lower-case hex;
  - `TwoFactorToken.deployed-bytecode.hex`: the runtime code as compiled, with the immutables still zero (the on-chain code differs at the immutable references; the explorer handles that when it verifies);
  - `SHA256SUMS` over the other four.
- Write them with `python3 tools/deploy/deploy_tool.py artefacts export --artifact contracts/out/TwoFactorToken.sol/TwoFactorToken.json --project contracts --out <empty dir>` after `forge build`, and copy the folder to `releases/<version>/artefacts/`. Check with `python3 tools/deploy/deploy_tool.py artefacts verify --dir releases/<version>/artefacts --solc <solc 0.8.24>` (it recompiles the standard-JSON input and compares both bytecodes) and `cd releases/<version>/artefacts && sha256sum --check --strict SHA256SUMS`.
- `bundle/` holds the static pages of a proof-of-concept release, built for one deployment by `node scripts/build-poc-bundle.mjs --record <record> --out <empty dir>` after `npm ci`. Its `SHA256SUMS` covers every other file in it. The `poc-bundle` job checks the committed files but does not rebuild them, because the apps change after a release. The reviewer of the release rebuilds the bundle once and compares it. A release that ships no new contract has no `artefacts/`.
- CI runs `tools/deploy/deploy_tool.py check` on every pull request, and its `deps` job recompiles every committed release's artefacts.
- Each deployment of a release has a record in `deployments/<network>/` that names the release.
- A change to a signed type, the EIP-712 domain or a nonce rule is a breaking release (new minor version before 1.0).

See the `testnet-deployment` and `development-flow` skills.
