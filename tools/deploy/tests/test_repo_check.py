"""Spec #66 test 11: repo_problems on a temporary repository."""
import unittest

from deploytool.artefacts import export_artefacts
from deploytool.repo_check import repo_problems

from tests.helpers import NOTICE, RELEASE, TmpCase, artifact, make_project, make_repo, release_md, write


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


if __name__ == "__main__":
    unittest.main()
