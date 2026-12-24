"""Spec #66 test 11: repo_problems on a temporary repository."""
import os
import shutil
import threading
import unittest
from pathlib import Path

from deploytool.artefacts import export_artefacts
from deploytool.repo_check import repo_problems

from tests.helpers import (NOTICE, RELEASE, SCRIPT, TmpCase, artifact, make_project, make_repo, readme_md,
                           release_md, write)


class RepoCase(TmpCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp)
        self.project = make_project(self.tmp)
        self.rel = self.repo / "releases" / RELEASE

    def export(self):
        export_artefacts(artifact(), str(self.project), str(self.repo), str(self.rel / "artefacts"))

    def problems(self):
        return repo_problems(str(self.repo))


class TestRepoCheck(RepoCase):
    def test_valid_repo(self):
        self.export()
        self.assertEqual(self.problems(), [])

    def test_release_without_artefacts_is_fine(self):
        self.assertEqual(self.problems(), [])

    def test_gitkeep_only_artefacts_is_fine(self):
        write(self.rel / "artefacts" / ".gitkeep", "")
        self.assertEqual(self.problems(), [])

    def test_notice_removed(self):
        self.export()
        write(self.rel / "RELEASE.md", "# v\n\nno notice here\n")
        probs = self.problems()
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("RELEASE.md", probs[0])

    def test_notice_beyond_line_five(self):
        write(self.rel / "RELEASE.md", "# v\n\n\n\n\n\n" + NOTICE + "\n")
        probs = self.problems()
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("RELEASE.md", probs[0])

    def test_notice_altered(self):
        write(self.rel / "RELEASE.md", release_md().replace("testnet only", "testnet mostly"))
        self.assertEqual(len(self.problems()), 1)

    def test_release_md_missing(self):
        (self.rel / "RELEASE.md").unlink()
        probs = self.problems()
        self.assertTrue(probs)
        self.assertTrue(all(RELEASE in p for p in probs))

    def test_changed_artefact(self):
        self.export()
        f = self.rel / "artefacts" / "TwoFactorToken.abi.json"
        f.write_text(f.read_text(encoding="utf-8").replace("[", "[ ", 1), encoding="utf-8")
        probs = self.problems()
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("TwoFactorToken.abi.json", probs[0])
        self.assertIn(RELEASE, probs[0])

    def test_missing_required_artefact(self):
        self.export()
        (self.rel / "artefacts" / "TwoFactorToken.bytecode.hex").unlink()
        (self.rel / "artefacts" / "SHA256SUMS").unlink()
        write(self.rel / "artefacts" / "SHA256SUMS", "")
        probs = self.problems()
        self.assertTrue(any("TwoFactorToken.bytecode.hex" in p for p in probs), probs)

    def test_template_is_ignored(self):
        write(self.repo / "releases" / "_template" / "RELEASE.md", "# <version>\n")
        write(self.repo / "releases" / "_template" / "artefacts" / "junk", "x")
        write(self.repo / "releases" / "README.md", "# Releases\n")
        self.assertEqual(self.problems(), [])

    def test_releases_are_checked_independently(self):
        write(self.repo / "releases" / "v0.2.0" / "RELEASE.md", "# v0.2.0\n")
        probs = self.problems()
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("v0.2.0", probs[0])

    def test_a_folder_that_is_not_a_version_tag_is_reported(self):
        """#112: `record build` refuses such a name, so CI must refuse it before the tag and the broadcast."""
        for name in ("v9", "v0.1.0-testnet-2", "v0.3.0-base-sepolia", "0.2.0", "latest"):
            with self.subTest(name=name):
                write(self.repo / "releases" / name / "RELEASE.md", release_md())
                self.assertEqual(self.problems(), [f"releases/{name}: a release folder is named by its version tag, "
                                                   "for example v0.1.0-testnet (releases/README.md)"])
                shutil.rmtree(self.repo / "releases" / name)

    def test_version_tag_folders_are_accepted(self):
        for name in ("v0.2.0-poc", "v0.2.0", "v1.10.0-rc.1"):
            write(self.repo / "releases" / name / "RELEASE.md", release_md())
        self.assertEqual(self.problems(), [])


README_NOTICE_PROBLEM = f"README.md: the first 5 lines must contain exactly: {NOTICE}"


class TestRootReadme(RepoCase):
    """Spec #84 tests 1 to 5: the root README.md."""

    def test_missing(self):
        (self.repo / "README.md").unlink()
        self.assertEqual(self.problems(), ["README.md: missing"])

    def test_missing_fails_the_cli(self):
        import subprocess
        import sys
        (self.repo / "README.md").unlink()
        r = subprocess.run([sys.executable, str(SCRIPT), "check", "--repo", str(self.repo)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("README.md: missing", r.stdout + r.stderr)

    def test_notice_on_line_five_is_fine(self):
        write(self.repo / "README.md", "1\n2\n3\n4\n" + NOTICE + "\n")
        self.assertEqual(self.problems(), [])

    def test_notice_on_line_six(self):
        write(self.repo / "README.md", "1\n2\n3\n4\n5\n" + NOTICE + "\n")
        self.assertEqual(self.problems(), [README_NOTICE_PROBLEM])

    def test_notice_altered(self):
        for bad in (NOTICE.replace("testnet only", "testnet-only"), NOTICE[2:], NOTICE + " "):
            with self.subTest(bad=bad):
                write(self.repo / "README.md", f"# SecureToken\n\n{bad}\n")
                self.assertEqual(self.problems(), [README_NOTICE_PROBLEM])

    def test_symlink(self):
        real = self.tmp / "elsewhere.md"
        write(real, readme_md())
        (self.repo / "README.md").unlink()
        (self.repo / "README.md").symlink_to(real)
        probs = self.problems()
        self.assertEqual(len(probs), 1, probs)
        self.assertTrue(probs[0].startswith("README.md: is a symlink"), probs)

    def test_directory(self):
        (self.repo / "README.md").unlink()
        (self.repo / "README.md").mkdir()
        self.assertEqual(self.problems(), ["README.md: not a regular file"])

    def test_fifo_is_refused_and_does_not_block(self):
        (self.repo / "README.md").unlink()
        os.mkfifo(self.repo / "README.md")
        result = []
        t = threading.Thread(target=lambda: result.append(self.problems()), daemon=True)
        t.start()
        t.join(5)
        if t.is_alive():  # unblock the stuck open so the thread ends
            os.close(os.open(self.repo / "README.md", os.O_WRONLY | os.O_NONBLOCK))
            t.join(5)
            self.fail("a FIFO README.md blocked the check")
        self.assertEqual(result, [["README.md: not a regular file"]])

    def test_valid_readme_and_no_releases(self):
        import shutil
        shutil.rmtree(self.repo / "releases")
        shutil.rmtree(self.repo / "deployments")
        self.assertEqual(self.problems(), [])


ROOT = Path(__file__).resolve().parents[3]
SHADOW = "GitHub shows it in place of the root README.md"


class TestGithubReadme(RepoCase):
    """Spec #68 test 1: a README directly in .github/ would hide the root README on GitHub."""

    def test_readme_names_in_dot_github(self):
        for name in ("README.md", "readme.rst", "README", "Readme.txt", "readme"):
            with self.subTest(name=name):
                write(self.repo / ".github" / name, "x\n")
                self.assertEqual(self.problems(), [f".github/{name}: {SHADOW}"])
                (self.repo / ".github" / name).unlink()

    def test_other_files_are_fine(self):
        write(self.repo / ".github" / "workflows" / "README.md", "x\n")
        write(self.repo / "docs" / "README.md", "x\n")
        write(self.repo / ".github" / "CONTRIBUTING.md", "x\n")
        write(self.repo / ".github" / "readmes.md", "x\n")
        write(self.repo / ".github" / "notreadme", "x\n")
        self.assertEqual(self.problems(), [])

    def test_symlink_gives_the_symlink_problem(self):
        real = self.repo / "elsewhere.md"
        write(real, "x\n")
        (self.repo / ".github").mkdir()
        (self.repo / ".github" / "README.md").symlink_to(real)
        self.assertEqual(self.problems(),
                         [".github/README.md: is a symlink; symlinks are not followed"])

    def test_the_real_repository_gives_none(self):
        self.assertEqual(repo_problems(str(ROOT)), [])


if __name__ == "__main__":
    unittest.main()
