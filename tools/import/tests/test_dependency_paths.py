"""Dependency lookups read the repository-root node_modules (S1.2, #4).

npm workspaces install every JS dependency once, in the repository-root node_modules. S1.2
re-points each package-local lookup there, changing path components only: every base is
unchanged (`__dirname`/`here`, the package directory as cwd, and build.mjs's `root`).
No JS toolchain is needed: each lookup is resolved statically, the way its code computes it.

9. Every row of the spec's lookup table resolves to the root node_modules, and no tracked file
   under the component directories (or docs/secure-erc20-README.md) keeps a package-local lookup.
12. The manifest entries with an S1.2 reason are exactly the 15 files the spec lists. Each has
    one such reason, last, after its earlier reasons, which are unchanged.
(Test case 10, the reason rule, is in test_reasons.py; test case 11 is in test_layout.py.)
"""
import os
import posixpath
import subprocess
import unittest
from dataclasses import dataclass

from importcheck.manifest import load_manifest
from importcheck.reasons import split_reasons
from importcheck.refs import join_reference
from test_cross_paths import components_of, read_text

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(TOOL_DIR))
MANIFEST = os.path.join(TOOL_DIR, "manifest.json")

ROOT_MODULES = "node_modules"

# How each lookup's code computes the directory its path components apply to.
FILE_DIR = "file-dir"          # __dirname / here: the directory of the file itself
PACKAGE_DIR = "package-dir"    # the package directory: the cwd of the package's npm scripts
PACKAGE_ROOT = "package-root"  # build.mjs's `root`, path.join(here, '..'): the parent of the file's directory

HERE = "const here = path.dirname(fileURLToPath(import.meta.url));"
HERE_MODULES = "path.join(here, '..', '..', '..', 'node_modules', p)"
CWD_MODULES = "path.join('..', '..', 'node_modules', p)"
E2E_PACKAGE = "packages/e2e-js/package.json"


@dataclass(frozen=True)
class Lookup:
    file: str          # repository path of the file holding the lookup
    expression: str    # the "Becomes" text from the spec, as it appears in the file
    rule: str          # FILE_DIR, PACKAGE_DIR or PACKAGE_ROOT
    evidence: tuple    # code in the same file that shows how the base is computed (unchanged by S1.2)
    base: str          # the directory the components apply to
    resolves_to: str   # the spec's "Resolves to" column, without a trailing slash
    marker: str = ""   # PACKAGE_DIR only: the package.json that makes `base` the package directory


LOOKUPS = (
    Lookup("packages/e2e-js/test_v5.js", "path.join(__dirname, '..', '..', 'node_modules', p)",
           FILE_DIR, ("const SRC = path.join(__dirname, ",), "packages/e2e-js", ROOT_MODULES),
    Lookup("packages/e2e-js/fuzz.js", CWD_MODULES,
           PACKAGE_DIR, ("'../../contracts/src/TwoFactorToken.sol'",), "packages/e2e-js", ROOT_MODULES,
           marker=E2E_PACKAGE),
    Lookup("packages/e2e-js/compile.js", CWD_MODULES,
           PACKAGE_DIR, ("const src = fs.readFileSync('../../contracts/src/TwoFactorToken.sol'",),
           "packages/e2e-js", ROOT_MODULES, marker=E2E_PACKAGE),
    Lookup("packages/authenticator-core/test/chain.test.mjs", HERE_MODULES,
           FILE_DIR, (HERE,), "packages/authenticator-core/test", ROOT_MODULES),
    Lookup("apps/console/src/build-abi.mjs", HERE_MODULES, FILE_DIR, (HERE,), "apps/console/src", ROOT_MODULES),
    Lookup("apps/console/test/helpers.mjs", HERE_MODULES, FILE_DIR, (HERE,), "apps/console/test", ROOT_MODULES),
    Lookup("apps/console/web/build.mjs",
           "path.join(root, '..', '..', 'node_modules', 'ethers', 'dist', 'ethers.js')",
           PACKAGE_ROOT, (HERE, "const root = path.join(here, '..');"), "apps/console",
           "node_modules/ethers/dist/ethers.js"),
    Lookup("apps/console/web/build.mjs",
           "path.join(root, '..', '..', 'node_modules', 'qr-creator', 'dist', 'qr-creator.es6.min.js')",
           PACKAGE_ROOT, (HERE, "const root = path.join(here, '..');"), "apps/console",
           "node_modules/qr-creator/dist/qr-creator.es6.min.js"),
)

PACKAGE_LOCAL_LOOKUPS = (
    "path.join(__dirname, 'node_modules'",
    "path.join('node_modules'",
    "path.join(here, '..', 'node_modules'",
    "path.join(root, 'node_modules'",
    "packages/e2e-js/node_modules",
    "apps/console/node_modules",
    "=node_modules/@openzeppelin/",
    "--prefix ../apps/console",
)
SCANNED = ("packages", "apps", "contracts", "enterprise", "migration", "research",
           "docs/secure-erc20-README.md")

S12_TAG = "S1.2 (#4): "
ROOT_MODULES_PHRASE = "repository-root node_modules"

# Target -> (source_sha256, the reasons it had before S1.2, oldest first). A file that was
# byte-identical until S1.2 keeps its old sha256 as its source_sha256.
BEFORE_S12 = {
    "packages/e2e-js/package.json": (
        "2b1e7a65848fa67db93db8a95fab861e384ca4031b6fb95adb04ab3a76a0dbd3", []),
    "packages/authenticator-core/package.json": (
        "0a611091758d5ef2dbb47cff4032532aaa122ca44baf6dc56f7862c807f7d499", []),
    "packages/e2e-js/test_v5.js": (
        "84bde16d92624f4f9ff31febec1c863a188dad652fbf05fe88a256f285bd827f",
        ["S1.1b (#19): SRC is path.join(__dirname, '..', '..', 'contracts', 'src', 'TwoFactorToken.sol') "
         "(was '..', 'contracts', 'TwoFactorToken.sol'). It now compiles the canonical v5 + ERC-1271 "
         "token instead of the ECDSA-only one (same external ABI)."]),
    "packages/e2e-js/fuzz.js": (
        "05bc9122708b56a06418d9b3eb2f12b85264ba030b8b6088d13fce96a4b82f31",
        ["S1.1b (#19): the default contract file, relative to the package directory, is "
         "../../contracts/src/TwoFactorToken.sol (was ../contracts/TwoFactorToken.sol). It now compiles "
         "the canonical v5 + ERC-1271 token instead of the ECDSA-only one (same external ABI)."]),
    "packages/e2e-js/compile.js": (
        "2df4dcce05e4b58dcff711f5692d8516145a16fafbc777237bab81b0ebfacacd",
        ["S1.1b (#19): the contract file, relative to the package directory, is "
         "../../contracts/src/TwoFactorToken.sol (was ../contracts/TwoFactorToken.sol). It now compiles "
         "the canonical v5 + ERC-1271 token instead of the ECDSA-only one (same external ABI)."]),
    "packages/authenticator-core/test/chain.test.mjs": (
        "eca84482ef06ea6d20901d5b3b107787642c83fb439b0024bd1f16626074bf74",
        ["S1.1b (#19): CONTRACT_PATH is path.join(here, '..', '..', '..', 'contracts', 'src', "
         "'TwoFactorToken.sol') (was '..', '..', 'contracts', 'TwoFactorToken.sol'). It now compiles the "
         "canonical v5 + ERC-1271 token instead of the ECDSA-only one (same external ABI)."]),
    "apps/console/src/build-abi.mjs": (
        "5a983eb3c1c1e300e7c39c5262c43d7aafc85456d881eece6baf66f3e94804f7",
        ["S1.1b (#19): the contract path is path.join(here, '..', '..', '..', 'contracts', 'src', "
         "'TwoFactorToken.sol') (was '..', '..', 'contracts', 'TwoFactorToken.sol'), the core path is "
         "path.join(here, '..', '..', '..', 'packages', 'authenticator-core', 'src', 'core.mjs') (was "
         "'..', '..', 'authenticator', 'src', 'core.mjs'), and the header comment names "
         "contracts/src/TwoFactorToken.sol. It now compiles the canonical v5 + ERC-1271 token instead of "
         "the ECDSA-only one (same external ABI). src/abi.mjs is not regenerated."]),
    "apps/console/test/helpers.mjs": (
        "881224f7d02e5001eb29b1463add2501e5ed30b4432654bebb0e6d0b8aef33c1",
        ["S1.1b (#19): compileToken reads path.join(here, '..', '..', '..', 'contracts', 'src', "
         "'TwoFactorToken.sol') (was '..', '..', 'contracts', 'TwoFactorToken.sol'). It now compiles the "
         "canonical v5 + ERC-1271 token instead of the ECDSA-only one (same external ABI)."]),
    "apps/console/web/build.mjs": (
        "d7c8251da7393c868c1b51e4f2354105c38d4c3ec159f231fed8ef950aadbcfd", []),
    "contracts/foundry.toml": (
        "5aaa1cc5dc61421b19ccf80bb2350393d2036d0e4c2481d43cbde6db44eb8428",
        ["Path fix: OpenZeppelin remapping, allow_paths and comment point at packages/e2e-js "
         "(was ../js) for the new layout."]),
    "enterprise/foundry.toml": (
        "001e815eb87bf231359d575cfa13fb666f69d67db7999c9ea9feda781e0d6bc3",
        ["Path fix: OpenZeppelin remapping, allow_paths and comment point at apps/console "
         "(was ../console) for the new layout."]),
    "migration/foundry.toml": (
        "27d10c73542fc358395cac06d4087395eeefd12992def8e15ebed2fc6ac9a586",
        ["Path fix: OpenZeppelin remapping, allow_paths and comment point at apps/console "
         "(was ../console) for the new layout."]),
    "research/pending-enroll/foundry.toml": (
        "0685ac41b6203b80f42bf0c2c0278aad8fdb99df9dd801bae09ab29f6154a3e8", []),
    "docs/secure-erc20-README.md": (
        "a91a7510a6aa23dd08d2d03c9ce13df57b138e1d6192c75e1985bcf857c735e6",
        ["Path fix: paths and cd commands updated for the new layout, and the Contents file map lists "
         "the new layout (S1.1 acceptance criterion). No other text changed."]),
    "enterprise/README.md": (
        "161dd340bc490a82eb84cacec38e033b06b79df481ec168a3840877af9ba2112",
        ["Path fix: npm install --prefix ../apps/console (was ../console), matching enterprise/foundry.toml."]),
}
JS_LOOKUP_FILES = {lookup.file for lookup in LOOKUPS}


class LookupTableTest(unittest.TestCase):
    """Test case 9: each row of the spec's lookup table."""

    @classmethod
    def setUpClass(cls):
        cls.targets = {e.target for e in load_manifest(MANIFEST).entries}

    def test_the_table_has_eight_lookups_in_seven_files(self):
        self.assertEqual(len(LOOKUPS), 8)
        self.assertEqual(len(JS_LOOKUP_FILES), 7)

    def test_each_file_contains_its_new_expression(self):
        for r in LOOKUPS:
            with self.subTest(file=r.file, expression=r.expression):
                self.assertIn(r.expression, read_text(r.file))

    def test_each_file_computes_its_base_as_recorded(self):
        for r in LOOKUPS:
            for evidence in r.evidence:
                with self.subTest(file=r.file, evidence=evidence):
                    self.assertIn(evidence, read_text(r.file))

    def test_each_base_is_the_directory_the_code_resolves_against(self):
        for r in LOOKUPS:
            with self.subTest(file=r.file, rule=r.rule):
                if r.rule == FILE_DIR:
                    self.assertEqual(r.base, posixpath.dirname(r.file))
                elif r.rule == PACKAGE_DIR:
                    self.assertIn(r.marker, self.targets)
                    self.assertEqual(r.base, posixpath.dirname(r.marker))
                    self.assertTrue(r.file.startswith(r.base + "/"))
                else:
                    self.assertEqual(r.rule, PACKAGE_ROOT)
                    self.assertEqual(r.base, posixpath.dirname(posixpath.dirname(r.file)))

    def test_each_lookup_resolves_to_the_repository_root_node_modules(self):
        for r in LOOKUPS:
            with self.subTest(file=r.file, expression=r.expression):
                self.assertEqual(join_reference(r.base, components_of(r.expression)), r.resolves_to)
                self.assertEqual(r.resolves_to.split("/")[0], ROOT_MODULES)

    def test_root_node_modules_is_not_tracked(self):
        out = subprocess.run(["git", "-C", REPO_ROOT, "check-ignore", "-q", ROOT_MODULES + "/x"])
        self.assertEqual(out.returncode, 0, "node_modules/ must be gitignored")


class NoPackageLocalLookupsTest(unittest.TestCase):
    """Test case 9: no tracked file keeps a package-local node_modules lookup."""

    maxDiff = None  # list every offending file on failure

    def test_no_tracked_file_reads_a_package_local_node_modules(self):
        try:
            out = subprocess.run(["git", "-C", REPO_ROOT, "ls-files", "-z", "--", *SCANNED],
                                 capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            self.fail(f"cannot list tracked files with git: {exc}")
        tracked = [p for p in out.decode("utf-8").split("\0") if p]
        self.assertIn("docs/secure-erc20-README.md", tracked)
        needles = [n.encode("utf-8") for n in PACKAGE_LOCAL_LOOKUPS]
        offenders = {}
        for rel in tracked:
            with open(os.path.join(REPO_ROOT, *rel.split("/")), "rb") as f:
                data = f.read()
            found = [n.decode() for n in needles if n in data]
            if found:
                offenders[rel] = found
        self.assertEqual(offenders, {})


class S12ScopeTest(unittest.TestCase):
    """Test case 12: the entries with an S1.2 reason are exactly the 15 listed files (later reasons may follow)."""

    @classmethod
    def setUpClass(cls):
        cls.by_target = {e.target: e for e in load_manifest(MANIFEST).entries}

    def reasons(self, target):
        entry = self.by_target[target]
        return [] if entry.change is None else split_reasons(entry.change)

    def test_the_spec_lists_fifteen_files(self):
        self.assertEqual(len(BEFORE_S12), 15)
        self.assertLessEqual(JS_LOOKUP_FILES, set(BEFORE_S12))

    def test_entries_with_an_s12_reason_are_exactly_the_listed_files(self):
        tagged = {t for t in self.by_target if any(r.startswith(S12_TAG) for r in self.reasons(t))}
        self.assertEqual(tagged, set(BEFORE_S12))

    def test_each_listed_file_has_one_s12_reason_after_its_unchanged_earlier_reasons(self):
        for target, (_, earlier) in sorted(BEFORE_S12.items()):
            with self.subTest(target=target):
                reasons = self.reasons(target)
                self.assertTrue(reasons, "the entry has no change reason")
                # Later specs (for example D1.4, #68) may append their own reasons after the S1.2 one.
                self.assertEqual(sum(r.startswith(S12_TAG) for r in reasons), 1)
                position = next(i for i, r in enumerate(reasons) if r.startswith(S12_TAG))
                self.assertEqual(reasons[:position], earlier)

    def test_each_listed_file_keeps_its_source_hash(self):
        for target, (source_sha256, _) in sorted(BEFORE_S12.items()):
            with self.subTest(target=target):
                self.assertEqual(self.by_target[target].source_sha256, source_sha256)

    def test_js_lookup_reasons_say_the_lookup_reads_the_root_node_modules(self):
        for target in sorted(JS_LOOKUP_FILES):
            with self.subTest(target=target):
                reasons = self.reasons(target)
                self.assertTrue(reasons, "the entry has no change reason")
                self.assertIn(ROOT_MODULES_PHRASE, reasons[-1])


if __name__ == "__main__":
    unittest.main()
