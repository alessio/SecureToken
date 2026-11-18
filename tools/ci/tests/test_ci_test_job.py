"""The `test` job of ci.yml audits the known gaps on every pull request and push (spec #22).

It declares `permissions: {contents: read, issues: read}`, and a step runs
`python tools/ci/audit_gaps.py` with `GITHUB_TOKEN: ${{ github.token }}` passed through `env`.
The workflow is read as text, as the workflow lint reads it.
"""
import re
import unittest
from pathlib import Path

CI = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "ci.yml"


def job_text(text, name):
    """The lines of job `name`: from `  name:` to the next line indented two spaces or less."""
    lines = text.splitlines()
    start = lines.index(f"  {name}:")
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].startswith("   ")), len(lines))
    return "\n".join(lines[start:end])


def steps(job):
    """Each step of a job, from its `      - ` line to the next."""
    found = []
    for line in job.splitlines():
        if line.startswith("      - "):
            found.append([line])
        elif found and line.startswith("        "):
            found[-1].append(line)
    return ["\n".join(step) for step in found]


class TestJobTest(unittest.TestCase):
    def setUp(self):
        self.job = job_text(CI.read_text(encoding="utf-8"), "test")

    def test_the_job_may_read_issues(self):
        self.assertRegex(self.job, re.compile(
            r"^    permissions: \{contents: read, issues: read\}$", re.M))

    def test_a_step_audits_the_known_gaps_with_the_job_token(self):
        audit = [s for s in steps(self.job) if "audit_gaps.py" in s]
        self.assertEqual(len(audit), 1, self.job)
        self.assertRegex(audit[0], re.compile(r"^        run: python tools/ci/audit_gaps\.py$", re.M))
        self.assertRegex(audit[0], re.compile(
            r"^          GITHUB_TOKEN: \$\{\{ github\.token \}\}$", re.M))

    def test_the_ci_tool_tests_still_run(self):
        self.assertIn("run: PYTHONPATH=tools/ci python -m unittest discover -s tools/ci/tests -v",
                      self.job)


if __name__ == "__main__":
    unittest.main()
