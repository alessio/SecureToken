"""The JS suites that moved from ganache to anvil start it through tools/test-chain.

The authenticator core and the console are ES modules (S1.5c, #50) and import it. packages/e2e-js
is CommonJS (S1.5b, #49) and requires it by a path built from `__dirname`.
"""
import os
import re
import unittest

from importcheck.manifest import load_manifest
from importcheck.reasons import split_reasons
from importcheck.refs import join_reference

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(TOOL_DIR))
MANIFEST = os.path.join(TOOL_DIR, "manifest.json")

LAUNCHER = "tools/test-chain/index.cjs"
SPECIFIER = "../../../tools/test-chain/index.cjs"
IMPORT = f"import testChain from '{SPECIFIER}';\nconst {{ startAnvil }} = testChain;\n"
CHAIN_TEST = "packages/authenticator-core/test/chain.test.mjs"
HELPERS = "apps/console/test/helpers.mjs"
CHAIN_SCRIPT = "apps/console/scripts/chain.mjs"
ESM_FILES = (CHAIN_TEST, HELPERS, CHAIN_SCRIPT)
E2E = "packages/e2e-js/test_v5.js"
FUZZ = "packages/e2e-js/fuzz.js"
CJS_FILES = (E2E, FUZZ)
FILES = ESM_FILES + CJS_FILES
# Built from __dirname, so `require` finds the launcher from any working directory.
REQUIRE = re.compile(r"^const \{ startAnvil \} = require\(path\.join\(__dirname, ([^()]*)\)\);$", re.M)

# ganache's four deterministic accounts, which the console's local chain keeps (public test keys).
TEST_KEYS = (
    "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d",
    "0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1",
    "0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c",
    "0x646f1ce2fdad0e6deeeb5c7e8e5543bdde65e86029e2fd9fc169899c440a7913",
)
TAGS = {"S1.5c (#50): ": set(ESM_FILES), "S1.5b (#49): ": set(CJS_FILES)}


def read_text(rel):
    with open(os.path.join(REPO_ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class LauncherTest(unittest.TestCase):
    def test_each_module_imports_the_launcher_and_the_import_resolves_to_it(self):
        for rel in ESM_FILES:
            with self.subTest(file=rel):
                self.assertIn(IMPORT, read_text(rel))
                self.assertEqual(join_reference(os.path.dirname(rel), [SPECIFIER]), LAUNCHER)
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, *LAUNCHER.split("/"))))

    def test_each_script_requires_the_launcher_and_the_path_resolves_to_it(self):
        for rel in CJS_FILES:
            with self.subTest(file=rel):
                calls = REQUIRE.findall(read_text(rel))
                self.assertEqual(len(calls), 1)
                components = re.findall(r"'([^']*)'", calls[0])
                self.assertEqual(join_reference(os.path.dirname(rel), components), LAUNCHER)

    def test_each_script_stops_its_chain(self):
        for rel in CJS_FILES:
            with self.subTest(file=rel):
                self.assertEqual(read_text(rel).count("await provider0.stop();"), 1)

    def test_each_file_starts_anvil_with_the_shanghai_rules(self):
        for rel in FILES:
            with self.subTest(file=rel):
                calls = re.findall(r"startAnvil\(\{[^}]*\}\)", read_text(rel))
                self.assertEqual(len(calls), 1)
                self.assertIn("hardfork: 'shanghai'", calls[0])

    def test_no_file_mentions_ganache(self):
        for rel in FILES:
            with self.subTest(file=rel):
                self.assertNotIn("ganache", read_text(rel).lower())

    def test_the_console_chain_keeps_its_keys(self):
        text = read_text(CHAIN_SCRIPT)
        self.assertIn("mnemonic: TEST_MNEMONIC", text)
        block = re.search(r"export const TEST_KEYS = \[(.*?)\];", text, re.S).group(1)
        self.assertEqual(tuple(re.findall(r"'(0x[0-9a-f]+)'", block)), TEST_KEYS)


class ScopeTest(unittest.TestCase):
    def test_each_specs_reason_is_on_exactly_its_files_once(self):
        reasons = [(e.target, r) for e in load_manifest(MANIFEST).entries if e.change is not None
                   for r in split_reasons(e.change)]
        for tag, files in TAGS.items():
            with self.subTest(tag=tag):
                self.assertEqual(sorted(t for t, r in reasons if r.startswith(tag)), sorted(files))

    def test_the_e2e_js_files_keep_their_earlier_reasons_first(self):
        changes = {e.target: e.change for e in load_manifest(MANIFEST).entries}
        for rel in CJS_FILES:
            with self.subTest(file=rel):
                tags = [r.split(": ", 1)[0] for r in split_reasons(changes[rel])]
                self.assertEqual(tags, ["S1.1b (#19)", "S1.2 (#4)", "S1.5b (#49)"])


if __name__ == "__main__":
    unittest.main()
