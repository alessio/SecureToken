"""The JS suites that moved from ganache to anvil (S1.5c, #50) start it through tools/test-chain.

S1.5b (#49) adds packages/e2e-js's two files here.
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
FILES = (CHAIN_TEST, HELPERS, CHAIN_SCRIPT)

# ganache's four deterministic accounts, which the console's local chain keeps (public test keys).
TEST_KEYS = (
    "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d",
    "0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1",
    "0x6370fd033278c143179d81c5526140625662b8daa446c22ee2d73db3707e620c",
    "0x646f1ce2fdad0e6deeeb5c7e8e5543bdde65e86029e2fd9fc169899c440a7913",
)
TAG = "S1.5c (#50): "


def read_text(rel):
    with open(os.path.join(REPO_ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class LauncherTest(unittest.TestCase):
    def test_each_file_imports_the_launcher_and_the_import_resolves_to_it(self):
        for rel in FILES:
            with self.subTest(file=rel):
                self.assertIn(IMPORT, read_text(rel))
                self.assertEqual(join_reference(os.path.dirname(rel), [SPECIFIER]), LAUNCHER)
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, *LAUNCHER.split("/"))))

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
    def test_entries_with_an_s15c_reason_are_exactly_the_three_files(self):
        tagged = {e.target for e in load_manifest(MANIFEST).entries
                  if e.change is not None and any(r.startswith(TAG) for r in split_reasons(e.change))}
        self.assertEqual(tagged, set(FILES))


if __name__ == "__main__":
    unittest.main()
