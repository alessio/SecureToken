"""Cross-component paths point at the repository layout (S1.1b, #19).

No JS, Rust, Swift or Kotlin toolchain is needed: each re-pointed path is resolved statically,
the way its code computes it, and must land on a file the manifest records.

1. Every reference in the spec's runtime table resolves to its target.
2. No ZIP-layout reference is left in packages/, apps/, ports/ or contracts/.
4. The manifest entries with an S1.1b reason are exactly the 14 files the spec lists.
(Test case 3, the change-reason rule, is in test_reasons.py.)
"""
import os
import posixpath
import re
import subprocess
import tempfile
import unittest
from dataclasses import dataclass

from fixture import write_tree
from importcheck.manifest import load_manifest
from importcheck.reasons import split_reasons
from importcheck.refs import UnresolvedReference, join_reference, resolve_reference

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(TOOL_DIR))
MANIFEST = os.path.join(TOOL_DIR, "manifest.json")

TOKEN = "contracts/src/TwoFactorToken.sol"
CORE = "packages/authenticator-core/src/core.mjs"
VECTORS = "packages/authenticator-core/vectors/vectors.json"

HERE_TOKEN = "path.join(here, '..', '..', '..', 'contracts', 'src', 'TwoFactorToken.sol')"
HERE_CORE = "path.join(here, '..', '..', '..', 'packages', 'authenticator-core', 'src', 'core.mjs')"
CWD_TOKEN = "'../../contracts/src/TwoFactorToken.sol'"

# How each reference's code computes the directory its path components apply to.
FILE_DIR = "file-dir"          # __dirname / here: the directory of the file itself
PACKAGE_DIR = "package-dir"    # the package directory: the cwd of npm scripts, or CARGO_MANIFEST_DIR
SWIFT_FILE_PATH = "file-path"  # #filePath with N trailing components removed


@dataclass(frozen=True)
class Ref:
    file: str        # repository path of the file holding the reference
    expression: str  # the "Becomes" text from the spec, as it appears in the file
    rule: str        # FILE_DIR, PACKAGE_DIR or SWIFT_FILE_PATH
    evidence: str    # code in the same file that shows how the base is computed (unchanged by S1.1b)
    base: str        # the directory the components apply to ("" is the repository root)
    target: str
    marker: str = "" # PACKAGE_DIR only: the file that makes `base` the package directory


HERE = "const here = path.dirname(fileURLToPath(import.meta.url));"
E2E_PACKAGE = "packages/e2e-js/package.json"

RUNTIME_REFS = (
    Ref("packages/e2e-js/test_v5.js",
        "path.join(__dirname, '..', '..', 'contracts', 'src', 'TwoFactorToken.sol')",
        FILE_DIR, "const SRC = path.join(__dirname, ", "packages/e2e-js", TOKEN),
    Ref("packages/e2e-js/fuzz.js", CWD_TOKEN,
        PACKAGE_DIR, "fs.readFileSync(file, 'utf8')", "packages/e2e-js", TOKEN, marker=E2E_PACKAGE),
    Ref("packages/e2e-js/compile.js", CWD_TOKEN,
        PACKAGE_DIR, "const src = fs.readFileSync('", "packages/e2e-js", TOKEN, marker=E2E_PACKAGE),
    Ref("packages/authenticator-core/test/chain.test.mjs", HERE_TOKEN,
        FILE_DIR, HERE, "packages/authenticator-core/test", TOKEN),
    Ref("apps/console/src/build-abi.mjs", HERE_TOKEN, FILE_DIR, HERE, "apps/console/src", TOKEN),
    Ref("apps/console/src/build-abi.mjs", HERE_CORE, FILE_DIR, HERE, "apps/console/src", CORE),
    Ref("apps/console/test/helpers.mjs", HERE_TOKEN, FILE_DIR, HERE, "apps/console/test", TOKEN),
    Ref("apps/console/test/sync.test.mjs", HERE_CORE, FILE_DIR, HERE, "apps/console/test", CORE),
    Ref("ports/rust/tests/vectors.rs",
        '"{root}/../../packages/authenticator-core/vectors/vectors.json"',
        PACKAGE_DIR, 'let root = std::env::var("CARGO_MANIFEST_DIR")',
        "ports/rust", VECTORS, marker="ports/rust/Cargo.toml"),
    Ref("ports/swift/Tests/TwoFactorAuthenticatorTests/VectorTests.swift",
        '.appendingPathComponent("packages/authenticator-core/vectors/vectors.json")',
        SWIFT_FILE_PATH, "let here = URL(fileURLWithPath: #filePath)", "", VECTORS),
    Ref("ports/kotlin/src/test/kotlin/com/twofa/authenticator/VectorCheck.kt",
        '"../../packages/authenticator-core/vectors/vectors.json"',
        PACKAGE_DIR, "File(path).readText()", "ports/kotlin", VECTORS, marker="ports/kotlin/run-tests.sh"),
)
SWIFT_LEVELS_UP = 5
SWIFT_UP = ".deletingLastPathComponent()"

ZIP_LAYOUT_REFERENCES = (
    "contracts/TwoFactorToken.sol",
    "'contracts', 'TwoFactorToken.sol'",
    "authenticator/src/core.mjs",
    "'authenticator', 'src'",
    "authenticator/vectors/",
    "two-factor-token/",
)
SCANNED_DIRS = ("packages", "apps", "ports", "contracts")

S11B_TAG = "S1.1b (#19): "
S11B_FILES = {
    "packages/e2e-js/test_v5.js",
    "packages/e2e-js/fuzz.js",
    "packages/e2e-js/compile.js",
    "packages/authenticator-core/test/chain.test.mjs",
    "apps/console/src/build-abi.mjs",
    "apps/console/test/helpers.mjs",
    "apps/console/test/sync.test.mjs",
    "ports/rust/tests/vectors.rs",
    "ports/swift/Tests/TwoFactorAuthenticatorTests/VectorTests.swift",
    "ports/kotlin/src/test/kotlin/com/twofa/authenticator/VectorCheck.kt",
    "ports/rust/src/lib.rs",
    "contracts/run_mutants.py",
    "packages/authenticator-core/README.md",
    "ports/rust/README.md",
}
JS_FILES_THAT_COMPILE_THE_TOKEN = {r.file for r in RUNTIME_REFS if r.target == TOKEN}

_LITERAL = re.compile(r"'([^']*)'|\"([^\"]*)\"")


def components_of(expression):
    """The path components of a reference expression: its string literals, split on `/`.

    Identifiers such as `here` and `__dirname`, and the Rust `{root}` placeholder, are the
    base, not components.
    """
    components = []
    for single, double in _LITERAL.findall(expression):
        components += [seg for seg in (single or double).split("/") if seg and seg != "{root}"]
    return components


def read_text(rel):
    with open(os.path.join(REPO_ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class ComponentsOfTest(unittest.TestCase):
    def test_path_join_skips_the_base_identifier(self):
        self.assertEqual(components_of(HERE_CORE),
                         ["..", "..", "..", "packages", "authenticator-core", "src", "core.mjs"])

    def test_string_literal_is_split(self):
        self.assertEqual(components_of(CWD_TOKEN), ["..", "..", "contracts", "src", "TwoFactorToken.sol"])

    def test_rust_root_placeholder_is_the_base(self):
        self.assertEqual(components_of('"{root}/../x/y.json"'), ["..", "x", "y.json"])


class JoinReferenceTest(unittest.TestCase):
    def test_climbs_and_descends(self):
        self.assertEqual(join_reference("apps/console/src", ["..", "..", "..", "contracts", "src", "T.sol"]),
                         "contracts/src/T.sol")

    def test_dot_dot_removes_the_last_segment(self):
        # A `..` that climbs only part of the way must drop the last segment, not the first
        # (the last case is vectors.test.mjs's path.join(here, '..', 'vectors', 'vectors.json')).
        self.assertEqual(join_reference("a/b", ["..", "c"]), "a/c")
        self.assertEqual(join_reference("a", ["x", "..", "y"]), "a/y")
        self.assertEqual(join_reference("packages/authenticator-core/test", ["..", "vectors", "vectors.json"]),
                         "packages/authenticator-core/vectors/vectors.json")

    def test_components_may_hold_several_segments(self):
        self.assertEqual(join_reference("", ["packages/authenticator-core/vectors/vectors.json"]),
                         "packages/authenticator-core/vectors/vectors.json")
        self.assertEqual(join_reference("ports/kotlin", ["../../packages/a.json"]), "packages/a.json")

    def test_dot_and_empty_segments_are_ignored(self):
        self.assertEqual(join_reference("a", [".", "b//c", "./d"]), "a/b/c/d")

    def test_climbing_above_the_repository_root_fails(self):
        for base, components in (("", [".."]), ("", ["../x"]), ("packages/e2e-js", ["..", "..", "..", "x"]),
                                 ("a", ["..", "..", "a", "x"])):
            with self.subTest(base=base, components=components):
                with self.assertRaises(UnresolvedReference):
                    join_reference(base, components)

    def test_resolving_to_the_root_itself_fails(self):
        with self.assertRaises(UnresolvedReference):
            join_reference("a/b", ["..", ".."])

    def test_absolute_component_fails(self):
        with self.assertRaises(UnresolvedReference):
            join_reference("a", ["/etc/passwd"])

    def test_unnormalised_base_fails(self):
        for base in ("/a", "a/../b", "./a", "a/", "a//b"):
            with self.subTest(base=base):
                with self.assertRaises(UnresolvedReference):
                    join_reference(base, ["x"])


class ResolveReferenceTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = self._dir.name
        write_tree(self.root, {"contracts/src/T.sol": b"token", "tools/notes.md": b"not imported"})
        self.targets = {"contracts/src/T.sol", "packages/core/vectors.json"}

    def tearDown(self):
        self._dir.cleanup()

    def resolve(self, base, components):
        return resolve_reference(self.root, base, components, self.targets)

    def test_resolves_to_a_manifest_file(self):
        self.assertEqual(self.resolve("packages/e2e-js", ["..", "..", "contracts", "src", "T.sol"]),
                         "contracts/src/T.sol")

    def test_path_that_climbs_above_the_repository_root_fails(self):
        with self.assertRaises(UnresolvedReference):
            self.resolve("packages/e2e-js", ["..", "..", "..", "contracts", "src", "T.sol"])

    def test_missing_target_fails(self):
        with self.assertRaises(UnresolvedReference):
            self.resolve("ports/rust", ["..", "..", "packages", "core", "vectors.json"])

    def test_target_outside_the_manifest_fails(self):
        with self.assertRaises(UnresolvedReference):
            self.resolve("", ["tools", "notes.md"])

    def test_directory_target_fails(self):
        with self.assertRaises(UnresolvedReference):
            resolve_reference(self.root, "", ["contracts", "src"], self.targets | {"contracts/src"})


class RuntimeReferencesTest(unittest.TestCase):
    """Test case 1: each row of the spec's runtime table."""

    @classmethod
    def setUpClass(cls):
        cls.targets = {e.target for e in load_manifest(MANIFEST).entries}

    def test_the_table_has_the_eleven_references_in_ten_files(self):
        self.assertEqual(len(RUNTIME_REFS), 11)
        self.assertEqual(len({r.file for r in RUNTIME_REFS}), 10)

    def test_each_file_contains_its_new_expression(self):
        for r in RUNTIME_REFS:
            with self.subTest(file=r.file, expression=r.expression):
                self.assertIn(r.expression, read_text(r.file))

    def test_each_file_computes_its_base_as_recorded(self):
        for r in RUNTIME_REFS:
            with self.subTest(file=r.file, evidence=r.evidence):
                self.assertIn(r.evidence, read_text(r.file))

    def test_each_base_is_the_directory_the_code_resolves_against(self):
        for r in RUNTIME_REFS:
            with self.subTest(file=r.file, rule=r.rule):
                if r.rule == FILE_DIR:
                    self.assertEqual(r.base, posixpath.dirname(r.file))
                elif r.rule == PACKAGE_DIR:
                    self.assertIn(r.marker, self.targets)
                    self.assertEqual(r.base, posixpath.dirname(r.marker))
                else:
                    self.assertEqual(r.rule, SWIFT_FILE_PATH)
                    self.assertEqual(read_text(r.file).count(SWIFT_UP), SWIFT_LEVELS_UP)
                    self.assertEqual(r.base, "/".join(r.file.split("/")[:-SWIFT_LEVELS_UP]))

    def test_each_reference_resolves_to_its_target_in_the_manifest(self):
        for r in RUNTIME_REFS:
            with self.subTest(file=r.file, expression=r.expression):
                self.assertIn(r.target, self.targets)
                self.assertEqual(
                    resolve_reference(REPO_ROOT, r.base, components_of(r.expression), self.targets),
                    r.target)


class NoZipLayoutReferencesTest(unittest.TestCase):
    """Test case 2: no tracked file under the component directories uses the ZIP layout."""

    maxDiff = None  # list every offending file on failure

    def test_no_tracked_file_uses_the_zip_layout(self):
        try:
            out = subprocess.run(["git", "-C", REPO_ROOT, "ls-files", "-z", "--", *SCANNED_DIRS],
                                 capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            self.fail(f"cannot list tracked files with git: {exc}")
        tracked = [p for p in out.decode("utf-8").split("\0") if p]
        self.assertTrue(tracked)
        needles = [n.encode("utf-8") for n in ZIP_LAYOUT_REFERENCES]
        offenders = {}
        for rel in tracked:
            with open(os.path.join(REPO_ROOT, *rel.split("/")), "rb") as f:
                data = f.read()
            found = [n.decode() for n in needles if n in data]
            if found:
                offenders[rel] = found
        self.assertEqual(offenders, {})


class S11bScopeTest(unittest.TestCase):
    """Test case 4: the entries with an S1.1b reason are exactly the 14 listed files."""

    @classmethod
    def setUpClass(cls):
        cls.by_target = {e.target: e for e in load_manifest(MANIFEST).entries}

    def s11b_reasons(self, entry):
        if entry.change is None:
            return []
        return [r for r in split_reasons(entry.change) if r.startswith(S11B_TAG)]

    def test_entries_with_an_s11b_reason_are_exactly_the_listed_files(self):
        tagged = {t for t, e in self.by_target.items() if self.s11b_reasons(e)}
        self.assertEqual(tagged, S11B_FILES)

    def test_each_listed_file_has_one_s11b_reason(self):
        for target in sorted(S11B_FILES):
            with self.subTest(target=target):
                self.assertEqual(len(self.s11b_reasons(self.by_target[target])), 1)

    def test_js_files_that_compile_the_token_record_the_switch(self):
        self.assertEqual(len(JS_FILES_THAT_COMPILE_THE_TOKEN), 6)
        for target in sorted(JS_FILES_THAT_COMPILE_THE_TOKEN):
            with self.subTest(target=target):
                (reason,) = self.s11b_reasons(self.by_target[target])
                self.assertIn("canonical", reason)

    def test_s1_1_path_fix_reason_is_kept_first(self):
        reasons = split_reasons(self.by_target["packages/authenticator-core/README.md"].change)
        self.assertEqual(len(reasons), 6)
        self.assertTrue(reasons[0].startswith("Path fix:"), reasons[0])
        self.assertTrue(reasons[1].startswith(S11B_TAG), reasons[1])
        self.assertTrue(reasons[2].startswith("P3.0 (#122): "), reasons[2])
        self.assertTrue(reasons[3].startswith("S1.5d (#51): "), reasons[3])
        self.assertTrue(reasons[4].startswith("P3.0b (#193): "), reasons[4])
        self.assertTrue(reasons[5].startswith("D6f (#207): "), reasons[5])


if __name__ == "__main__":
    unittest.main()
