"""Spec #87 test 4: every tracked file of the real repository carries the project licence."""
import json
import os
import subprocess
import unittest
from pathlib import Path

from deploytool.licence import EXEMPT, file_problems, licence_file_problems, spdx_ids

ROOT = Path(__file__).resolve().parents[3]


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p.decode() for p in out.split(b"\0") if p]


class TestRepoLicence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = tracked()

    def test_4a_every_tracked_file_passes(self):
        found = []
        for path in self.files:
            full = ROOT / path
            if full.is_symlink() or not full.is_file():
                continue
            found += file_problems(path, full.read_bytes())
        self.assertEqual(found, [])

    def test_4b_licence_file(self):
        self.assertIn("LICENSE", self.files)
        full = ROOT / "LICENSE"
        self.assertTrue(full.is_file() and not full.is_symlink())
        self.assertEqual(licence_file_problems(full.read_bytes()), [])

    def test_4c_no_stale_exemption(self):
        for prefix in EXEMPT:
            with self.subTest(prefix=prefix):
                self.assertTrue(any(p.startswith(prefix) for p in self.files))

    def test_4d_no_vendored_code(self):
        bad = [p for p in self.files if p.startswith(("node_modules/", "lib/", "contracts/lib/"))]
        self.assertEqual(bad, [])

    def test_4e_release_standard_input(self):
        path = "releases/v0.1.0-testnet/artefacts/TwoFactorToken.standard-input.json"
        self.assertIn(path, self.files)
        data = (ROOT / path).read_bytes()
        self.assertEqual(file_problems(path, data), [])
        token = json.loads(data)["sources"]["src/TwoFactorToken.sol"]["content"]
        self.assertEqual(spdx_ids(token), ["CC0-1.0"])


if __name__ == "__main__":
    unittest.main()
