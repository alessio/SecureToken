import json
import os
import tempfile
import unittest

from fixture import changed_entry, entry, manifest_text, sha
from importcheck.manifest import ManifestError, load_manifest, parse_manifest


class ParseManifestTest(unittest.TestCase):
    def test_parses_unchanged_entry(self):
        m = parse_manifest(manifest_text({"contracts/src/T.sol": entry("foundry/src/T.sol", b"x")}))
        (e,) = m.entries
        self.assertEqual(e.target, "contracts/src/T.sol")
        self.assertEqual(e.source, "foundry/src/T.sol")
        self.assertEqual(e.sha256, sha(b"x"))
        self.assertEqual(e.source_sha256, sha(b"x"))
        self.assertIsNone(e.change)

    def test_parses_changed_entry(self):
        m = parse_manifest(manifest_text(
            {"a/foundry.toml": changed_entry("foundry.toml", b"old", b"new", "Path fix: remap")}))
        (e,) = m.entries
        self.assertEqual(e.sha256, sha(b"new"))
        self.assertEqual(e.source_sha256, sha(b"old"))
        self.assertEqual(e.change, "Path fix: remap")

    def test_entries_are_sorted_by_target(self):
        m = parse_manifest(manifest_text({"b/x": entry("x", b"1"), "a/y": entry("y", b"2")}))
        self.assertEqual([e.target for e in m.entries], ["a/y", "b/x"])

    def test_source_paths_may_contain_spaces(self):
        m = parse_manifest(manifest_text(
            {"research/pending-enroll/README.md": entry("Experimental code/README.md", b"r")}))
        self.assertEqual(m.entries[0].source, "Experimental code/README.md")

    def test_parses_dropped_groups(self):
        m = parse_manifest(manifest_text(
            {"apps/README.md": entry("apps/README.md", b"r")},
            dropped=[
                {"reason": "duplicate", "files": {"foundry/apps/README.md": "apps/README.md"}},
                {"reason": "older version", "files": {"foundry/README.md": None}},
            ]))
        by_source = {d.source: d for d in m.dropped}
        self.assertEqual(by_source["foundry/apps/README.md"].same_as, "apps/README.md")
        self.assertEqual(by_source["foundry/apps/README.md"].reason, "duplicate")
        self.assertIsNone(by_source["foundry/README.md"].same_as)

    def test_description_is_allowed(self):
        m = parse_manifest(manifest_text({}, description="Secure ERC20 import"))
        self.assertEqual(m.entries, ())


class RejectManifestTest(unittest.TestCase):
    def assertRejected(self, text):
        with self.assertRaises(ManifestError):
            parse_manifest(text)

    def test_rejects_invalid_json(self):
        self.assertRejected("{not json")

    def test_rejects_non_object(self):
        self.assertRejected("[]")

    def test_rejects_missing_or_wrong_version(self):
        self.assertRejected(json.dumps({"files": {}}))
        self.assertRejected(json.dumps({"version": 2, "files": {}}))
        self.assertRejected(json.dumps({"version": "1", "files": {}}))
        self.assertRejected(json.dumps({"version": 1.0, "files": {}}))

    def test_rejects_boolean_version(self):
        # In Python, True == 1, so only the type check rejects this.
        self.assertRejected(json.dumps({"version": True, "files": {}}))

    def test_rejects_missing_files(self):
        self.assertRejected(json.dumps({"version": 1}))

    def test_rejects_unknown_top_level_key(self):
        self.assertRejected(manifest_text({}, extra_key=1))

    def test_rejects_duplicate_target(self):
        e = json.dumps(entry("x", b"1"))
        self.assertRejected('{"version": 1, "files": {"a": %s, "a": %s}}' % (e, e))

    def test_rejects_duplicate_key_inside_entry(self):
        self.assertRejected(
            '{"version": 1, "files": {"a": {"source": "x", "source": "y", "sha256": "%s"}}}'
            % sha(b"1"))

    def test_rejects_unsafe_target_paths(self):
        for bad in ("", "/etc/passwd", "../x", "a/../b", "a/./b", "./a", "a//b", "a/",
                    "a\\b", "C:/x", "a\x00b", ".", ".."):
            with self.subTest(path=bad):
                self.assertRejected(manifest_text({bad: entry("x", b"1")}))

    def test_rejects_unsafe_source_paths(self):
        for bad in ("", "/x", "../x", "a/../b", "a\\b"):
            with self.subTest(path=bad):
                self.assertRejected(manifest_text({"a": entry(bad, b"1")}))

    def test_rejects_non_string_source(self):
        self.assertRejected(manifest_text({"a": {"source": 1, "sha256": sha(b"1")}}))

    def test_rejects_bad_sha256(self):
        for bad in ("", "abc", sha(b"1").upper(), sha(b"1")[:-1] + "g", sha(b"1") + "0", 5):
            with self.subTest(sha256=bad):
                self.assertRejected(manifest_text({"a": {"source": "x", "sha256": bad}}))

    def test_rejects_missing_sha256(self):
        self.assertRejected(manifest_text({"a": {"source": "x"}}))

    def test_rejects_unknown_entry_key(self):
        e = entry("x", b"1")
        e["sha"] = e["sha256"]
        self.assertRejected(manifest_text({"a": e}))

    def test_rejects_change_without_source_sha256(self):
        e = entry("x", b"1")
        e["change"] = "Path fix"
        self.assertRejected(manifest_text({"a": e}))

    def test_rejects_source_sha256_without_change(self):
        e = changed_entry("x", b"old", b"new")
        del e["change"]
        self.assertRejected(manifest_text({"a": e}))

    def test_rejects_empty_change_reason(self):
        self.assertRejected(manifest_text({"a": changed_entry("x", b"old", b"new", "  ")}))

    def test_rejects_change_that_changes_nothing(self):
        self.assertRejected(manifest_text({"a": changed_entry("x", b"same", b"same")}))

    def test_rejects_source_imported_twice(self):
        self.assertRejected(manifest_text({"a": entry("x", b"1"), "b": entry("x", b"1")}))

    def test_rejects_dropped_file_that_is_also_imported(self):
        self.assertRejected(manifest_text(
            {"a": entry("x", b"1")}, dropped=[{"reason": "dup", "files": {"x": None}}]))

    def test_rejects_file_dropped_twice(self):
        self.assertRejected(manifest_text({}, dropped=[
            {"reason": "one", "files": {"x": None}},
            {"reason": "two", "files": {"x": None}},
        ]))

    def test_rejects_same_as_that_is_not_imported(self):
        self.assertRejected(manifest_text(
            {"a": entry("x", b"1")}, dropped=[{"reason": "dup", "files": {"y": "z"}}]))

    def test_rejects_dropped_group_without_reason(self):
        self.assertRejected(manifest_text({}, dropped=[{"files": {"x": None}}]))
        self.assertRejected(manifest_text({}, dropped=[{"reason": "", "files": {"x": None}}]))

    def test_rejects_malformed_dropped_section(self):
        self.assertRejected(manifest_text({}, dropped={"x": None}))
        self.assertRejected(manifest_text({}, dropped=[{"reason": "r", "files": ["x"]}]))
        self.assertRejected(manifest_text({}, dropped=[{"reason": "r", "files": {"x": None},
                                                        "extra": 1}]))
        self.assertRejected(manifest_text({}, dropped=[{"reason": "r", "files": {"../x": None}}]))


class LoadManifestTest(unittest.TestCase):
    def test_loads_from_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "manifest.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write(manifest_text({"a": entry("x", b"1")}))
            self.assertEqual(load_manifest(path).entries[0].target, "a")

    def test_missing_file_is_a_manifest_error(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ManifestError):
                load_manifest(os.path.join(root, "absent.json"))

    def test_file_that_is_not_utf8_is_a_manifest_error(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "manifest.json")
            with open(path, "wb") as f:
                f.write(b'{"version": 1, "files": {}, "description": "\xff"}')
            with self.assertRaises(ManifestError):
                load_manifest(path)


if __name__ == "__main__":
    unittest.main()
