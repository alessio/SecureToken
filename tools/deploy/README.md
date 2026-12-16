# tools/deploy

Deployment records and release artefacts (D1.2, #66). Python 3.11 or later, standard library only, the same shape as `tools/ci`, `tools/import` and `tools/deps`. It reads files and runs `solc`; it never contacts a network.

**What it never touches.** No environment variable, no secret file, no forge `cache/` folder (forge keeps the RPC URL there), no keystore, no key and no URL. The CLI has no option that takes one, and a test (`tests/test_secrets.py`) scans every module for them. The only child process is the `solc` you name. It runs in `/` with an empty environment and with `--no-import-callback`: running in `/` alone does not stop solc reading files that the standard input names in `urls` or imports, and its parse errors quote what it read. Nothing is read or written through a symlink: `check`, `sums` and `artefacts` report or refuse a link (records, network and release folders, `RELEASE.md`, `artefacts/`, `SHA256SUMS`, the hex files, an `--out` folder; a trailing slash does not hide a link). `SHA256SUMS` is split on `\n` only and every pattern is matched in full, so what `sha256sum --check --strict` rejects is rejected here too.

```sh
python3 tools/deploy/deploy_tool.py record build --broadcast PATH --artifact PATH --network sepolia --release v0.1.0-testnet --commit <40-digit sha> [--out PATH]
python3 tools/deploy/deploy_tool.py check [--repo DIR]
python3 tools/deploy/deploy_tool.py artefacts export --artifact contracts/out/TwoFactorToken.sol/TwoFactorToken.json --project contracts --out DIR [--repo DIR]
python3 tools/deploy/deploy_tool.py artefacts verify --dir DIR --solc PATH
python3 tools/deploy/deploy_tool.py sums write DIR
python3 tools/deploy/deploy_tool.py sums check DIR
```

| Command | Does | Exit |
|---|---|---|
| `record build` | prints (or writes) the record of the one `TwoFactorToken` CREATE in forge's `run-latest.json`; refuses a run that holds any other CREATE (stricter than the spec's "one TwoFactorToken CREATE"); never overwrites `--out` | 0 ok, 2 bad input |
| `check` | every `deployments/<network>/*.json` and every `releases/<v>/` (not `_template`), one problem per line | 0 none, 1 problems, 2 unusable |
| `artefacts export` | writes the four artefacts and `SHA256SUMS`; refuses a non-empty `DIR` or a stale build | 0, 2 |
| `artefacts verify` | `SHA256SUMS` check, then `solc --standard-json` on the release's input, compared with the two hex files | 0, 1, 2 |
| `sums write` / `sums check` | as named | 0, 1, 2 |

`--repo` defaults to the repository root found from the script's own path. On `export` it is the folder the sources must stay inside.

## Library (`deploytool/`)

| Module | Public functions |
|---|---|
| `keccak.py` | `keccak256(data)`: Keccak-256 with the original padding (Python's `hashlib.sha3_256` is a different function) |
| `eip55.py` | `to_checksum(addr)`, `is_checksummed(addr)` (all-lower and all-upper are not accepted) |
| `networks.py` | `NETWORKS`: only `sepolia` may have records; chain 31337 never does |
| `record.py` | `build_record(run, artifact, *, network, release, commit)`, `record_problems(record, *, path, repo_root, networks=NETWORKS)` |
| `artefacts.py` | `standard_input(artifact, project_root, repo_root)`, `export_artefacts(...)`, `compile_problems(dir, solc)` |
| `sums.py` | `write_sums(dir)`, `sums_problems(dir)` |
| `repo_check.py` | `repo_problems(repo_root)` |
| `cli.py` | `main(argv)` |

The standard-JSON input is built from the build artifact's metadata plus the sources on disk, and each source's Keccak-256 must equal the metadata's, so a stale build is refused instead of exported. It recompiles byte for byte with plain `solc` (#61 finding 4).

## Tests

```sh
PYTHONPATH=tools/deploy python3 -m unittest discover -s tools/deploy/tests
```

Test 12 (the real `solc` round trip) is skipped unless `DEPLOY_TOOL_SOLC` names a solc `0.8.24+commit.e11b9ed9` binary. CI's `deps` job sets it, so the skip is never the only coverage. The other `compile_problems` tests use a fake solc script.

### Fixtures (`tests/fixtures/`)

- `run-latest.json`: the `run-latest.json` of a one-transaction `TwoFactorToken` deployment, written by `forge script script/Deploy.s.sol:Deploy --broadcast` (Foundry v1.9.0, commit 6056c58, through `tools/script-dry-run`) against a local anvil started with `--chain-id 11155111`, so it passes the `sepolia` chain check. Unmodified.
- `artifact.json`: `contracts/out/TwoFactorToken.sol/TwoFactorToken.json` from the same build at commit `c3dccf3`, with `bytecode.sourceMap`, `deployedBytecode.sourceMap` and `rawMetadata` removed (`metadata` carries the same data).
- `expected-record.json`: the record written by hand from the two files above (addresses checked with `cast to-check-sum-address`).
- `sources/`: the 16 files the artifact's metadata names: `project/src/TwoFactorToken.sol` and the 15 OpenZeppelin 5.0.2 files, copied so the unit tests need no `npm ci`. The tests place them in a temporary tree.

To regenerate: install Foundry v1.9.0 from the GitHub release archive `foundry_v1.9.0_linux_amd64.tar.gz` (SHA-256 `8d17599b42e3139f1a9c171be3798c4ed8e743ae17b84cc3435e57bf2a51ae99`) and solc from `v0.8.24/solc-static-linux` of ethereum/solidity (SHA-256 `fb03a29a517452b9f12bcf459ef37d0a543765bb3bbc911e70a87d6a37c30d5f`). Where binaries.soliditylang.org is blocked, use a scratch `HOME` with the solc at `$HOME/.svm/0.8.24/solc-0.8.24`.
