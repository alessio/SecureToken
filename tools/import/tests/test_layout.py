"""The committed manifest follows the S1.1 layout table (issue #3).

These tests read tools/import/manifest.json. They pin the layout decisions: one canonical
copy of each file, the canonical token, no dropped tree imported, no junk or build output,
and every change carrying a reason that follows the change-reason rule (importcheck.reasons).
"""
import os
import unittest

from importcheck.junk import is_junk
from importcheck.manifest import load_manifest
from importcheck.reasons import PATH_FIX, change_reason_problems, split_reasons

MANIFEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "manifest.json")

EXACT = {
    "foundry/src/TwoFactorToken.sol": "contracts/src/TwoFactorToken.sol",
    "foundry/run_mutants.py": "contracts/run_mutants.py",
    "foundry/echidna.yaml": "contracts/echidna.yaml",
    "foundry/foundry.toml": "contracts/foundry.toml",
    "TwoFactorToken_flow_guide.pdf": "docs/guide/TwoFactorToken_flow_guide.pdf",
    "README.md": "docs/secure-erc20-README.md",
}
PREFIXES = [
    ("foundry/test/", "contracts/test/"),
    ("authenticator/", "packages/authenticator-core/"),
    ("js/", "packages/e2e-js/"),
    ("console/", "apps/console/"),
    ("apps/", "apps/mobile/"),
    ("rust/", "ports/rust/"),
    ("kotlin/", "ports/kotlin/"),
    ("swift/", "ports/swift/"),
    ("enterprise/", "enterprise/"),
    ("migration/", "migration/"),
    ("Experimental code/", "research/pending-enroll/"),
    ("docs/", "docs/"),
    ("diagrams/", "diagrams/"),
    ("assets/", "assets/"),
]
BUILD_OUTPUTS = {"node_modules", "out", "cache", "target", ".build", "build", "echidna-corpus"}
# `Path fix:` is S1.1's prefix (#3): exactly these nine files have it, and no later spec adds one.
PATH_FIX_FILES = {
    "apps/mobile/README.md",
    "contracts/foundry.toml",
    "docs/secure-erc20-README.md",
    "enterprise/README.md",
    "enterprise/foundry.toml",
    "migration/foundry.toml",
    "packages/authenticator-core/README.md",
    "ports/kotlin/README.md",
    "ports/kotlin/run-tests.sh",
}


def expected_target(source):
    if source in EXACT:
        return EXACT[source]
    for src, dst in PREFIXES:
        if source.startswith(src):
            return dst + source[len(src):]
    return None


class LayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_manifest(MANIFEST)
        cls.by_target = {e.target: e for e in cls.manifest.entries}
        cls.by_source = {e.source: e for e in cls.manifest.entries}
        cls.dropped = {d.source: d for d in cls.manifest.dropped}

    def test_every_entry_follows_the_layout_table(self):
        for e in self.manifest.entries:
            with self.subTest(source=e.source):
                self.assertEqual(e.target, expected_target(e.source))

    def test_canonical_token_is_v5_with_erc1271_and_only_the_licence_changed(self):
        e = self.by_target["contracts/src/TwoFactorToken.sol"]
        self.assertEqual(e.source, "foundry/src/TwoFactorToken.sol")
        # D1.4b (#87) changed the SPDX line and nothing else, so the only reason is that spec's.
        self.assertEqual(split_reasons(e.change), [
            "D1.4b (#87): the licence identifier is CC0-1.0 (was MIT); "
            "the owner licensed the project CC0-1.0 on #69. No other change."])

    def test_foundry_suite_and_tooling_are_imported(self):
        for name in ("test/EnrollmentTest.t.sol", "test/TwoFactorHandler.sol",
                     "test/TwoFactorInvariants.t.sol", "test/Vm.sol",
                     "test/echidna/EchidnaTwoFactor.sol", "test/echidna/TokenUnderTest.sol",
                     "run_mutants.py", "echidna.yaml", "foundry.toml"):
            with self.subTest(name=name):
                self.assertEqual(self.by_target["contracts/" + name].source, "foundry/" + name)

    def test_every_component_is_imported(self):
        for src, dst in PREFIXES:
            with self.subTest(component=src):
                self.assertTrue(any(t.startswith(dst) for t in self.by_target), dst)

    def test_later_next_steps_status_and_root_only_docs_are_kept(self):
        self.assertEqual(self.by_target["docs/next_steps_status.md"].source,
                         "docs/next_steps_status.md")
        self.assertIn("docs/enterprise_mpc_design.md", self.by_target)
        older = self.dropped["foundry/docs/next_steps_status.md"]
        self.assertIsNone(older.same_as)

    def test_approved_binaries_are_imported(self):
        for target in ("docs/guide/TwoFactorToken_flow_guide.pdf", "assets/hacker-workstation.jpg"):
            self.assertIn(target, self.by_target)
        for name in ("account_lifecycle", "architecture", "end_to_end_flow", "enrollment_flow",
                     "recovery_state_machine", "transfer_flow"):
            for ext in (".png", ".svg"):
                self.assertIn(f"diagrams/{name}{ext}", self.by_target)

    def test_duplicate_trees_and_ecdsa_only_copies_are_dropped(self):
        for e in self.manifest.entries:
            with self.subTest(source=e.source):
                self.assertFalse(e.source.startswith(("foundry/foundry/", "foundry/contracts/",
                                                      "contracts/")))
                self.assertFalse(e.target.startswith("foundry/"))
        for source in ("contracts/TwoFactorToken.sol", "foundry/contracts/TwoFactorToken.sol",
                       "foundry/foundry/src/TwoFactorToken.sol", "foundry/README.md"):
            self.assertIn(source, self.dropped)

    def test_only_foundry_suite_files_come_from_foundry(self):
        for e in self.manifest.entries:
            if e.source.startswith("foundry/"):
                with self.subTest(source=e.source):
                    self.assertTrue(e.source in EXACT or e.source.startswith("foundry/test/"))

    def test_no_junk_or_build_output(self):
        for e in self.manifest.entries:
            for path in (e.target, e.source):
                parts = path.split("/")
                with self.subTest(path=path):
                    self.assertFalse(any(is_junk(p) for p in parts))
                    self.assertFalse(BUILD_OUTPUTS.intersection(parts[:-1]))

    def test_every_change_reason_follows_the_rule(self):
        for e in self.manifest.entries:
            if e.change is not None:
                with self.subTest(target=e.target):
                    self.assertEqual(change_reason_problems(e.target, e.change), [], e.change)

    def test_path_fix_reasons_are_s1_1s_nine_files(self):
        # S1.2 (#4), test case 11: pins the files that may carry a `Path fix:` reason.
        tagged = {e.target for e in self.manifest.entries
                  if e.change is not None and any(r.startswith(PATH_FIX) for r in split_reasons(e.change))}
        self.assertEqual(tagged, PATH_FIX_FILES)


if __name__ == "__main__":
    unittest.main()
