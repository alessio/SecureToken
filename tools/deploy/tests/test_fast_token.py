"""Spec #160 (FT.A) tests 1 and 2: the testnet-only fast token is the real contract with a short delay, and nothing else."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from deploytool.cli import main
from deploytool.fast_token import SOURCE, TARGET, derive, fast_token_problems
from deploytool.record import build_record

from tests.helpers import FULL_COMMIT, RELEASE, artifact, run_latest

REPO = Path(__file__).resolve().parents[3]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class FastTokenTest(unittest.TestCase):
    def setUp(self):
        self.source = (REPO / SOURCE).read_text(encoding="utf-8")

    def repo(self, source, copy=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, text in ((SOURCE, source), (TARGET, copy)):
            (Path(tmp.name) / name).parent.mkdir(parents=True, exist_ok=True)
            if text is not None:
                (Path(tmp.name) / name).write_text(text, encoding="utf-8", newline="\n")
        return tmp.name

    def test_the_committed_copy_is_up_to_date(self):
        self.assertEqual(fast_token_problems(str(REPO)), [])

    def test_the_copy_differs_only_in_the_listed_lines(self):
        old, new = self.source.splitlines(), derive(self.source).splitlines()
        self.assertEqual([line for line in old if line not in new], [
            "contract TwoFactorToken is ERC20, EIP712 {",
            "    uint256 public constant MIN_RECOVERY_DELAY = 2 days;",
        ])
        added = [line for line in new if line not in old]
        self.assertEqual([line for line in added if not line.startswith("// ")], [
            "contract FastRecoveryToken is ERC20, EIP712 {",
            "    uint256 public constant MIN_RECOVERY_DELAY = 5 minutes;",
            "    error TestChainOnly();",
            "        if (block.chainid != 11155111 && block.chainid != 31337) revert TestChainOnly();",
        ])
        self.assertIn("TESTNET ONLY", new[1])
        self.assertEqual(len(new), len(old) + len(added) - 2)

    def test_a_change_in_the_contract_makes_the_copy_stale(self):
        changed = self.source.replace("MAX_WALLET_VETOES = 3", "MAX_WALLET_VETOES = 4")
        self.assertNotEqual(changed, self.source)
        self.assertEqual(len(fast_token_problems(self.repo(changed, derive(self.source)))), 1)

    def test_a_missing_or_edited_copy_is_a_problem(self):
        copy = derive(self.source)
        for text in (None, copy.replace("5 minutes", "5 seconds"), copy.replace(" && block.chainid != 31337", ""), copy + "\n"):
            self.assertEqual(len(fast_token_problems(self.repo(self.source, text))), 1)

    def test_a_line_that_is_missing_or_repeated_is_refused(self):
        line = "    uint256 public constant MIN_RECOVERY_DELAY = 2 days;\n"
        for text in (self.source.replace(line, ""), self.source.replace(line, line * 2), self.source.replace("2 days", "3 days")):
            with self.assertRaisesRegex(ValueError, "MIN_RECOVERY_DELAY"):
                derive(text)

    def test_the_command_writes_and_checks(self):
        repo = self.repo(self.source)
        code, out, _ = run("fast-token", "check", "--repo", repo)
        self.assertEqual(code, 1)
        self.assertIn("fast-token write", out)
        self.assertEqual(run("fast-token", "write", "--repo", repo)[0], 0)
        self.assertEqual((Path(repo) / TARGET).read_text(encoding="utf-8"), derive(self.source))
        self.assertEqual(run("fast-token", "check", "--repo", repo), (0, "", ""))

    def test_the_command_refuses_a_contract_it_cannot_copy(self):
        for repo in (self.repo("contract Other {}\n"), "/nonexistent"):
            for action in ("write", "check"):
                code, out, err = run("fast-token", action, "--repo", repo)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("error: "))

    def test_nothing_is_read_or_written_through_a_symlink(self):
        for linked in (TARGET, os.path.dirname(TARGET), "contracts/script", SOURCE, "contracts"):
            for action in ("write", "check"):
                with self.subTest(linked=linked, action=action):
                    repo = Path(self.repo(self.source, derive(self.source)))
                    # The linked file is the real contract, or a folder that holds the right files.
                    moved = repo / "moved"
                    (repo / linked).rename(moved)
                    (repo / linked).symlink_to(repo / SOURCE if linked == TARGET else moved)
                    code, out, err = run("fast-token", action, "--repo", str(repo))
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("symlink", err)
                    self.assertEqual((repo / SOURCE).read_text(encoding="utf-8"), self.source)

    def test_a_repository_that_is_itself_a_link_works(self):
        repo = Path(self.repo(self.source))
        link = repo / "link"
        link.symlink_to(repo)
        self.assertEqual(run("fast-token", "write", "--repo", str(link)), (0, "", ""))

    def test_an_empty_repo_is_refused(self):
        for action in ("write", "check"):
            code, out, err = run("fast-token", action, "--repo", "")
            self.assertEqual((code, out), (2, ""))
            self.assertIn("not a directory", err)

    def test_a_fast_token_never_gets_a_record(self):
        fast = run_latest()
        fast["transactions"][0]["contractName"] = "FastRecoveryToken"
        with self.assertRaisesRegex(ValueError, "TwoFactorToken"):
            build_record(fast, artifact(), network="sepolia", release=RELEASE, commit=FULL_COMMIT)


if __name__ == "__main__":
    unittest.main()
