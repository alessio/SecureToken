"""Verification against temporary fixture trees.

The four cases the spec names are in `SpecCasesTest`: an identical file passes, a modified
file fails, a missing file fails, and a junk file fails.
"""
import os
import tempfile
import unittest

from fixture import changed_entry, entry, manifest_text, write_tree
from importcheck.manifest import parse_manifest
from importcheck.verify import find_unaccounted, verify, verify_sources, verify_targets

# A triple-quoted literal, so that the SPDX line ends right after the identifier (test_repo_licence scans this file).
SOL = b"""// SPDX-License-Identifier: CC0-1.0
pragma solidity 0.8.24;
"""
TOML = b'remappings = ["@openzeppelin/=../js/node_modules/@openzeppelin/"]\n'
TOML_FIXED = b'remappings = ["@openzeppelin/=../packages/e2e-js/node_modules/@openzeppelin/"]\n'


def kinds(problems):
    return sorted((p.kind, p.path) for p in problems)


class _Trees(unittest.TestCase):
    """Gives each test a fresh target tree and a fresh source (ZIP) tree."""

    def setUp(self):
        self._dirs = [tempfile.TemporaryDirectory() for _ in range(2)]
        self.target, self.source = (d.name for d in self._dirs)

    def tearDown(self):
        for d in self._dirs:
            d.cleanup()


class SpecCasesTest(_Trees):
    def setUp(self):
        super().setUp()
        self.manifest = parse_manifest(manifest_text(
            {"contracts/src/T.sol": entry("foundry/src/T.sol", SOL)}))
        write_tree(self.source, {"foundry/src/T.sol": SOL})

    def test_identical_file_passes(self):
        write_tree(self.target, {"contracts/src/T.sol": SOL})
        self.assertEqual(verify(self.manifest, self.target), [])
        self.assertEqual(verify(self.manifest, self.target, self.source), [])

    def test_modified_file_fails(self):
        write_tree(self.target, {"contracts/src/T.sol": SOL + b"// tampered\n"})
        expected = [("mismatch", "contracts/src/T.sol")]
        self.assertEqual(kinds(verify(self.manifest, self.target)), expected)
        self.assertEqual(kinds(verify(self.manifest, self.target, self.source)), expected)

    def test_missing_file_fails(self):
        expected = [("missing", "contracts/src/T.sol")]
        self.assertEqual(kinds(verify(self.manifest, self.target)), expected)
        self.assertEqual(kinds(verify(self.manifest, self.target, self.source)), expected)

    def test_junk_file_fails(self):
        for junk in ("contracts/.DS_Store", "__MACOSX/contracts/._T.sol", "contracts/src/._T.sol"):
            with self.subTest(junk=junk), tempfile.TemporaryDirectory() as target:
                write_tree(target, {"contracts/src/T.sol": SOL, junk: b"\x00\x05\x16\x07"})
                problems = verify(self.manifest, target)
                self.assertEqual([p.kind for p in problems], ["junk"])
                self.assertTrue(junk.startswith(problems[0].path))


class TargetTest(_Trees):
    def test_changed_entry_passes_against_its_recorded_hash(self):
        m = parse_manifest(manifest_text(
            {"contracts/foundry.toml": changed_entry("foundry/foundry.toml", TOML, TOML_FIXED)}))
        write_tree(self.target, {"contracts/foundry.toml": TOML_FIXED})
        self.assertEqual(verify_targets(m, self.target), [])

    def test_changed_entry_fails_if_target_still_equals_source(self):
        m = parse_manifest(manifest_text(
            {"contracts/foundry.toml": changed_entry("foundry/foundry.toml", TOML, TOML_FIXED)}))
        write_tree(self.target, {"contracts/foundry.toml": TOML})
        self.assertEqual(kinds(verify_targets(m, self.target)),
                         [("mismatch", "contracts/foundry.toml")])

    def test_directory_in_place_of_file_fails(self):
        m = parse_manifest(manifest_text({"a/b": entry("b", SOL)}))
        os.makedirs(os.path.join(self.target, "a", "b"))
        self.assertEqual(kinds(verify_targets(m, self.target)), [("not-a-file", "a/b")])

    def test_symlinked_file_fails(self):
        m = parse_manifest(manifest_text({"a/b": entry("b", SOL)}))
        write_tree(self.target, {"real": SOL})
        os.makedirs(os.path.join(self.target, "a"))
        os.symlink(os.path.join(self.target, "real"), os.path.join(self.target, "a", "b"))
        self.assertEqual(kinds(verify_targets(m, self.target)), [("not-a-file", "a/b")])

    def test_path_through_symlinked_directory_fails(self):
        m = parse_manifest(manifest_text({"a/b": entry("b", SOL)}))
        write_tree(self.target, {"real/b": SOL})
        os.symlink(os.path.join(self.target, "real"), os.path.join(self.target, "a"))
        self.assertEqual(kinds(verify_targets(m, self.target)), [("not-a-file", "a/b")])

    def test_reports_every_problem_in_target_order(self):
        m = parse_manifest(manifest_text({
            "z": entry("z", b"z"), "a": entry("a", b"a"), "m": entry("m", b"m")}))
        write_tree(self.target, {"m": b"changed"})
        self.assertEqual([(p.kind, p.path) for p in verify_targets(m, self.target)],
                         [("missing", "a"), ("mismatch", "m"), ("missing", "z")])

    def test_problem_has_readable_text(self):
        m = parse_manifest(manifest_text({"a": entry("a", b"a")}))
        (problem,) = verify_targets(m, self.target)
        self.assertIn("missing", str(problem))
        self.assertIn("a", str(problem))

    def test_junk_inside_git_directory_is_ignored(self):
        m = parse_manifest(manifest_text({"a": entry("a", b"a")}))
        write_tree(self.target, {"a": b"a", ".git/.DS_Store": b""})
        self.assertEqual(verify(m, self.target), [])


class SourceTest(_Trees):
    def test_source_that_differs_from_manifest_fails(self):
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.target, {"t/a": b"a"})
        write_tree(self.source, {"a": b"not a"})
        self.assertEqual(kinds(verify(m, self.target, self.source)), [("source-mismatch", "a")])

    def test_missing_source_fails(self):
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.target, {"t/a": b"a"})
        self.assertEqual(kinds(verify_sources(m, self.source)), [("source-missing", "a")])

    def test_changed_entry_checks_source_against_source_sha256(self):
        m = parse_manifest(manifest_text(
            {"contracts/foundry.toml": changed_entry("foundry/foundry.toml", TOML, TOML_FIXED)}))
        write_tree(self.source, {"foundry/foundry.toml": TOML})
        self.assertEqual(verify_sources(m, self.source), [])
        write_tree(self.source, {"foundry/foundry.toml": TOML_FIXED})
        self.assertEqual(kinds(verify_sources(m, self.source)),
                         [("source-mismatch", "foundry/foundry.toml")])

    def test_symlinked_source_fails(self):
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.source, {"real": b"a"})
        os.symlink(os.path.join(self.source, "real"), os.path.join(self.source, "a"))
        problems = kinds(verify_sources(m, self.source))
        self.assertIn(("source-not-a-file", "a"), problems)

    def test_unaccounted_source_file_fails(self):
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.source, {"a": b"a", "foundry/foundry/extra.sol": b"x"})
        self.assertEqual(find_unaccounted(m, self.source), ["foundry/foundry/extra.sol"])
        self.assertEqual(kinds(verify_sources(m, self.source)),
                         [("unaccounted", "foundry/foundry/extra.sol")])

    def test_junk_in_source_is_implicitly_dropped(self):
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.source, {"a": b"a", ".DS_Store": b"", "__MACOSX/._a": b""})
        self.assertEqual(verify_sources(m, self.source), [])

    def test_ordinary_file_inside_a_junk_directory_is_implicitly_dropped(self):
        # The file's own name is not junk, so only pruning the __MACOSX directory skips it.
        m = parse_manifest(manifest_text({"t/a": entry("a", b"a")}))
        write_tree(self.source, {"a": b"a", "__MACOSX/Secure ERC20/README.md": b"resource fork"})
        self.assertEqual(find_unaccounted(m, self.source), [])
        self.assertEqual(verify_sources(m, self.source), [])

    def test_dropped_duplicate_passes(self):
        m = parse_manifest(manifest_text(
            {"t/a": entry("a", b"a")},
            dropped=[{"reason": "duplicate", "files": {"foundry/a": "a"}}]))
        write_tree(self.source, {"a": b"a", "foundry/a": b"a"})
        self.assertEqual(verify_sources(m, self.source), [])

    def test_dropped_file_that_is_not_a_duplicate_fails(self):
        m = parse_manifest(manifest_text(
            {"t/a": entry("a", b"a")},
            dropped=[{"reason": "duplicate", "files": {"foundry/a": "a"}}]))
        write_tree(self.source, {"a": b"a", "foundry/a": b"newer"})
        self.assertEqual(kinds(verify_sources(m, self.source)),
                         [("not-a-duplicate", "foundry/a")])

    def test_dropped_superseded_file_passes_without_comparison(self):
        m = parse_manifest(manifest_text(
            {"t/a": entry("a", b"a")},
            dropped=[{"reason": "older version", "files": {"foundry/a": None}}]))
        write_tree(self.source, {"a": b"a", "foundry/a": b"older"})
        self.assertEqual(verify_sources(m, self.source), [])

    def test_dropped_file_missing_from_source_fails(self):
        m = parse_manifest(manifest_text(
            {"t/a": entry("a", b"a")},
            dropped=[{"reason": "older version", "files": {"foundry/a": None}}]))
        write_tree(self.source, {"a": b"a"})
        self.assertEqual(kinds(verify_sources(m, self.source)),
                         [("dropped-missing", "foundry/a")])


if __name__ == "__main__":
    unittest.main()
