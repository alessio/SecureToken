# tools/deps: dependency pins

Checks that the JS and Solidity dependencies (S1.2, #4) and the Kotlin, Swift and Rust port
dependencies (S1.2b, #21) are pinned, and that the npm overrides for transitive security fixes are
exact and scoped (S1.2c, #52). Python 3.11 or later (for `tomllib`), standard library only.

## Layout

| File | Pins |
|---|---|
| `package.json` (root) | npm workspaces: `packages/authenticator-core`, `packages/e2e-js`, `apps/console`, `research/pending-enroll`, `apps/mobile-poc`, `packages/fuzz-scenarios`. OpenZeppelin 5.0.2 is also a dependency of the root itself. Its `overrides` pin two transitive packages (see "Overrides"). |
| `package-lock.json` (root) | Every JS and Solidity package, with an integrity hash. The only lockfile in the repository. The Lockfiles workflow generates it. |
| `.npmrc` | `save-exact=true` (new dependencies are saved as exact versions) and `install-strategy=hoisted` (one copy of each package, at the root). |
| `.nvmrc` | The Node.js version CI uses (`actions/setup-node`'s `node-version-file`). |
| `*/foundry.toml` | `solc_version = "0.8.24"`, which Foundry downloads, and OpenZeppelin only from the root `node_modules`. |
| `ports/kotlin/apt-packages.txt` | The Kotlin port's Ubuntu packages on `ubuntu-24.04`, one `name=version` line each, sorted by name: the eight packages below. |
| `ports/kotlin/maven-jars.txt` | The Kotlin port's one jar from Maven Central, json-lib 2.4, pinned by SHA-256 in `sha256sum` check format. |
| `ports/swift/Package.swift` | The Swift port's three packages, each with `exact:`. |
| `ports/swift/Package.resolved` | Those three packages at their git revisions. The Lockfiles workflow generates it on `macos-15`. |
| `ports/rust/Cargo.lock` | The Rust port's crates. It is imported, so `tools/import/manifest.json` pins it byte for byte, and CI runs `cargo fetch --locked`. |

The toolchains are pinned in the workflows: Rust `1.101.0` (`dtolnay/rust-toolchain` in `ci.yml`,
pinned by SHA), and Xcode 16.4 through `DEVELOPER_DIR=/Applications/Xcode_16.4.app/Contents/Developer`
in the Lockfiles `swift-resolve` job. S1.3 (#5) uses the same Xcode.

### The Kotlin port's packages and jar

`ports/kotlin/run-tests.sh` reads its jars from Debian paths by default, and its header records
the tested setup: kotlinc 1.3, Bouncy Castle 1.77 and json-lib 2.4. Ubuntu 24.04 packages the
first two at exactly those versions, but it does not package json-lib (`libjson-lib-java`).
`apt-packages.txt` pins the packages that provide the other paths, plus the JRE:

| Package | Provides |
|---|---|
| `kotlin` | `kotlinc`, and `/usr/share/kotlin/kotlinc/lib/kotlin-stdlib.jar` |
| `libbcprov-java` | `/usr/share/java/bcprov.jar` |
| `libezmorph-java` | `/usr/share/java/ezmorph.jar` |
| `libcommons-beanutils-java` | `/usr/share/java/commons-beanutils.jar` |
| `libcommons-logging-java` | `/usr/share/java/commons-logging.jar` |
| `libcommons-collections3-java` | `/usr/share/java/commons-collections3.jar` |
| `libcommons-lang-java` | `/usr/share/maven-repo/commons-lang/commons-lang/2.6/commons-lang-2.6.jar` |
| `default-jre-headless` | the distribution's default JRE, at `/usr/lib/jvm/default-java` |

json-lib 2.4 comes from Maven Central instead (Adviser decision on #21): its Java 5+ build,
`net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar` (Central publishes 2.4 only with the `jdk13`
and `jdk15` classifiers). `maven-jars.txt` pins it by SHA-256, and `run-tests.sh` reads it through
its documented `JSON_JAR` override, so the script does not change. Its dependencies (ezmorph and
the commons jars) stay the Ubuntu packages above, as in the tested setup. Only the test harness
(`VectorCheck.kt`) uses json-lib, to read the repository's own `vectors.json`.

The CI `ports-deps` job, on `ubuntu-24.04`:

1. installs exactly the lines of `apt-packages.txt`, after printing `apt-cache policy` for them;
2. downloads each jar of `maven-jars.txt` from `https://repo1.maven.org/maven2/<path>` into
   `$RUNNER_TEMP/maven2/<path>`, over HTTPS only (`curl --fail --proto '=https' --proto-redir '=https'`).
   Central limits each caller's IP, and a runner keeps one IP, so a retry rarely gets past its 429
   (#44). The jars therefore come from the Actions cache, whose key is the hash of `maven-jars.txt`,
   and Central is asked only when the cache has none: after a new pin, or when GitHub has dropped
   an entry unused for 7 days. curl then retries any error up to 6 times per file, waiting longer
   each time, and gives up at the first failure after 120 seconds. An attempt ends after 30 seconds.
   The log shows each retry, and a failed download names its URL. Cached jars get the same checks.
   A PR's cache entry is its own, so `main` asks Central once more after a new pin is merged. An
   entry is never overwritten: if a cached jar ever fails its check, delete the `maven2-…` entry
   under Actions → Caches.
   The job prints each jar's SHA-256 and SHA-1, and fails unless the SHA-1 matches the `.sha1` file
   Central serves for the same path;
3. in the next step, runs `sha256sum --check --strict` on `maven-jars.txt` from that directory, so
   a wrong hash, a malformed line or a missing jar fails the job before anything reads a jar;
4. exports `JSON_JAR`, the json-lib jar's path, through `$GITHUB_ENV`;
5. sets `JAVA_HOME=/usr/lib/jvm/default-java` with its `bin` first on `PATH` (so the runner's
   Temurin is not used), and prints `java -version` and `kotlinc -version`;
6. checks that every default path in `run-tests.sh` other than json-lib's, and `$JSON_JAR`, exist.

S1.3's `ports-kotlin` job (#5) uses the same setup. The packages' own dependencies are not
pinned, and the JRE's patch level follows Ubuntu's security updates.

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

# Each package whose root override the work tree's package-lock.json does not apply, and its parent
# (S1.2c, #52; #183): one per line, sorted; nothing when every override is applied or there are none
python3 tools/deps/unapplied_overrides.py [--root <dir>]

# Unit tests
PYTHONPATH=tools/deps python3 -m unittest discover -s tools/deps/tests
```

Exit codes: `0` clean, `1` problems (each on its own line), `2` unusable input (a missing or
malformed file, or a directory that is not the top of a git work tree).
`unapplied_overrides.py` exits `0` (with or without output) or `2` (a missing or malformed
`package.json` or `package-lock.json`, or `overrides` that is not an object), with an `error:` line
on stderr. It never exits 1.

## What is checked

Only files that git tracks count. A local `node_modules` or an uncommitted lockfile is ignored.

| Check | Rule |
|---|---|
| Exact versions | Every tracked `package.json` uses an exact version (`MAJOR.MINOR.PATCH`, with an optional `-prerelease`) in `dependencies`, `devDependencies` and `optionalDependencies`. Ranges, tags, `git`, `file:`, URL, `npm:` and `workspace:` specs are reported. `peerDependencies` are ranges by design and are not checked. |
| One version | A dependency has the same spec in every `package.json`. |
| Workspaces | Every tracked `package.json` is the root or one of its workspaces, so the lockfile pins it. |
| One lockfile | The root `package-lock.json` is committed, and there is no other `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock` or `pnpm-lock.yaml`. |
| Overrides | Only the root `package.json` has `overrides`; a workspace's is reported. Each override is `{"<parent>": {"<package>": "<exact version>"}}`: two bare package names, without an `@version` selector, and an exact version. A global override, a `"."` key, a `$` reference, deeper nesting and an empty parent object are reported. `<package>` is not a direct dependency of the root or of a workspace. See "Overrides". |
| Lockfile | `lockfileVersion` is 3, and `packages[""].workspaces` equals the root's `workspaces`. Each direct dependency of the root and of each workspace has one entry, `node_modules/<name>`, whose `version` is its spec, and no nested copy anywhere. Every other entry has a `resolved` URL under `https://registry.npmjs.org/` and an `integrity` value, except the workspace directories and their links (`"link": true`). No entry has `hasShrinkwrap`, `inBundle` or `hasInstallScript` (S1.5d, #51): a shrinkwrap pins a tree that neither this check nor Dependabot sees; a bundled package ships inside its parent's tarball, so it cannot be checked, overridden or updated; and an install script runs package code at every `npm ci`. A dependency that needs one of them needs an Adviser decision and a change to this rule. For each override, every copy of the parent lists the package in its `dependencies` or `optionalDependencies`, and the copy of the package that Node resolves from it has the override's version. |
| Foundry | Every tracked `foundry.toml` sets, in `[profile.default]`, `solc_version = "0.8.24"`, `remappings = ["@openzeppelin/=<up>/node_modules/@openzeppelin/"]` and `allow_paths = ["<up>/node_modules"]`, where `<up>` is `..` once per component of the project directory. |
| Kotlin packages | `ports/kotlin/apt-packages.txt` is committed and lists exactly the eight packages above. Each line is `name=version`: a Debian package name and one exact Debian version, with no range, wildcard, release or whitespace. There are no blank or comment lines, no repeated names, and the lines are sorted by name. |
| Kotlin jar | `ports/kotlin/maven-jars.txt` is committed and lists exactly the json-lib 2.4 `jdk15` jar. Each line is a SHA-256 in 64 lower-case hex digits, two spaces, and a relative path in the Maven repository layout, `<group path>/<artifactId>/<version>/<artifactId>-<version>[-<classifier>].jar`, whose file name matches its artifact and version directories. An absolute path, a `.`, `..` or empty segment, a `-SNAPSHOT`, range (`[`, `(`, `,`) or floating (`LATEST`, `RELEASE`) version, blank and comment lines, a repeated path and unsorted lines are reported. The checker cannot know the hash; CI's `sha256sum --check --strict` checks it against the jar. It does reject a placeholder, one hex digit 64 times (such as 64 zeros), which no real SHA-256 is. |
| Swift manifest | In `ports/swift/Package.swift`, every `.package(url: …)` uses `exact: "MAJOR.MINOR.PATCH"`. `from:`, `.upToNextMajor`, `.upToNextMinor`, `branch:`, `revision:`, ranges, `.exact(…)`, other `.package(…)` forms such as `path:`, and a package declared twice are reported. Comments are ignored. |
| Swift pins | `ports/swift/Package.resolved` is committed, in format 2 or 3. It pins exactly the packages of `Package.swift`, by SwiftPM identity (the URL's last path component without `.git`, in lower case). Each pin's `location` is the URL, its `state.version` is the `exact:` version, and its `state.revision` is 40 lower-case hex digits. |

## Generating `package-lock.json` and `Package.resolved` (the Lockfiles workflow)

The Claude sessions cannot reach the npm registry, and have no Swift toolchain, so CI resolves
both files (`.github/workflows/lockfiles.yml`). The owner approved this on plan #1 (2026-11-18).

1. `generate` (read-only) runs `npm install --package-lock-only --ignore-scripts`, which resolves
   from registry metadata only: nothing is installed, and no package code runs. Then the step
   "Apply the root overrides" runs `tools/deps/unapplied_overrides.py`, and if it prints any
   name, re-resolves exactly those with
   `npm update --package-lock-only --ignore-scripts -- <packages>` (S1.2c, #52). npm does not apply
   a new or changed root override to a package below a workspace, because it looks for invalid
   edges from the root and that walk stops at the workspace links; re-resolving the package by name
   applies it. The script prints the package's parent as well (#183): when the parent's version
   changes in the same PR, npm puts a copy of both in each workspace, and re-resolving the package
   alone leaves them there. A parent that something asks for with a range is left out, unless our own
   `package.json` files pin it: npm would move it to the newest version in that range. When every override is applied, as on `main`, the script prints nothing and npm does
   not run. Never run a bare `npm update`, which re-resolves the whole tree. Re-resolving a package
   re-resolves every dependent of it: npm keeps a copy that already satisfies them (here
   puppeteer-core's ws), but review the diff. If `package-lock.json` is missing or differs, it
   uploads the new one as an artifact and fails.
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
PR #25 bootstrapped the lockfile. S1.5d (#51) removed ganache, and the check now rejects any shrinkwrapped
package.

To change a dependency, edit the `package.json` with an exact version, push, and pull the bot's
lockfile commit. Review the lockfile diff like any other change. To take a security fix in a
transitive package, see "Overrides".

## Overrides

An npm `overrides` entry in the root `package.json` takes a security fix in a transitive package
when its parent, the package that depends on it, cannot move (S1.2c, #52; Adviser decision on #42).
The Lockfiles workflow never bumps a transitive version that is already locked, so without an
override such a fix has no path. The rules:

1. **Only the root `package.json` has `overrides`.** npm ignores a workspace's `overrides`.
   `check_pins.py` reports one anyway, so that nobody believes it applies.
2. **Each override names one parent and one package:**
   `"overrides": {"<parent>": {"<package>": "<exact version>"}}`. Both are bare package names,
   without an `@version` selector, and the version is exact (`is_exact_version`). These are not
   allowed: a global override such as `{"tmp": "0.2.6"}`, which would silently retarget every
   other dependent of tmp; a `"."` key; a `$` reference; deeper nesting; an empty parent object.
3. **`<package>` is not a direct dependency** of the root or of a workspace. A direct dependency
   is pinned in its own `package.json`.
4. **The lockfile resolves it.** In `package-lock.json`, every copy of `<parent>` lists
   `<package>` in its `dependencies` or `optionalDependencies`, and the copy of `<package>` that
   Node resolves from that parent has the override's version. Node looks in
   `<parent key>/node_modules/<package>` first, then in each enclosing `node_modules`, up to
   `node_modules/<package>`. The parent's own entry keeps its spec: solc's still lists
   `"tmp": "0.0.33"`.
5. **Every override has a row in the table below**, with its advisories and issue, why the parent
   is not moved instead, and when to remove it. `tests/test_tree.py` checks that the table and the
   root `overrides` list the same parents, packages and versions.
6. **Use an override only to take a security fix in a transitive package**, at the lowest version
   that fixes every open advisory on that package. Remove it in the PR that moves the parent to a
   version whose own dependency is fixed, or that removes the parent.

The Lockfiles workflow applies an override with the step "Apply the root overrides" (see
"Generating"). Removing an override without moving its parent leaves the lockfile unchanged, since
npm keeps a locked version that still satisfies the parent; rule 6 already forbids it.

`check_pins.py` checks rules 1 to 4, so the Lockfiles `commit` job applies rule 4 to a generated
lockfile before it commits it. To add or remove an override, change the root `package.json` and
this table in one PR, push, and pull the bot's lockfile commit.

| Parent | Package | Version | Fixes | Why not move the parent | Remove when |
|---|---|---|---|---|---|
| `ethers` | `ws` | `8.23.4` | GHSA-37g9-w4hg-h9qr, fixed in 8.23.0 (Dependabot alert 17); GHSA-rx28-c24h-x234 and GHSA-w7p6-25gg-jppr, fixed in 8.23.2; GHSA-25qv-j4h4-x525 and GHSA-8862-65x6-997w, fixed in 8.23.4. The last four are among [ws's own advisories](https://github.com/websockets/ws/security/advisories); GitHub's advisory database did not list them on 2026-12-30. #42, #183 | ethers 6.18.0, the newest release, pins ws at exactly 8.23.1. | ethers moves to a version that pins ws 8.23.4 or later, or ethers is removed |
| `solc` | `tmp` | `0.2.7` | Dependabot alert 9 (GHSA-52f5-9888-hmc6, fixed in 0.2.4), alert 15 (GHSA-ph9p-34f9-6g65, fixed in 0.2.6) and alert 18 (GHSA-7c78-jf6q-g5cm, fixed in 0.2.7). #42, #52, #56 | solc 0.8.24 pins tmp at exactly 0.0.33, and solc's version is the compiler version, which the token pins. | solc moves to a version that needs a fixed tmp, or solc is removed |

Neither copy is reachable from the repository's code (#42). solc-js uses tmp only in its
SMT-solver helper, which only its `solcjs` command-line tool loads; the `solc.compile` callers
`require('solc')`, which does not load it, and nothing runs `solcjs`. Nothing uses ethers'
`WebSocketProvider` or `ws`, and the console's browser bundle is ethers' `dist/ethers.js`, which has
no Node imports. tmp 0.2.7 still has `tmp.fileSync({ postfix })`, which solc-js calls with a string, and needs
Node 14.14 or later (CI runs the version in `.nvmrc`). ws 8.23.4 is a patch release of the
8.23 line that ethers 6.18.0 asks for.

ethers 6.18.0 was published with the old version string in its CommonJS build and in `dist/`, which
the console and the phone page load. There, `ethers.version` and error messages say 6.17.0. The
installed version is the one in `package-lock.json`.

## Pinning the ports' toolchains and packages

None of these can be looked up from a Claude session. Read each one from a CI run, and never
invent one:

- **apt versions:** the `ports-deps` job prints `apt-cache policy` for every package before it
  installs them. Pin each package at its `Candidate:` version. If Ubuntu later replaces a pinned
  version, the install fails and the log shows the new candidate. Update the pin in its own PR.
- **Maven jars:** the `ports-deps` job prints each jar's SHA-256 and SHA-1 before it checks them,
  and checks the SHA-1 against Central's `.sha1` file. To pin a new jar, add its line with 64
  zeros as a placeholder hash, read the SHA-256 from the failed run's log, and pin it in its own
  PR. `check_pins.py` rejects the placeholder, so until the real hash is pinned the `test` job
  fails too, and the Lockfiles `commit` job commits nothing. Maven Central does not let a
  published file be replaced, so a pinned jar never changes.
- **Xcode:** the `swift-resolve` job prints `xcode-select -p`. On a run without `DEVELOPER_DIR`,
  that is the image's default Xcode. Hardcode it as `DEVELOPER_DIR`, so that a later change of the
  image's default cannot change the toolchain silently.
- **Rust:** `toolchain: 1.101.0` in `ci.yml`. The action is pinned by SHA like any other
  (`tools/ci/README.md`).

## Pinning Foundry

CI installs Foundry with `foundry-rs/foundry-toolchain` at an exact release. To find
it, run once with `version: stable`, read the release from the `forge --version` step of that run,
then pin `version: vX.Y.Z`.

## Public interface

- `depcheck.npm`: `floating_specs(package_json)`, `version_conflicts(packages)` and
  `lockfile_problems(lock, root, workspaces)`, which also applies rule 4 of "Overrides" to
  `override_entries(root)`; plus `is_exact_version`, `dependency_specs` and `declarations`.
- `depcheck.npm`, overrides (S1.2c, #52):
  - `override_entries(package_json)`: the sorted `(parent, package, version)` triples of the
    well-formed two-level entries in `overrides` (rule 2's form), and `[]` when there is no
    `overrides`. It raises `InputError` when `overrides` is not a JSON object, and leaves every
    other shape to `override_problems`.
  - `override_problems(root, workspaces)`: rules 1 to 3, where `root` is the root `package.json`
    and `workspaces` maps each workspace directory to its `package.json`. Each problem names its
    file.
  - `unapplied_overrides(lock, root)`: the sorted triples of `override_entries(root)` that `lock`
    does not apply. A triple is included when some copy of the parent lists the package in its
    `dependencies` or `optionalDependencies`, and the copy Node resolves from it has another
    version, or none resolves. It is left out when the parent has no copy or does not depend on the
    package (`lockfile_problems` reports those). It shares rule 4's resolution code, and raises
    `InputError` on the same inputs.
- `depcheck.unapplied.main` is `tools/deps/unapplied_overrides.py [--root DIR]`: it prints the
  distinct packages of `unapplied_overrides` and their parents, for the work tree's files, sorted,
  one per line. A parent that something asks for with a range is left out, unless our own
  `package.json` files pin it.
- `depcheck.foundry`: `config_problems(config, project_dir)` (with `config` from `tomllib`),
  `root_from(project_dir)` and `SOLC_VERSION`.
- `depcheck.ports`: `apt_pin_problems(text)`, `apt_names(text)` and `KOTLIN_APT_PACKAGES`;
  `maven_pin_problems(text)`, `maven_paths(text)` and `KOTLIN_MAVEN_JARS`;
  `swift_problems(package_swift, resolved)`, which is `swift_requirement_problems(package_swift)`
  plus `swift_pin_problems(package_swift, resolved)`; and `swift_dependencies(package_swift)` and
  `package_identity(url)`.
- `depcheck.tree`: `check_tree(root, lockfile=None, swift_resolved=None)`, the committed-tree check
  that `check_pins.py` runs, which returns a `TreeReport`. It reports `override_problems` with the
  other `package.json` problems.
- `depcheck.InputError`: input that cannot be checked.

Every check returns a list of problems. An empty list means it passed.
