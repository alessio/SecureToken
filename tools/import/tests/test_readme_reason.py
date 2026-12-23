"""Spec #68 test 2: the manifest says why docs/secure-erc20-README.md changed for D1.4 (#68)."""
import json
import os
import unittest

from importcheck.reasons import change_reason_problems, split_reasons

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = "docs/secure-erc20-README.md"
PREFIX = "D1.4 (#68): "


class ReadmeReasonTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(TOOL_DIR, "manifest.json"), encoding="utf-8") as f:
            self.entry = json.load(f)["files"][TARGET]

    def test_last_part_is_the_d14_reason(self):
        parts = split_reasons(self.entry["change"])
        self.assertGreaterEqual(len(parts), 3)
        self.assertTrue(parts[-1].startswith(PREFIX), parts[-1])
        self.assertIn("testnet only", parts[-1])
        self.assertIn("ERC-1271", parts[-1])

    def test_reason_is_valid(self):
        self.assertEqual(change_reason_problems(TARGET, self.entry["change"]), [])


if __name__ == "__main__":
    unittest.main()
