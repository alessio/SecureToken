import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from fixture import entry, manifest_text, write_tree
from importcheck.cli import main


class CliTest(unittest.TestCase):
    def setUp(self):
        self._dirs = [tempfile.TemporaryDirectory() for _ in range(3)]
        self.target, self.source, self.etc = (d.name for d in self._dirs)
        self.manifest = os.path.join(self.etc, "manifest.json")
        with open(self.manifest, "w", encoding="utf-8") as f:
            f.write(manifest_text({"t/a": entry("a", b"a"), "t/b": entry("b", b"b")}))

    def tearDown(self):
        for d in self._dirs:
            d.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--manifest", self.manifest, "--root", self.target, *args])
        return code, out.getvalue(), err.getvalue()

    def test_ok_tree_exits_zero(self):
        write_tree(self.target, {"t/a": b"a", "t/b": b"b"})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("OK", out)
        self.assertIn("2 files", out)

    def test_problems_exit_one_and_are_listed(self):
        write_tree(self.target, {"t/a": b"changed", "x/.DS_Store": b""})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("mismatch: t/a", out)
        self.assertIn("missing: t/b", out)
        self.assertIn("junk: x/.DS_Store", out)
        self.assertIn("3 problems", out)

    def test_source_mode(self):
        write_tree(self.target, {"t/a": b"a", "t/b": b"b"})
        write_tree(self.source, {"a": b"a", "b": b"b"})
        code, out, _ = self.run_cli("--source", self.source)
        self.assertEqual(code, 0, out)
        self.assertIn("source", out)
        write_tree(self.source, {"stray.txt": b"s"})
        code, out, _ = self.run_cli("--source", self.source)
        self.assertEqual(code, 1)
        self.assertIn("unaccounted: stray.txt", out)

    def test_invalid_manifest_exits_two(self):
        with open(self.manifest, "w", encoding="utf-8") as f:
            f.write('{"version": 1, "files": {"../escape": {}}}')
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("manifest", err)
        self.assertEqual(out, "")

    def test_manifest_that_is_not_utf8_exits_two(self):
        with open(self.manifest, "wb") as f:
            f.write(b'{"version": 1, "files": {}, "description": "\xff"}')
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("UTF-8", err)
        self.assertEqual(out, "")

    def test_missing_root_exits_two(self):
        code, _, err = self.run_cli_with_root(os.path.join(self.etc, "absent"))
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def test_missing_source_dir_exits_two(self):
        write_tree(self.target, {"t/a": b"a", "t/b": b"b"})
        code, _, err = self.run_cli("--source", os.path.join(self.etc, "absent"))
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def run_cli_with_root(self, root):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--manifest", self.manifest, "--root", root])
        return code, out.getvalue(), err.getvalue()


if __name__ == "__main__":
    unittest.main()
