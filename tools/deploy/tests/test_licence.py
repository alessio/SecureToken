"""Spec #87 tests 2 and 3: the licence rules (pure functions) and the LICENSE file check."""
import hashlib
import json
import unittest
from pathlib import Path

from deploytool import artefacts
from deploytool.licence import (EXEMPT, LICENCE_SHA256, LICENCE_SIZE, PROJECT_LICENCE, file_problems,
                                is_third_party, licence_file_problems, spdx_ids, standard_input_problems)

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


SOURCE_NAMES = sorted(json.loads((Path(__file__).parent / "fixtures" / "artifact.json").read_text())
                      ["metadata"]["sources"])
TOKEN = "src/TwoFactorToken.sol"
RELEASE_INPUT = "releases/v9.9.9/artefacts/TwoFactorToken.standard-input.json"


def export_shaped(token_licence=CC0, overrides=None):
    """A file shaped like the export (`artefacts.dumps`): one source per name of the real build."""
    sources = {}
    for name in SOURCE_NAMES:
        licence = token_licence if name == TOKEN else MIT
        sources[name] = {"content": licence + "pragma solidity 0.8.24;\n"}
    sources.update(overrides or {})
    return artefacts.dumps({"language": "Solidity", "sources": sources, "settings": {}})


def input_problems(text, path=RELEASE_INPUT):
    return problems(path, text)


class TestStandardInput(unittest.TestCase):
    """Spec #68 test 6: a standard-JSON input is read as JSON, each embedded project source is checked."""

    def test_6a_export_shaped_file_is_clean(self):
        self.assertEqual(len(SOURCE_NAMES), 16)
        self.assertEqual(sum(is_third_party(n) for n in SOURCE_NAMES), 15)
        self.assertEqual(input_problems(export_shaped()), [])
        self.assertEqual(standard_input_problems(RELEASE_INPUT, export_shaped()), [])

    def test_6b_project_source_must_be_cc0(self):
        [p] = input_problems(export_shaped(token_licence=MIT))
        for part in (RELEASE_INPUT, "source src/TwoFactorToken.sol", "MIT", "expected CC0-1.0"):
            self.assertIn(part, p)
        mixed = export_shaped(overrides={TOKEN: {"content": CC0 + MIT}})
        self.assertEqual(len(input_problems(mixed)), 1)
        none = export_shaped(overrides={TOKEN: {"content": "pragma solidity 0.8.24;\n"}})
        self.assertEqual(input_problems(none), [])

    def test_6c_classification(self):
        def one(name):
            return input_problems(artefacts.dumps({"sources": {name: {"content": MIT}}}))
        for name in ("node_modules/a.sol", "x/node_modules/b.sol"):
            with self.subTest(name=name):
                self.assertTrue(is_third_party(name))
                self.assertEqual(one(name), [])
        for name in ("src/node_modulesX/a.sol", "lib/a.sol", "node_modules.sol"):
            with self.subTest(name=name):
                self.assertFalse(is_third_party(name))
                self.assertEqual(len(one(name)), 1)

    def test_6d_malformed_input_is_one_problem(self):
        cases = ["{", "[]", "{}", '{"sources": []}',
                 '{"sources": {"src/A.sol": {"urls": ["x"]}}}',
                 '{"sources": {"src/A.sol": {"content": 1}}}',
                 '{"sources": {"node_modules/B.sol": {"urls": ["x"]}}}']
        for text in cases:
            with self.subTest(text=text):
                [p] = input_problems(text)
                self.assertIn(RELEASE_INPUT, p)
        self.assertIn("not valid JSON", input_problems("{")[0])
        self.assertIn("no sources object", input_problems("{}")[0])
        self.assertIn("source src/A.sol has no content", input_problems('{"sources": {"src/A.sol": {}}}')[0])

    def test_6e_scope(self):
        self.assertEqual(input_problems(export_shaped(), "x/Foo.standard-input.json"), [])
        self.assertEqual(len(input_problems(export_shaped(token_licence=MIT), "x/Foo.standard-input.json")), 1)
        # Other JSON still gets the line scan: the identifier is read as `MIT\npragma ...`, so it is flagged.
        self.assertGreaterEqual(len(input_problems(export_shaped(), "x/other.json")), 1)
        self.assertEqual(input_problems(export_shaped(token_licence=MIT), FIXTURES + "a.standard-input.json"), [])
        self.assertEqual(EXEMPT, (FIXTURES,))


if __name__ == "__main__":
    unittest.main()
