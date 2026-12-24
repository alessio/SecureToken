"""Spec #66 test 14: every command's exit codes, through subprocess."""
import json
import subprocess
import sys

from tests.helpers import (FIXTURES, FULL_COMMIT, NOTICE, RELEASE, SCRIPT, TmpCase, expected_record,
                           make_project, make_repo, write)


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, cwd=cwd)


def tool_error(case, r, code=2):
    """The run ended with the tool's own `error:` line, not because Python could not open the script."""
    case.assertEqual(r.returncode, code, r.stdout + r.stderr)
    case.assertIn("error:", r.stderr)
    case.assertNotIn("can't open file", r.stderr)


def fake_solc(path, version):
    path.write_text(f"#!/bin/sh\necho 'Version: {version}'\necho '{{}}'\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class TestRecordBuild(TmpCase):
    def args(self, **kw):
        a = {"--broadcast": FIXTURES / "run-latest.json", "--artifact": FIXTURES / "artifact.json",
             "--network": "sepolia", "--release": RELEASE, "--commit": FULL_COMMIT}
        a.update(kw)
        return [x for kv in a.items() for x in kv]

    def test_prints_the_record(self):
        r = cli("record", "build", *self.args())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, json.dumps(expected_record(), indent=2) + "\n")

    def test_writes_out_and_never_overwrites(self):
        out = self.tmp / "rec.json"
        r = cli("record", "build", *self.args(), "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), expected_record())
        before = out.read_bytes()
        r = cli("record", "build", *self.args(), "--out", out)
        tool_error(self, r)
        self.assertEqual(out.read_bytes(), before)

    def test_bad_input_is_2(self):
        for kw in ({"--commit": "ee1fea2"}, {"--network": "mainnet"}, {"--broadcast": self.tmp / "nope.json"}):
            r = cli("record", "build", *self.args(**kw))
            tool_error(self, r)
            self.assertEqual(r.stdout, "")

    def test_not_json_is_2(self):
        bad = write(self.tmp / "bad.json", "{nope")
        tool_error(self, cli("record", "build", *self.args(**{"--broadcast": bad})))

    def test_missing_option_is_2(self):
        self.assertEqual(cli("record", "build").returncode, 2)


class TestCheck(TmpCase):
    def test_clean_is_0(self):
        repo = make_repo(self.tmp)
        r = cli("check", "--repo", repo)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_problems_are_1_one_per_line(self):
        repo = make_repo(self.tmp, record={**expected_record(), "chainId": 1})
        write(repo / "releases" / "v0.9.0" / "RELEASE.md", "# v0.9.0\n")
        r = cli("check", "--repo", repo)
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 2, r.stdout)

    def test_unusable_is_2(self):
        tool_error(self, cli("check", "--repo", self.tmp / "nope"))

    def test_default_repo_is_this_repository_and_passes(self):
        r = cli("check", cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestExportAndSums(TmpCase):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.tmp)

    def export(self, out, *extra):
        return cli("artefacts", "export", "--artifact", FIXTURES / "artifact.json", "--project", self.project,
                   "--repo", self.tmp, "--out", out, *extra)

    def test_export_then_sums_check(self):
        out = self.tmp / "out"
        r = self.export(out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(list(out.iterdir())), 5)
        self.assertEqual(cli("sums", "check", out).returncode, 0)

    def test_export_refuses_a_non_empty_folder(self):
        out = self.sub("out")
        (out / "x").write_text("x", encoding="utf-8")
        tool_error(self, self.export(out))

    def test_export_stale_build_is_2(self):
        f = self.project / "src" / "TwoFactorToken.sol"
        f.write_text(f.read_text(encoding="utf-8") + " ", encoding="utf-8")
        r = self.export(self.tmp / "out")
        tool_error(self, r)
        self.assertIn("TwoFactorToken.sol", r.stderr)

    def test_export_missing_artifact_is_2(self):
        r = cli("artefacts", "export", "--artifact", self.tmp / "no.json", "--project", self.project,
                "--repo", self.tmp, "--out", self.tmp / "o")
        tool_error(self, r)

    def test_sums_write_and_check(self):
        d = self.sub("d")
        (d / "a").write_bytes(b"a")
        self.assertEqual(cli("sums", "check", d).returncode, 1)
        self.assertEqual(cli("sums", "write", d).returncode, 0)
        self.assertEqual(cli("sums", "check", d).returncode, 0)
        (d / "a").write_bytes(b"b")
        r = cli("sums", "check", d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("a", r.stdout)

    def test_sums_on_a_missing_dir_is_2(self):
        tool_error(self, cli("sums", "write", self.tmp / "nope"))
        tool_error(self, cli("sums", "check", self.tmp / "nope"))

    def test_verify_sums_problem_is_1(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        (out / "TwoFactorToken.abi.json").write_text("[]\n", encoding="utf-8")
        solc = fake_solc(self.tmp / "solc", "0.8.24+commit.e11b9ed9")
        r = cli("artefacts", "verify", "--dir", out, "--solc", solc)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("bytecodes matched", r.stdout)
        self.assertIn("TwoFactorToken.abi.json", r.stdout)

    def test_verify_missing_solc_is_2(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        r = cli("artefacts", "verify", "--dir", out, "--solc", self.tmp / "no-solc")
        tool_error(self, r)
        self.assertNotIn("bytecodes matched", r.stdout)

    def test_verify_with_fake_solc_wrong_version_is_1(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        solc = fake_solc(self.tmp / "solc", "0.8.25+commit.b61c2a91")
        r = cli("artefacts", "verify", "--dir", out, "--solc", solc)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("bytecodes matched", r.stdout)
        self.assertIn("0.8.24", r.stdout)

    def test_verify_bad_dir_is_2(self):
        solc = fake_solc(self.tmp / "solc", "0.8.24+commit.e11b9ed9")
        r = cli("artefacts", "verify", "--dir", self.tmp / "nope", "--solc", solc)
        tool_error(self, r)
        self.assertIn("not a directory", r.stderr)


class TestUsage(TmpCase):
    def test_no_command_is_2(self):
        tool_error(self, cli())

    def test_unknown_command_is_2(self):
        tool_error(self, cli("frobnicate"))


class TestRealSolcVerify(TmpCase):
    def test_success_line_only_when_clean(self):
        import os
        solc = os.environ.get("DEPLOY_TOOL_SOLC")
        if not solc:
            self.skipTest("DEPLOY_TOOL_SOLC not set")
        make_project(self.tmp)
        out = self.tmp / "out"
        r = cli("artefacts", "export", "--artifact", FIXTURES / "artifact.json", "--project", self.tmp / "contracts",
                "--repo", self.tmp, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = cli("artefacts", "verify", "--dir", out, "--solc", solc)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "both bytecodes matched the standard-JSON input"))
