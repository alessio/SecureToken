"""Spec #66 test 12: compile_problems. The real solc run needs DEPLOY_TOOL_SOLC (CI's `deps` job sets it)."""
import os
import stat
import unittest

from deploytool.artefacts import compile_problems, export_artefacts
from deploytool.sums import write_sums

from tests.helpers import TmpCase, artifact, make_project

SOLC = os.environ.get("DEPLOY_TOOL_SOLC")


def fake_solc(path, version_line, body="exit 1"):
    path.write_text(f"#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo '{version_line}'; exit 0; fi\n{body}\n",
                    encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


class CompileCase(TmpCase):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.tmp)
        self.out = self.tmp / "artefacts"
        export_artefacts(artifact(), str(self.project), str(self.tmp), str(self.out))


@unittest.skipUnless(SOLC, "DEPLOY_TOOL_SOLC does not name a solc 0.8.24 binary")
class TestRealSolc(CompileCase):
    def test_round_trip(self):
        self.assertEqual(compile_problems(str(self.out), SOLC), [])

    def test_one_byte_of_creation_code_changed(self):
        f = self.out / "TwoFactorToken.bytecode.hex"
        text = f.read_text(encoding="ascii")
        i = 200
        f.write_text(text[:i] + ("0" if text[i] != "0" else "1") + text[i + 1:], encoding="ascii")
        write_sums(str(self.out))
        probs = compile_problems(str(self.out), SOLC)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("TwoFactorToken.bytecode.hex", probs[0])

    def test_one_byte_of_runtime_code_changed(self):
        f = self.out / "TwoFactorToken.deployed-bytecode.hex"
        text = f.read_text(encoding="ascii")
        f.write_text(text[:200] + ("0" if text[200] != "0" else "1") + text[201:], encoding="ascii")
        probs = compile_problems(str(self.out), SOLC)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("TwoFactorToken.deployed-bytecode.hex", probs[0])

    def test_edited_standard_input_does_not_compile_to_the_bytecode(self):
        f = self.out / "TwoFactorToken.standard-input.json"
        f.write_text(f.read_text(encoding="utf-8").replace('"enabled": false', '"enabled": true'), encoding="utf-8")
        self.assertTrue(compile_problems(str(self.out), SOLC))


class TestFakeSolc(CompileCase):
    def test_other_version_is_one_problem(self):
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.25+commit.b61c2a91.Linux.g++")
        probs = compile_problems(str(self.out), solc)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("0.8.24+commit.e11b9ed9", probs[0])

    def test_same_version_other_commit(self):
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.24+commit.00000000.Linux.g++")
        probs = compile_problems(str(self.out), solc)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("0.8.24+commit.e11b9ed9", probs[0])

    def test_solc_output_that_is_not_json(self):
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.24+commit.e11b9ed9.Linux.g++", "echo nope")
        probs = compile_problems(str(self.out), solc)
        self.assertEqual(len(probs), 1, probs)

    def test_solc_errors_are_a_problem(self):
        body = 'echo \'{"errors":[{"severity":"error","formattedMessage":"boom"}]}\''
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.24+commit.e11b9ed9.Linux.g++", body)
        probs = compile_problems(str(self.out), solc)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("boom", probs[0])

    def test_missing_hex_file_is_a_problem_not_a_crash(self):
        (self.out / "TwoFactorToken.bytecode.hex").unlink()
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.24+commit.e11b9ed9.Linux.g++")
        probs = compile_problems(str(self.out), solc)
        self.assertTrue(any("TwoFactorToken.bytecode.hex" in p for p in probs), probs)

    def test_missing_solc_binary_raises_oserror(self):
        with self.assertRaises(OSError):
            compile_problems(str(self.out), str(self.tmp / "no-such-solc"))

    def test_solc_gets_a_clean_environment_cwd_and_stdin(self):
        log = self.tmp / "log"
        body = f'pwd > {log}; env >> {log}; cat > /dev/null; echo \'{{"errors":[]}}\''
        solc = fake_solc(self.tmp / "solc", "Version: 0.8.24+commit.e11b9ed9.Linux.g++", body)
        os.environ["DEPLOY_TOOL_CANARY"] = "secret"
        try:
            compile_problems(str(self.out), solc)
        finally:
            del os.environ["DEPLOY_TOOL_CANARY"]
        text = log.read_text(encoding="utf-8")
        self.assertEqual(text.splitlines()[0], "/")
        self.assertNotIn("DEPLOY_TOOL_CANARY", text)
        self.assertNotIn("HOME=", text)


if __name__ == "__main__":
    unittest.main()
