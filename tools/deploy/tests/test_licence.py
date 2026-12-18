"""Spec #87 tests 2 and 3: the licence rules (pure functions) and the LICENSE file check."""
import hashlib
import unittest
from pathlib import Path

from deploytool.licence import (EXEMPT, LICENCE_SHA256, LICENCE_SIZE, PROJECT_LICENCE, file_problems,
                                licence_file_problems, spdx_ids)

ROOT = Path(__file__).resolve().parents[3]
# Built in pieces, so that this file holds no SPDX line of its own (test_repo_licence scans it).
TAG = "SPDX-License-" + "Identifier:"
CC0 = f"// {TAG} " + "CC0-1.0\n"
MIT = f"// {TAG} " + "MIT\n"
FIXTURES = "tools/deploy/tests/fixtures/sources/"


def problems(path, text):
    return file_problems(path, text if isinstance(text, bytes) else text.encode())


class TestConstants(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(PROJECT_LICENCE, "CC0-1.0")
        self.assertEqual(LICENCE_SHA256, "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499")
        self.assertEqual(LICENCE_SIZE, 7048)
        self.assertEqual(EXEMPT, (FIXTURES,))


class TestSpdxIds(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(spdx_ids(MIT), ["MIT"])
        self.assertEqual(spdx_ids(f"/* {TAG} " + "CC0-1.0 */\n"), ["CC0-1.0"])
        self.assertEqual(spdx_ids(f"<!-- {TAG} " + "CC0-1.0 -->\n"), ["CC0-1.0"])
        self.assertEqual(spdx_ids(f"<!-- {TAG} " + "MIT -->\n"), ["MIT"])
        self.assertEqual(spdx_ids("pragma solidity 0.8.24;\n"), [])
        self.assertEqual(spdx_ids(MIT + "x\n" + CC0), ["MIT", "CC0-1.0"])


class TestFileProblems(unittest.TestCase):
    def test_2a_cc0_passes_and_mit_is_one_problem(self):
        self.assertEqual(problems("a/B.sol", CC0), [])
        [p] = problems("a/B.sol", MIT)
        self.assertIn("a/B.sol", p)
        self.assertIn("MIT", p)
        self.assertIn("expected CC0-1.0", p)

    def test_2b_only_exactly_cc0_passes(self):
        for line in ("MIT OR CC0-1.0", "cc0-1.0", "CC0-1.0 and more text"):
            with self.subTest(line=line):
                self.assertEqual(len(problems("a/B.sol", f"// {TAG} " + line + "\n")), 1)
        self.assertEqual(len(problems("a/B.sol", CC0 + MIT)), 1)

    def test_2c_no_spdx_line_and_not_only_sol(self):
        self.assertEqual(problems("a/B.sol", "pragma solidity 0.8.24;\n"), [])
        self.assertEqual(len(problems("a/t.py", f'SOL = b"// {TAG} ' + 'MIT\\n"\n')), 1)

    def test_2d_exemption_is_a_path_prefix(self):
        self.assertEqual(problems(FIXTURES + "openzeppelin/x.sol", MIT), [])
        self.assertEqual(len(problems("tools/deploy/tests/fixtures/sourcesX/y.sol", MIT)), 1)
        self.assertEqual(len(problems("tools/deploy/tests/fixtures/x.sol", MIT)), 1)
        self.assertEqual(len(problems("x/" + FIXTURES + "y.sol", MIT)), 1)

    def test_2e_binary_is_skipped(self):
        self.assertEqual(file_problems("a/x.bin", b"\0" + MIT.encode()), [])
        self.assertEqual(file_problems("a/x.bin", b"\xff\xfe" + MIT.encode()), [])

    def test_2f_cargo_toml(self):
        self.assertEqual(len(problems("ports/rust/Cargo.toml", '[package]\nlicense = "MIT"\n')), 1)
        self.assertEqual(problems("ports/rust/Cargo.toml", '[package]\nlicense = "CC0-1.0"\n'), [])
        self.assertEqual(problems("ports/rust/foo.toml", '[package]\nlicense = "MIT"\n'), [])

    def test_2f_package_json(self):
        self.assertEqual(len(problems("x/package.json", '{"license": "MIT"}')), 1)
        self.assertEqual(len(problems("x/package.json", '{"license": null}')), 1)
        self.assertEqual(problems("x/package.json", '{"name": "x"}'), [])
        self.assertEqual(problems("x/package.json", '{"license": "CC0-1.0"}'), [])
        self.assertEqual(problems("x/package.json", '{"x": {"license": "MIT"}}'), [])
        [p] = problems("x/package.json", "{")
        self.assertIn("x/package.json", p)
        self.assertIn("JSON", p)


class TestLicenceFile(unittest.TestCase):
    def setUp(self):
        self.data = (ROOT / "LICENSE").read_bytes()

    def test_3_cc0_bytes_pass(self):
        self.assertEqual(len(self.data), LICENCE_SIZE)
        self.assertEqual(hashlib.sha256(self.data).hexdigest(), LICENCE_SHA256)
        self.assertEqual(licence_file_problems(self.data), [])

    def test_3_any_change_is_one_problem(self):
        for name, data in (("extra newline", self.data + b"\n"),
                           ("crlf", self.data.replace(b"\n", b"\r\n")),
                           ("truncated", self.data[:-1]), ("empty", b""),
                           ("same length, one byte changed", self.data[:-2] + b"!\n")):
            with self.subTest(name):
                [p] = licence_file_problems(data)
                self.assertIn(LICENCE_SHA256, p)
                self.assertIn(str(LICENCE_SIZE), p)
                self.assertIn(f"got {len(data)} bytes with SHA-256 {hashlib.sha256(data).hexdigest()}", p)


if __name__ == "__main__":
    unittest.main()
