# tools/deps: dependency pins

Checks that the JS and Solidity dependencies (S1.2, #4) and the Kotlin, Swift and Rust port
dependencies (S1.2b, #21) are pinned. Python 3.11 or later (for `tomllib`), standard library only.

## Layout

| File | Pins |
|---|---|
| `package.json` (root) | npm workspaces: `packages/authenticator-core`, `packages/e2e-js`, `apps/console`, `research/pending-enroll`. OpenZeppelin 5.0.2 is also a dependency of the root itself. |
| `package-lock.json` (root) | Every JS and Solidity package, with an integrity hash. The only lockfile in the repository. The Lockfiles workflow generates it. |
| `.npmrc` | `save-exact=true` (new dependencies are saved as exact versions) and `install-strategy=hoisted` (one copy of each package, at the root). |
| `.nvmrc` | The Node.js version CI uses (`actions/setup-node`'s `node-version-file`). |
| `*/foundry.toml` | `solc_version = "0.8.24"`, which Foundry downloads, and OpenZeppelin only from the root `node_modules`. |
| `ports/kotlin/apt-packages.txt` | The Kotlin port's Ubuntu packages on `ubuntu-24.04`, one `name=version` line each, sorted by name: the nine packages below. |
| `ports/swift/Package.swift` | The Swift port's three packages, each with `exact:`. |
| `ports/swift/Package.resolved` | Those three packages at their git revisions. The Lockfiles workflow generates it on `macos-15`. |
| `ports/rust/Cargo.lock` | The Rust port's crates. It is imported, so `tools/import/manifest.json` pins it byte for byte, and CI runs `cargo fetch --locked`. |

The toolchains are pinned in the workflows: Rust `1.97.0` (`dtolnay/rust-toolchain` in `ci.yml`),
and Xcode through `DEVELOPER_DIR` in the Lockfiles `swift-resolve` job. S1.3 (#5) uses the same Xcode.

### The Kotlin port's packages

`ports/kotlin/run-tests.sh` reads its jars from Debian paths by default, and its header records
the tested setup: kotlinc 1.3, Bouncy Castle 1.77 and json-lib 2.4, which are Ubuntu 24.04's
packages. The file pins the packages that provide those paths, plus the JRE:

| Package | Provides |
|---|---|
| `kotlin` | `kotlinc`, and `/usr/share/kotlin/kotlinc/lib/kotlin-stdlib.jar` |
| `libbcprov-java` | `/usr/share/java/bcprov.jar` |
| `libjson-lib-java` | `/usr/share/java/json-lib.jar` |
| `libezmorph-java` | `/usr/share/java/ezmorph.jar` |
| `libcommons-beanutils-java` | `/usr/share/java/commons-beanutils.jar` |
| `libcommons-logging-java` | `/usr/share/java/commons-logging.jar` |
| `libcommons-collections3-java` | `/usr/share/java/commons-collections3.jar` |
| `libcommons-lang-java` | `/usr/share/maven-repo/commons-lang/commons-lang/2.6/commons-lang-2.6.jar` |
| `default-jre-headless` | the distribution's default JRE, at `/usr/lib/jvm/default-java` |

The CI `ports-deps` job installs them, sets `JAVA_HOME=/usr/lib/jvm/default-java` with its `bin`
first on `PATH` (so the runner's Temurin is not used), prints `java -version` and
`kotlinc -version`, and checks that every default path in `run-tests.sh` exists. The packages'
own dependencies are not pinned, and the JRE's patch level follows Ubuntu's security updates.

Run `npm ci` at the repository root before you use any JS package or Foundry project. Running
`npm install` inside a workspace also installs at the root, because npm finds the workspace root.

## Usage

```bash
# What CI runs: the committed tree
python3 tools/deps/check_pins.py

# With another lockfile, as the Lockfiles workflow does before it commits one
python3 tools/deps/check_pins.py --lockfile <path to package-lock.json>

# With another Package.resolved, likewise (the two options can be combined)
python3 tools/deps/check_pins.py --swift-resolved <path to Package.resolved>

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
| Kotlin | `ports/kotlin/apt-packages.txt` is committed and lists exactly the nine packages above. Each line is `name=version`: a Debian package name and one exact Debian version, with no range, wildcard, release or whitespace. There are no blank or comment lines, no repeated names, and the lines are sorted by name. |
| Swift manifest | In `ports/swift/Package.swift`, every `.package(url: …)` uses `exact: "MAJOR.MINOR.PATCH"`. `from:`, `.upToNextMajor`, `.upToNextMinor`, `branch:`, `revision:`, ranges, `.exact(…)`, other `.package(…)` forms such as `path:`, and a package declared twice are reported. Comments are ignored. |
| Swift pins | `ports/swift/Package.resolved` is committed, in format 2 or 3. It pins exactly the packages of `Package.swift`, by SwiftPM identity (the URL's last path component without `.git`, in lower case). Each pin's `location` is the URL, its `state.version` is the `exact:` version, and its `state.revision` is 40 lower-case hex digits. |

## Generating `package-lock.json` and `Package.resolved` (the Lockfiles workflow)

The Claude sessions cannot reach the npm registry, and have no Swift toolchain, so CI resolves
both files (`.github/workflows/lockfiles.yml`). The owner approved this on plan #1 (2026-11-18).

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

`Package.resolved` follows the same steps, on macOS (S1.2b, #21):

1. `swift-changes` (Linux) decides whether macOS runs at all, since macOS minutes cost ten times
   Linux minutes. It says yes only when `ports/swift/**` or the shared vectors
   (`packages/authenticator-core/vectors/**`) changed, when `ports/swift/Package.resolved` is
   missing, or when the workflow is run by hand (`workflow_dispatch`). This is owner decision 2 on
   plan #1. A pull request is compared with its base, and a push with the commit before it. If
   the change cannot be listed, it says yes.
2. `swift-resolve` (read-only, `macos-15`, the pinned Xcode) runs `swift package resolve` in
   `ports/swift`. If `Package.resolved` is missing or differs, it prints the file, uploads it as an
   artifact and fails. SwiftPM evaluates each dependency's `Package.swift` in its macOS sandbox;
   no other package code runs.
3. `commit` waits for both jobs. With `check_pins.py --lockfile … --swift-resolved …` it checks the
   whole tree as it will be committed, then commits whichever files changed, in one commit, under
   the same conditions as above.

A push made with the workflow's token starts no new workflow run. After the bot's commit, pull it
and push your next commit, so that CI runs on a head that has the lockfile.

A lockfile resolved from nothing can copy the whole `npm-shrinkwrap.json` of a dependency that
ships one, including its `extraneous` entries. ganache does: its dev tools came in, among them the
macOS-only `fsevents`, not marked optional, so `npm ci` failed on Linux. The next Lockfiles run
resolves from that lockfile, prunes those entries, and commits again. This happened once, when
PR #25 bootstrapped the lockfile.

To change a dependency, edit the `package.json` with an exact version, push, and pull the bot's
lockfile commit. Review the lockfile diff like any other change.

## Pinning the ports' toolchains and packages

None of these can be looked up from a Claude session. Read each one from a CI run, and never
invent one:

- **apt versions:** the `ports-deps` job prints `apt-cache policy` for every package before it
  installs them. Pin each package at its `Candidate:` version. If Ubuntu later replaces a pinned
  version, the install fails and the log shows the new candidate. Update the pin in its own PR.
- **Xcode:** the `swift-resolve` job prints `xcode-select -p`. On a run without `DEVELOPER_DIR`,
  that is the image's default Xcode. Hardcode it as `DEVELOPER_DIR`, so that a later change of the
  image's default cannot change the toolchain silently.
- **Rust:** `toolchain: 1.97.0` in `ci.yml`. The action is pinned by SHA like any other
  (`tools/ci/README.md`).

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
- `depcheck.ports`: `apt_pin_problems(text)`, `apt_names(text)` and `KOTLIN_APT_PACKAGES`;
  `swift_problems(package_swift, resolved)`, which is `swift_requirement_problems(package_swift)`
  plus `swift_pin_problems(package_swift, resolved)`; and `swift_dependencies(package_swift)` and
  `package_identity(url)`.
- `depcheck.tree`: `check_tree(root, lockfile=None, swift_resolved=None)`, the committed-tree check
  that `check_pins.py` runs, which returns a `TreeReport`.
- `depcheck.InputError`: input that cannot be checked.

Every check returns a list of problems. An empty list means it passed.
