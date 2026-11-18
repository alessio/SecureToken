# tools/deps: dependency pins

Checks that the JS and Solidity dependencies are pinned (S1.2, #4). Python 3.11 or later
(for `tomllib`), standard library only.

## Layout

| File | Pins |
|---|---|
| `package.json` (root) | npm workspaces: `packages/authenticator-core`, `packages/e2e-js`, `apps/console`, `research/pending-enroll`. OpenZeppelin 5.0.2 is also a dependency of the root itself. |
| `package-lock.json` (root) | Every JS and Solidity package, with an integrity hash. The only lockfile in the repository. The Lockfiles workflow generates it. |
| `.npmrc` | `save-exact=true` (new dependencies are saved as exact versions) and `install-strategy=hoisted` (one copy of each package, at the root). |
| `.nvmrc` | The Node.js version CI uses (`actions/setup-node`'s `node-version-file`). |
| `*/foundry.toml` | `solc_version = "0.8.24"`, which Foundry downloads, and OpenZeppelin only from the root `node_modules`. |

Run `npm ci` at the repository root before you use any JS package or Foundry project. Running
`npm install` inside a workspace also installs at the root, because npm finds the workspace root.

## Usage

```bash
# What CI runs: the committed tree
python3 tools/deps/check_pins.py

# With another lockfile, as the Lockfiles workflow does before it commits one
python3 tools/deps/check_pins.py --lockfile <path to package-lock.json>

# Unit tests
PYTHONPATH=tools/deps python3 -m unittest discover -s tools/deps/tests
```

Exit codes: `0` clean, `1` problems (each on its own line), `2` unusable input (a missing or
malformed file, or a directory that is not the top of a git work tree).

## What is checked

Only files that git tracks count. A local `node_modules` or an uncommitted lockfile is ignored.

| Check | Rule |
|---|---|
| Exact versions | Every tracked `package.json` uses an exact version (`MAJOR.MINOR.PATCH`, with an optional `-prerelease`) in `dependencies`, `devDependencies` and `optionalDependencies`. Ranges, tags, `git`, `file:`, URL, `npm:` and `workspace:` specs are reported. `peerDependencies` are ranges by design and are not checked. |
| One version | A dependency has the same spec in every `package.json`. |
| Workspaces | Every tracked `package.json` is the root or one of its workspaces, so the lockfile pins it. |
| One lockfile | The root `package-lock.json` is committed, and there is no other `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock` or `pnpm-lock.yaml`. |
| Lockfile | `lockfileVersion` is 3, and `packages[""].workspaces` equals the root's `workspaces`. Each direct dependency of the root and of each workspace has one entry, `node_modules/<name>`, whose `version` is its spec, and no nested copy anywhere. Every other entry has a `resolved` URL under `https://registry.npmjs.org/` and an `integrity` value, except the workspace directories and their links (`"link": true`). |
| Foundry | Every tracked `foundry.toml` sets, in `[profile.default]`, `solc_version = "0.8.24"`, `remappings = ["@openzeppelin/=<up>/node_modules/@openzeppelin/"]` and `allow_paths = ["<up>/node_modules"]`, where `<up>` is `..` once per component of the project directory. |

## Generating `package-lock.json` (the Lockfiles workflow)

The Claude sessions cannot reach the npm registry, so CI resolves the lockfile
(`.github/workflows/lockfiles.yml`). The owner approved this on plan #1 (2026-11-18).

1. `generate` (read-only) runs `npm install --package-lock-only --ignore-scripts`, which resolves
   from registry metadata only: nothing is installed, and no package code runs. If
   `package-lock.json` is missing or differs, it uploads the new one as an artifact and fails.
2. `commit` runs only on a pull request from a branch of this repository, never for a fork and
   never on `main`: not on a push, and not for a pull request whose head branch is the default
   branch, since `main` has no branch protection (`tests/test_lockfiles_workflow.py` pins this
   condition). It checks the artifact with `check_pins.py --lockfile`, and only if that
   passes commits `package-lock.json` alone, as `github-actions[bot]`, to the PR branch. It runs
   no npm and no package code. If the branch has moved since the run started, the push fails,
   and the newer run commits instead.
3. On a push to `main`, the workflow only verifies: a stale lockfile fails the run.

A push made with the workflow's token starts no new workflow run. After the bot's commit, pull it
and push your next commit, so that CI runs on a head that has the lockfile.

A lockfile resolved from nothing can copy the whole `npm-shrinkwrap.json` of a dependency that
ships one, including its `extraneous` entries. ganache does: its dev tools came in, among them the
macOS-only `fsevents`, not marked optional, so `npm ci` failed on Linux. The next Lockfiles run
resolves from that lockfile, prunes those entries, and commits again. This happened once, when
PR #25 bootstrapped the lockfile.

To change a dependency, edit the `package.json` with an exact version, push, and pull the bot's
lockfile commit. Review the lockfile diff like any other change.

## Pinning Foundry

CI installs Foundry with `foundry-rs/foundry-toolchain` at an exact release. Pin it the way you
pin an action SHA (`tools/ci/README.md`): run once with `version: stable`, read the release from
the `forge --version` step of that run, then pin `version: vX.Y.Z`.

## Public interface

- `depcheck.npm`: `floating_specs(package_json)`, `version_conflicts(packages)` and
  `lockfile_problems(lock, root, workspaces)`, plus `is_exact_version`, `dependency_specs` and
  `declarations`.
- `depcheck.foundry`: `config_problems(config, project_dir)` (with `config` from `tomllib`),
  `root_from(project_dir)` and `SOLC_VERSION`.
- `depcheck.tree`: `check_tree(root, lockfile=None)`, the committed-tree check that
  `check_pins.py` runs, which returns a `TreeReport`.
- `depcheck.InputError`: input that cannot be checked.

Every check returns a list of problems. An empty list means it passed.
