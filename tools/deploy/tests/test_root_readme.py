"""Spec #84 tests 6 to 8: the real root README.md."""
import re
import unittest
from pathlib import Path

from deploytool.repo_check import repo_problems

ROOT = Path(__file__).resolve().parents[3]
README = ROOT / "README.md"
TEMPLATE = ROOT / "releases" / "_template" / "RELEASE.md"
DESIGN = ROOT / "docs" / "secure-erc20-README.md"


def section(text, heading):
    """The lines under `heading` up to the next `## ` heading."""
    lines = text.split("\n")
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start:end]


class TestRootReadme(unittest.TestCase):
    def test_repo_check_reports_no_readme_problem(self):
        self.assertEqual([p for p in repo_problems(str(ROOT)) if p.startswith("README.md")], [])

    def test_known_risks_match_the_release_template(self):
        template = TEMPLATE.read_text(encoding="utf-8")
        risks = [l for l in section(template, "## Known risks (carried through every stage, `skills/development-flow`)")
                 if re.match(r"\d\. ", l)]
        self.assertEqual(len(risks), 4)
        held = section(README.read_text(encoding="utf-8"), "## Known risks")
        self.assertEqual([l for l in held if l.strip()][:4], risks)
        fifth = [l for l in held if l.strip()][4]
        self.assertEqual(fifth, "5. After enrollment the device key alone can spend and change roles, "
                                "so the account is not two-factor after enrollment (P-008).")

    def test_links_resolve(self):
        text = README.read_text(encoding="utf-8")
        targets = re.findall(r"\]\(([^)\s]+)\)", text)
        targets += re.findall(r"^\[[^\]]+\]:\s*(\S+)", text, re.M)
        targets += re.findall(r"<((?:https?:|/)[^>\s]*)>", text)
        self.assertTrue(targets)
        for t in targets:
            with self.subTest(link=t):
                self.assertFalse(t.startswith(("http", "/")), t)
                path, _, frag = t.partition("#")
                self.assertTrue((ROOT / path).exists(), t)
                if frag:
                    headings = [l.lstrip("#").strip().lower().replace(" ", "-")
                                for l in (ROOT / path).read_text(encoding="utf-8").split("\n") if l.startswith("## ")]
                    self.assertIn(frag, headings)
        self.assertIn("docs/secure-erc20-README.md#limits", targets)
        self.assertIn("## Limits", DESIGN.read_text(encoding="utf-8").split("\n"))


if __name__ == "__main__":
    unittest.main()
