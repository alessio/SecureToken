"""The Lockfiles workflow's write job keeps the guarantees tools/deps/README.md states (PR #25 review, #4).

`commit` is the only job that can push. It runs only for a pull request from a branch of this
repository, and it never pushes to the default branch: on `main` the workflow only verifies.
`main` has no branch protection, so the job's own condition is all that keeps the bot off it.

The workflow is read as text, line by line, as tools/ci reads workflows, so no YAML parser is needed.
"""
import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "lockfiles.yml"
JOB_INDENT = 2  # `jobs.<id>:` lines are indented two spaces


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _is_code(line):
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def job_lines(text, job):
    """The lines of `jobs.<job>`, from its header to the next code line indented no deeper."""
    lines = text.splitlines()
    start = lines.index(" " * JOB_INDENT + job + ":")
    end = next((i for i in range(start + 1, len(lines))
                if _is_code(lines[i]) and _indent(lines[i]) <= JOB_INDENT), len(lines))
    return lines[start:end]


def job_condition(text, job):
    """The job-level `if:` expression on one line, with a folded (`>-`) block joined by spaces."""
    lines = job_lines(text, job)
    for i, line in enumerate(lines):
        m = re.match(r"^( *)if:\s*(.*)$", line)
        if m is None or len(m.group(1)) != JOB_INDENT + 2:
            continue
        parts = [] if m.group(2) in (">", ">-", "|", "|-") else [m.group(2)]
        for more in lines[i + 1:]:
            if _is_code(more) and _indent(more) <= len(m.group(1)):
                break
            parts.append(more.strip())
        return " ".join(p for p in parts if p)
    return None


class CommitJobConditionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.condition = job_condition(WORKFLOW.read_text(encoding="utf-8"), "commit")

    def test_the_commit_job_has_a_condition(self):
        self.assertIsNotNone(self.condition, "jobs.commit has no if:")

    def test_every_clause_must_hold(self):
        # The clauses below only guard the job if they are joined with &&.
        self.assertNotIn("||", self.condition)

    def test_runs_only_for_pull_requests_from_this_repository(self):
        for clause in ("github.event_name == 'pull_request'",
                       "github.event.pull_request.head.repo.full_name == github.repository"):
            with self.subTest(clause=clause):
                self.assertIn(clause, self.condition)

    def test_never_pushes_to_the_default_branch(self):
        # The push target is refs/heads/<github.head_ref>. A pull request whose head branch is
        # main (say, main into a release branch) must not let the bot commit to main directly.
        self.assertIn("github.head_ref != github.event.repository.default_branch", self.condition)


class JobConditionParserTest(unittest.TestCase):
    """`job_condition` reads the forms the workflows use."""

    def test_folded_condition(self):
        text = ("jobs:\n  a:\n    if: >-\n      x == 'y'\n      && z\n    runs-on: r\n"
                "  b:\n    runs-on: r\n")
        self.assertEqual(job_condition(text, "a"), "x == 'y' && z")

    def test_single_line_condition(self):
        self.assertEqual(job_condition("jobs:\n  a:\n    if: x && y\n    runs-on: r\n", "a"), "x && y")

    def test_step_conditions_are_not_the_job_condition(self):
        text = "jobs:\n  a:\n    steps:\n      - if: x\n        run: y\n"
        self.assertIsNone(job_condition(text, "a"))


if __name__ == "__main__":
    unittest.main()
