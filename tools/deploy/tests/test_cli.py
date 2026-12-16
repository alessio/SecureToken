"""Spec #66 test 14: every command's exit codes, through subprocess."""
import json
import subprocess
import sys

from tests.helpers import (FIXTURES, FULL_COMMIT, NOTICE, RELEASE, SCRIPT, TmpCase, expected_record,
                           make_project, make_repo, write)


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, cwd=cwd)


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
        self.assertEqual(r.returncode, 2)
        self.assertEqual(out.read_bytes(), before)

    def test_bad_input_is_2(self):
        for kw in ({"--commit": "ee1fea2"}, {"--network": "mainnet"}, {"--broadcast": self.tmp / "nope.json"}):
            r = cli("record", "build", *self.args(**kw))
            self.assertEqual(r.returncode, 2, (kw, r.stdout, r.stderr))
            self.assertEqual(r.stdout, "")
            self.assertNotEqual(r.stderr, "")

    def test_not_json_is_2(self):
        bad = write(self.tmp / "bad.json", "{nope")
        self.assertEqual(cli("record", "build", *self.args(**{"--broadcast": bad})).returncode, 2)

    def test_missing_option_is_2(self):
        self.assertEqual(cli("record", "build").returncode, 2)


class TestCheck(TmpCase):
    def test_clean_is_0(self):
        repo = make_repo(self.tmp)
        r = cli("check", "--repo", repo)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_problems_are_1_one_per_line(self):
        repo = make_repo(self.tmp, record={**expected_record(), "chainId": 1})
        write(repo / "releases" / "v9" / "RELEASE.md", "# v9\n")
        r = cli("check", "--repo", repo)
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 2, r.stdout)

    def test_unusable_is_2(self):
        self.assertEqual(cli("check", "--repo", self.tmp / "nope").returncode, 2)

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
        self.assertEqual(self.export(out).returncode, 2)

    def test_export_stale_build_is_2(self):
        f = self.project / "src" / "TwoFactorToken.sol"
        f.write_text(f.read_text(encoding="utf-8") + " ", encoding="utf-8")
        r = self.export(self.tmp / "out")
        self.assertEqual(r.returncode, 2)
        self.assertIn("TwoFactorToken.sol", r.stderr)

    def test_export_missing_artifact_is_2(self):
        r = cli("artefacts", "export", "--artifact", self.tmp / "no.json", "--project", self.project,
                "--repo", self.tmp, "--out", self.tmp / "o")
        self.assertEqual(r.returncode, 2)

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
        self.assertEqual(cli("sums", "write", self.tmp / "nope").returncode, 2)
        self.assertEqual(cli("sums", "check", self.tmp / "nope").returncode, 2)

    def test_verify_sums_problem_is_1(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        (out / "TwoFactorToken.abi.json").write_text("[]\n", encoding="utf-8")
        solc = self.tmp / "solc"
        solc.write_text("#!/bin/sh\necho 'Version: 0.8.24+commit.e11b9ed9'\necho '{}'\n", encoding="utf-8")
        solc.chmod(0o755)
        r = cli("artefacts", "verify", "--dir", out, "--solc", solc)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("TwoFactorToken.abi.json", r.stdout)

    def test_verify_missing_solc_is_2(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        r = cli("artefacts", "verify", "--dir", out, "--solc", self.tmp / "no-solc")
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_verify_with_fake_solc_wrong_version_is_1(self):
        out = self.tmp / "out"
        self.assertEqual(self.export(out).returncode, 0)
        solc = self.tmp / "solc"
        solc.write_text("#!/bin/sh\necho 'Version: 0.8.25+commit.b61c2a91'\n", encoding="utf-8")
        solc.chmod(0o755)
        r = cli("artefacts", "verify", "--dir", out, "--solc", solc)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("0.8.24", r.stdout)

    def test_verify_bad_dir_is_2(self):
        r = cli("artefacts", "verify", "--dir", self.tmp / "nope", "--solc", "x")
        self.assertEqual(r.returncode, 2)


class TestUsage(TmpCase):
    def test_no_command_is_2(self):
        self.assertEqual(cli().returncode, 2)

    def test_unknown_command_is_2(self):
        self.assertEqual(cli("frobnicate").returncode, 2)
