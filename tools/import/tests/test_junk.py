import os
import tempfile
import unittest

from fixture import write_tree
from importcheck.junk import find_junk, is_junk


class IsJunkTest(unittest.TestCase):
    def test_macos_junk_names(self):
        for name in (".DS_Store", "__MACOSX", "._TwoFactorToken.sol", "._"):
            with self.subTest(name=name):
                self.assertTrue(is_junk(name))

    def test_ordinary_names(self):
        for name in ("README.md", ".gitignore", "DS_Store", "MACOSX", "_x", ".x", "a._b"):
            with self.subTest(name=name):
                self.assertFalse(is_junk(name))


class FindJunkTest(unittest.TestCase):
    def test_clean_tree(self):
        with tempfile.TemporaryDirectory() as root:
            write_tree(root, {"a/b.txt": b"x", "rust/.gitignore": b"/target\n"})
            self.assertEqual(find_junk(root), [])

    def test_finds_nested_junk_files(self):
        with tempfile.TemporaryDirectory() as root:
            write_tree(root, {"a/.DS_Store": b"", "a/b/._c.sol": b"", "ok.txt": b""})
            self.assertEqual(find_junk(root), ["a/.DS_Store", "a/b/._c.sol"])

    def test_reports_junk_directory_once(self):
        with tempfile.TemporaryDirectory() as root:
            write_tree(root, {"__MACOSX/x/._y": b"", "__MACOSX/.DS_Store": b""})
            self.assertEqual(find_junk(root), ["__MACOSX"])

    def test_skips_git_directory(self):
        with tempfile.TemporaryDirectory() as root:
            write_tree(root, {".git/objects/.DS_Store": b"", "src/x.sol": b""})
            self.assertEqual(find_junk(root), [])

    def test_custom_skip_dirs(self):
        with tempfile.TemporaryDirectory() as root:
            write_tree(root, {"node_modules/.DS_Store": b"", ".git/.DS_Store": b""})
            self.assertEqual(find_junk(root, skip_dirs=("node_modules",)), [".git/.DS_Store"])

    def test_does_not_follow_symlinked_directories(self):
        with tempfile.TemporaryDirectory() as outside, tempfile.TemporaryDirectory() as root:
            write_tree(outside, {".DS_Store": b""})
            os.symlink(outside, os.path.join(root, "link"))
            self.assertEqual(find_junk(root), [])


if __name__ == "__main__":
    unittest.main()
