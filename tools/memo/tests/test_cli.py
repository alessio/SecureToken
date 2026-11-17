import io
import tempfile
import unittest
from contextlib import redirect_stdout

from memo.__main__ import main
from memo.backends import DiskBackend


class CliTest(unittest.TestCase):
    def test_clear_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as root:
            DiskBackend(root, 10).set_text("aa01", "1")
            with self.assertRaises(SystemExit):
                main(["--dir", root, "clear"])
            self.assertEqual(DiskBackend(root, 10).stats()["entries"], 1)

    def test_clear_with_yes(self):
        with tempfile.TemporaryDirectory() as root:
            DiskBackend(root, 10).set_text("aa01", "1")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["--dir", root, "clear", "--yes"]), 0)
            self.assertIn("cleared 1", out.getvalue())

    def test_stats(self):
        with tempfile.TemporaryDirectory() as root:
            out = io.StringIO()
            with redirect_stdout(out):
                main(["--dir", root, "stats"])
            self.assertIn("entries: 0", out.getvalue())
