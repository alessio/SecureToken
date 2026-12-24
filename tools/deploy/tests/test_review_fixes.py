"""PR #74 review: solc reads no files, no symlinks, exact matching, and the surviving mutants."""
import copy
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from deploytool.artefacts import compile_problems, export_artefacts
from deploytool.eip55 import is_checksummed, to_checksum
from deploytool.record import build_record, record_problems
from deploytool.repo_check import repo_problems
from deploytool.sums import sums_problems, write_sums

from tests.helpers import (FIXTURES, FULL_COMMIT, NOTICE, RELEASE, TmpCase, artifact, expected_record, make_project, make_repo,
                           readme_md, release_md, run_latest, write)

SOLC = os.environ.get("DEPLOY_TOOL_SOLC")
VERSION_LINE = "Version: 0.8.24+commit.e11b9ed9.Linux.g++"
PATH = "deployments/sepolia/TwoFactorToken.json"
TX = "0x" + "ab" * 32
DECOY = "PRIVATE_KEY=0x" + "ab" * 32


def fake_solc(path, body):
    path.write_text(f"#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo '{VERSION_LINE}'; exit 0; fi\n{body}\n",
                    encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


class Out(TmpCase):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.tmp)
        self.out = self.tmp / "artefacts"
        export_artefacts(artifact(), str(self.project), str(self.tmp), str(self.out))
        self.elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(self.elsewhere.cleanup)
        self.far = Path(self.elsewhere.name)
        (self.far / "decoy.txt").write_text(DECOY + "\n", encoding="utf-8")


# 1. solc reads no files -------------------------------------------------------------------------------
class TestNoImportCallback(Out):
    def test_solc_is_given_no_import_callback(self):
        log = self.tmp / "argv"
        solc = fake_solc(self.tmp / "solc", f'echo "$@" > {log}; cat > /dev/null; echo \'{{"errors":[]}}\'')
        compile_problems(str(self.out), solc)
        self.assertIn("--no-import-callback", log.read_text(encoding="utf-8").split())
        self.assertIn("--standard-json", log.read_text(encoding="utf-8").split())

    @unittest.skipUnless(SOLC, "DEPLOY_TOOL_SOLC not set")
    def test_a_url_source_is_not_read(self):
        f = self.out / "TwoFactorToken.standard-input.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data["sources"]["decoy.sol"] = {"urls": [str(self.far / "decoy.txt")]}
        f.write_text(json.dumps(data), encoding="utf-8")
        probs = compile_problems(str(self.out), SOLC)
        self.assertTrue(probs)
        self.assertNotIn("PRIVATE_KEY", "\n".join(probs))

    @unittest.skipUnless(SOLC, "DEPLOY_TOOL_SOLC not set")
    def test_an_import_outside_sources_is_not_read(self):
        f = self.out / "TwoFactorToken.standard-input.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data["sources"]["decoy.sol"] = {"content": f'import "{self.far}/decoy.txt";'}
        f.write_text(json.dumps(data), encoding="utf-8")
        probs = compile_problems(str(self.out), SOLC)
        self.assertTrue(probs)
        self.assertNotIn("PRIVATE_KEY", "\n".join(probs))

    @unittest.skipUnless(SOLC, "DEPLOY_TOOL_SOLC not set")
    def test_a_relative_import_is_not_read(self):
        f = self.out / "TwoFactorToken.standard-input.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data["sources"]["decoy.sol"] = {"content": 'import "../../../../../../../../../../../../etc/passwd";'}
        f.write_text(json.dumps(data), encoding="utf-8")
        probs = compile_problems(str(self.out), SOLC)
        self.assertTrue(probs)
        self.assertNotIn("root:", "\n".join(probs))

    def test_the_timeout_is_enforced(self):
        solc = fake_solc(self.tmp / "solc", "exec sleep 20")
        with self.assertRaises(subprocess.TimeoutExpired):
            compile_problems(str(self.out), solc, timeout=1)

    def test_default_timeout_is_300(self):
        import inspect
        self.assertEqual(inspect.signature(compile_problems).parameters["timeout"].default, 300)

    def test_hex_file_symlink_is_a_problem(self):
        real = self.far / "x.hex"
        real.write_text((self.out / "TwoFactorToken.bytecode.hex").read_text(encoding="ascii"), encoding="ascii")
        (self.out / "TwoFactorToken.bytecode.hex").unlink()
        (self.out / "TwoFactorToken.bytecode.hex").symlink_to(real)
        solc = fake_solc(self.tmp / "solc", "exit 1")
        probs = compile_problems(str(self.out), solc)
        self.assertTrue(any("symlink" in p and "TwoFactorToken.bytecode.hex" in p for p in probs), probs)


# 2. symlinks ------------------------------------------------------------------------------------------
class TestSymlinks(Out):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp / "repo")

    def assert_refused(self, probs):
        self.assertTrue(probs)
        self.assertNotIn("DECOY", "\n".join(probs))
        self.assertTrue(any("symlink" in p for p in probs), probs)

    def test_symlinked_record(self):
        rec = self.repo / "deployments" / "sepolia" / "TwoFactorToken.json"
        target = self.far / "rec.json"
        target.write_text(json.dumps({**expected_record(), "network": "DECOY-SECRET-VALUE"}), encoding="utf-8")
        rec.unlink()
        rec.symlink_to(target)
        probs = repo_problems(str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assert_refused(probs)
        self.assertIn(PATH, probs[0])

    def test_symlinked_network_folder(self):
        import shutil
        shutil.move(str(self.repo / "deployments" / "sepolia"), str(self.far / "sepolia"))
        (self.repo / "deployments" / "sepolia").symlink_to(self.far / "sepolia")
        probs = repo_problems(str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assert_refused(probs)
        self.assertIn("deployments/sepolia", probs[0])

    def test_symlinked_release_folder(self):
        import shutil
        shutil.move(str(self.repo / "releases" / RELEASE), str(self.far / RELEASE))
        (self.repo / "releases" / RELEASE).symlink_to(self.far / RELEASE)
        self.assert_refused(repo_problems(str(self.repo)))

    def test_symlinked_release_notes(self):
        rel = self.repo / "releases" / RELEASE
        (self.far / "RELEASE.md").write_text(release_md(), encoding="utf-8")
        (rel / "RELEASE.md").unlink()
        (rel / "RELEASE.md").symlink_to(self.far / "RELEASE.md")
        self.assert_refused(repo_problems(str(self.repo)))

    def test_symlinked_artefacts_folder(self):
        rel = self.repo / "releases" / RELEASE
        (rel / "artefacts").symlink_to(self.out)
        probs = repo_problems(str(self.repo))
        self.assert_refused(probs)
        self.assertTrue(any("releases/" + RELEASE + "/artefacts" in p for p in probs))

    def test_symlinked_deployments_and_releases(self):
        import shutil
        shutil.move(str(self.repo / "deployments"), str(self.far / "deployments"))
        (self.repo / "deployments").symlink_to(self.far / "deployments")
        self.assert_refused(repo_problems(str(self.repo)))

    def test_record_problems_refuses_a_symlinked_release(self):
        import shutil
        shutil.move(str(self.repo / "releases" / RELEASE), str(self.far / RELEASE))
        (self.repo / "releases" / RELEASE).symlink_to(self.far / RELEASE)
        probs = record_problems(expected_record(), path=PATH, repo_root=str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("release", probs[0])

    def test_sums_write_refuses_a_symlinked_sums_file(self):
        d = self.sub("d")
        (d / "a").write_bytes(b"a")
        target = self.far / "target"
        target.write_text("KEEP", encoding="utf-8")
        (d / "SHA256SUMS").symlink_to(target)
        with self.assertRaises(ValueError):
            write_sums(str(d))
        self.assertEqual(target.read_text(encoding="utf-8"), "KEEP")

    def test_sums_problems_refuses_a_symlinked_sums_file(self):
        d = self.sub("d")
        (d / "a").write_bytes(b"a")
        (self.far / "SHA256SUMS").write_text(f"{'0' * 64}  a\n", encoding="utf-8")
        (d / "SHA256SUMS").symlink_to(self.far / "SHA256SUMS")
        probs = sums_problems(str(d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("symlink", probs[0])

    def test_sums_on_a_symlinked_directory(self):
        link = self.tmp / "link"
        link.symlink_to(self.out)
        probs = sums_problems(str(link))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("symlink", probs[0])
        with self.assertRaises(ValueError):
            write_sums(str(link))

    def test_export_refuses_a_symlinked_out_dir(self):
        link = self.tmp / "outlink"
        empty = self.far / "empty"
        empty.mkdir()
        link.symlink_to(empty)
        with self.assertRaises(ValueError):
            export_artefacts(artifact(), str(self.project), str(self.tmp), str(link))
        self.assertEqual(os.listdir(empty), [])


# 3. exact matching ------------------------------------------------------------------------------------
class TestExactMatching(TmpCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)

    def one(self, rec, field):
        probs = record_problems(rec, path=PATH, repo_root=str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn(field, probs[0])

    def test_to_checksum_trailing_newline(self):
        addr = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
        for bad in (addr + "\n", addr.lower() + "\n"):
            with self.assertRaises(ValueError):
                to_checksum(bad)
            self.assertFalse(is_checksummed(bad))

    def test_record_fields_with_a_trailing_newline(self):
        e = expected_record()
        self.one({**e, "txHash": e["txHash"] + "\n"}, "txHash")
        self.one({**e, "commit": e["commit"] + "\n"}, "commit")
        self.one({**e, "constructorArgs": {**e["constructorArgs"], "supply": "5\n"}}, "supply")
        self.one({**e, "walkthrough": [{"step": "enroll\n", "txHash": TX, "blockNumber": 2}]}, "step")
        self.one({**e, "walkthrough": [{"step": "enroll", "txHash": TX + "\n", "blockNumber": 2}]}, "txHash")
        self.one({**e, "revertChecks": [{"check": "replay\n", "error": "BadNonce", "block": 2}]}, "check")
        self.one({**e, "revertChecks": [{"check": "replay", "error": "BadNonce\n", "block": 2}]}, "error")

    def test_release_with_a_trailing_newline(self):
        self.one({**expected_record(), "release": RELEASE + "\n"}, "release")

    def test_build_record_commit_with_a_trailing_newline(self):
        with self.assertRaises(ValueError):
            build_record(run_latest(), artifact(), network="sepolia", release=RELEASE, commit=FULL_COMMIT + "\n")

    def test_malformed_walkthrough_tx_hash(self):
        self.one({**expected_record(), "walkthrough": [{"step": "a", "txHash": "0x12", "blockNumber": 2}]}, "txHash")

    def test_name_and_symbol_must_be_strings(self):
        e = expected_record()
        self.one({**e, "constructorArgs": {**e["constructorArgs"], "name": 5}}, "name")
        self.one({**e, "constructorArgs": {**e["constructorArgs"], "symbol": ["T"]}}, "symbol")

    def test_compiler_type_rules(self):
        e = expected_record()
        self.one({**e, "compiler": {**e["compiler"], "optimizer": 1}}, "optimizer")
        self.one({**e, "compiler": {**e["compiler"], "runs": -1}}, "runs")
        self.one({**e, "compiler": {**e["compiler"], "evmVersion": ""}}, "evmVersion")


class TestSumsExact(TmpCase):
    def setUp(self):
        super().setUp()
        self.d = self.sub("art")
        (self.d / "a.txt").write_bytes(b"ay\n")
        (self.d / "b.txt").write_bytes(b"bee\n")
        write_sums(str(self.d))
        self.text = (self.d / "SHA256SUMS").read_text(encoding="utf-8")

    def test_other_line_separators_fail_like_sha256sum(self):
        for sep in ("\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            with self.subTest(sep=repr(sep)):
                (self.d / "SHA256SUMS").write_bytes(self.text.replace("\n", sep, 1).encode("utf-8"))
                self.assertTrue(sums_problems(str(self.d)))

    def test_crlf_fails(self):
        (self.d / "SHA256SUMS").write_bytes(self.text.replace("\n", "\r\n").encode("utf-8"))
        self.assertTrue(sums_problems(str(self.d)))

    def test_a_repeated_line(self):
        first = self.text.splitlines()[0]
        (self.d / "SHA256SUMS").write_text(first + "\n" + self.text, encoding="utf-8")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("more than once", probs[0])
        self.assertIn("a.txt", probs[0])

    def test_sums_listing_itself(self):
        line = f"{'0' * 64}  SHA256SUMS\n"
        (self.d / "SHA256SUMS").write_text(self.text + line, encoding="utf-8")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("must not be listed", probs[0])

    def test_gitkeep_listed(self):
        (self.d / "SHA256SUMS").write_text(self.text + f"{'0' * 64}  .gitkeep\n", encoding="utf-8")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)


# 4. surviving mutants ---------------------------------------------------------------------------------
class TestBuildRefusalsMore(unittest.TestCase):
    def refuses(self, run=None, art=None):
        with self.assertRaises(ValueError):
            build_record(run or run_latest(), art or artifact(), network="sepolia", release=RELEASE,
                         commit=FULL_COMMIT)

    def test_empty_run_commit(self):
        run = run_latest()
        run["commit"] = ""
        self.refuses(run=run)

    def test_receipt_address_differs(self):
        run = run_latest()
        run["receipts"][0]["contractAddress"] = "0x" + "11" * 20
        self.refuses(run=run)

    def test_empty_creation_code(self):
        art = artifact()
        art["bytecode"]["object"] = "0x"
        self.refuses(art=art)

    def test_another_create_in_the_run(self):
        run = run_latest()
        other = copy.deepcopy(run["transactions"][0])
        other["contractName"] = "Other"
        run["transactions"].append(other)
        self.refuses(run=run)

    def test_no_arguments(self):
        run = run_latest()
        run["transactions"][0]["arguments"] = None
        self.refuses(run=run)


class TestNoticeBoundary(TmpCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        self.notes = self.repo / "releases" / RELEASE / "RELEASE.md"

    def at_line(self, n, text=NOTICE):
        lines = ["# v"] + ["x"] * (n - 2) + [text]
        self.notes.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_line_five_passes(self):
        self.at_line(5)
        self.assertEqual(repo_problems(str(self.repo)), [])

    def test_line_six_fails(self):
        self.at_line(6)
        self.assertEqual(len(repo_problems(str(self.repo))), 1)

    def test_line_one_passes(self):
        self.notes.write_text(NOTICE + "\n", encoding="utf-8")
        self.assertEqual(repo_problems(str(self.repo)), [])

    def test_text_after_the_notice_fails(self):
        self.at_line(3, NOTICE + " (ok)")
        self.assertEqual(len(repo_problems(str(self.repo))), 1)

    def test_text_before_the_notice_fails(self):
        self.at_line(3, "x " + NOTICE)
        self.assertEqual(len(repo_problems(str(self.repo))), 1)

    def test_a_short_file(self):
        self.notes.write_text("# v\n", encoding="utf-8")
        self.assertEqual(len(repo_problems(str(self.repo))), 1)

    def test_not_utf8_is_a_problem_not_a_traceback(self):
        self.notes.write_bytes(b"\xff\xfe\x00bad\n")
        probs = repo_problems(str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("RELEASE.md", probs[0])

    def test_record_not_utf8_is_a_problem(self):
        (self.repo / "deployments" / "sepolia" / "TwoFactorToken.json").write_bytes(b"\xff\xfe{}")
        probs = repo_problems(str(self.repo))
        self.assertEqual(len(probs), 1, probs)


# round 2 -------------------------------------------------------------------------------------------------
LINK_MSG = "is a symlink; symlinks are not followed"


class TestWalkMessages(TmpCase):
    """The listing walk's own message, for links no record names."""

    def setUp(self):
        super().setUp()
        self.far_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.far_dir.cleanup)
        self.far = Path(self.far_dir.name)
        self.repo = self.sub("repo")
        write(self.repo / "README.md", readme_md())

    def test_symlinked_releases_folder(self):
        write(self.far / "v1" / "RELEASE.md", release_md())
        (self.repo / "releases").symlink_to(self.far)
        self.assertEqual(repo_problems(str(self.repo)), [f"releases: {LINK_MSG}"])

    def test_symlinked_release_folder_that_no_record_names(self):
        write(self.far / "v1" / "RELEASE.md", release_md())
        (self.repo / "releases").mkdir()
        (self.repo / "releases" / "v1.0.0").symlink_to(self.far / "v1")
        self.assertEqual(repo_problems(str(self.repo)), [f"releases/v1.0.0: {LINK_MSG}"])

    def test_symlinked_release_notes_that_no_record_names(self):
        write(self.far / "RELEASE.md", release_md())
        (self.repo / "releases" / "v1.0.0").mkdir(parents=True)
        (self.repo / "releases" / "v1.0.0" / "RELEASE.md").symlink_to(self.far / "RELEASE.md")
        self.assertEqual(repo_problems(str(self.repo)), [f"releases/v1.0.0/RELEASE.md: {LINK_MSG}"])

    def test_symlinked_artefacts_folder_exact(self):
        write(self.repo / "releases" / "v1.0.0" / "RELEASE.md", release_md())
        write(self.far / "x", "x")
        (self.repo / "releases" / "v1.0.0" / "artefacts").symlink_to(self.far)
        self.assertEqual(repo_problems(str(self.repo)), [f"releases/v1.0.0/artefacts: {LINK_MSG}"])

    def test_record_path_outside_deployments(self):
        probs = record_problems(expected_record(), path="elsewhere/sepolia/TwoFactorToken.json",
                                repo_root=str(self.repo))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("deployments/<network>", probs[0])


class TestSumsListing(TmpCase):
    def setUp(self):
        super().setUp()
        self.far_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.far_dir.cleanup)
        self.far = Path(self.far_dir.name)
        self.d = self.sub("art")
        (self.d / "a").write_bytes(b"a")

    def test_symlinked_file_is_not_a_regular_file(self):
        write_sums(str(self.d))
        (self.far / "a").write_bytes(b"a")  # same bytes, so only the refusal can catch it
        (self.d / "a").unlink()
        (self.d / "a").symlink_to(self.far / "a")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("not a regular file", probs[0])

    def test_write_refuses_a_symlinked_file(self):
        (self.far / "b").write_bytes(b"b")
        (self.d / "b").symlink_to(self.far / "b")
        with self.assertRaises(ValueError) as cm:
            write_sums(str(self.d))
        self.assertIn("not a regular file", str(cm.exception))
        self.assertFalse((self.d / "SHA256SUMS").exists())

    def test_a_name_with_a_slash_is_malformed(self):
        import hashlib
        digest = hashlib.sha256(b"a").hexdigest()
        (self.d / "SHA256SUMS").write_text(f"{digest}  a/x\n", encoding="utf-8")
        probs = sums_problems(str(self.d))
        self.assertTrue(any("malformed" in p for p in probs), probs)

    def test_write_on_an_empty_folder_is_refused(self):
        empty = self.sub("empty")
        (empty / ".gitkeep").write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            write_sums(str(empty))
        self.assertFalse((empty / "SHA256SUMS").exists())


class TestTrailingSlash(Out):
    def setUp(self):
        super().setUp()
        self.link = self.tmp / "link"
        self.link.symlink_to(self.out)
        self.slash = str(self.link) + "/"

    def test_sums_problems(self):
        probs = sums_problems(self.slash)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("symlink", probs[0])

    def test_write_sums(self):
        before = (self.out / "SHA256SUMS").read_bytes()
        with self.assertRaises(ValueError):
            write_sums(self.slash)
        self.assertEqual((self.out / "SHA256SUMS").read_bytes(), before)

    def test_export_out_dir(self):
        target = self.far / "empty"
        target.mkdir()
        link = self.tmp / "elink"
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            export_artefacts(artifact(), str(self.project), str(self.tmp), str(link) + "/")
        self.assertEqual(os.listdir(target), [])

    def test_compile_problems_refuses_a_linked_dir_without_running_solc(self):
        marker = self.tmp / "ran"
        solc = fake_solc(self.tmp / "solc", f"touch {marker}; exit 1")
        for path in (str(self.link), self.slash):
            probs = compile_problems(path, solc)
            self.assertEqual(len(probs), 1, probs)
            self.assertIn("symlink", probs[0])
        self.assertFalse(marker.exists())


class TestCliLinks(Out):
    def cli(self, *args):
        from tests.test_cli import cli
        return cli(*args)

    def test_verify_a_linked_dir_prints_one_line_and_runs_no_solc(self):
        marker = self.tmp / "ran"
        solc = fake_solc(self.tmp / "solc", f"touch {marker}; exit 1")
        link = self.tmp / "link"
        link.symlink_to(self.out)
        for path in (str(link), str(link) + "/"):
            r = self.cli("artefacts", "verify", "--dir", path, "--solc", solc)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual(len(r.stdout.splitlines()), 1, r.stdout)
            self.assertIn("symlink", r.stdout)
        self.assertFalse(marker.exists())

    def test_sums_and_export_with_a_trailing_slash(self):
        link = self.tmp / "link"
        link.symlink_to(self.out)
        before = (self.out / "SHA256SUMS").read_bytes()
        for cmd in ("write", "check"):
            r = self.cli("sums", cmd, str(link) + "/")
            self.assertNotEqual(r.returncode, 0, (cmd, r.stdout))
        self.assertEqual((self.out / "SHA256SUMS").read_bytes(), before)
        target = self.far / "empty"
        target.mkdir()
        elink = self.tmp / "elink"
        elink.symlink_to(target)
        r = self.cli("artefacts", "export", "--artifact", FIXTURES / "artifact.json", "--project", self.project,
                     "--repo", self.tmp, "--out", str(elink) + "/")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(os.listdir(target), [])

    def test_non_utf8_hex_file_is_exit_2_with_the_catch_all_message(self):
        (self.out / "TwoFactorToken.bytecode.hex").write_bytes(b"\xff\xfe")
        solc = fake_solc(self.tmp / "solc", "exit 1")
        r = self.cli("artefacts", "verify", "--dir", self.out, "--solc", solc)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("error: solc check failed", r.stderr)


class TestOddHex(Out):
    def test_odd_length_creation_code_is_refused(self):
        art = artifact()
        art["bytecode"]["object"] = art["bytecode"]["object"][:-1]
        with self.assertRaises(ValueError):
            export_artefacts(art, str(self.project), str(self.tmp), str(self.tmp / "o2"))
        self.assertFalse((self.tmp / "o2").exists())

    def test_non_hex_runtime_code_is_refused(self):
        art = artifact()
        art["deployedBytecode"]["object"] = "0xzz"
        with self.assertRaises(ValueError):
            export_artefacts(art, str(self.project), str(self.tmp), str(self.tmp / "o3"))


if __name__ == "__main__":
    unittest.main()
