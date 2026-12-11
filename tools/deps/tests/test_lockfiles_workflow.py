"""The Lockfiles workflow's write job keeps the guarantees tools/deps/README.md states (PR #25 review, #4).

`commit` is the only job that can push. It runs only for a pull request from a branch of this
repository, and it never pushes to the default branch: on `main` the workflow only verifies.
`main` has no branch protection, so the job's own condition is all that keeps the bot off it.

The `generate` job applies the root overrides (S1.2c, #52, test case 10): its "Apply the root
overrides" step runs between "Resolve package-lock.json" and the compare step, and runs
`npm update --package-lock-only --ignore-scripts` on exactly the packages that
tools/deps/unapplied_overrides.py prints, only when it prints any (Adviser decision 1 on #52).

The workflow is read as text, line by line, as tools/ci reads workflows, so no YAML parser is needed.
"""
import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "lockfiles.yml"
JOB_INDENT = 2  # `jobs.<id>:` lines are indented two spaces
STEP_INDENT = 6  # `- name:` / `- uses:` lines of a job's steps are indented six spaces
RESOLVE, APPLY, COMPARE = ("Resolve package-lock.json", "Apply the root overrides",
                           "Compare with the committed package-lock.json")
SCRIPT = "python3 tools/deps/unapplied_overrides.py"
GUARD = 'if [ -n "$packages" ]; then'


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


def job_steps(text, job):
    """[(name or None, lines)] for each step of `jobs.<job>`, in order."""
    steps = []
    for line in job_lines(text, job):
        if _indent(line) == STEP_INDENT and line.lstrip().startswith("- "):
            steps.append([None, [line]])
        elif steps and (not _is_code(line) or _indent(line) > STEP_INDENT):
            steps[-1][1].append(line)
        elif steps and _is_code(line):
            break  # the end of the steps list
    for step in steps:
        for line in step[1]:
            m = re.match(r"^ *(?:- )?name:\s*(.+?)\s*$", line)
            if m and _indent(line.replace("- ", "  ", 1)) == STEP_INDENT + 2:
                step[0] = m.group(1)
                break
    return [(name, lines) for name, lines in steps]


def run_block(step_lines):
    """The lines of a step's `run: |` block, without the key line, dedented to the block."""
    for i, line in enumerate(step_lines):
        m = re.match(r"^( *)run:\s*\|-?\s*$", line)
        if m is None:
            continue
        body = []
        for more in step_lines[i + 1:]:
            if more.strip() and _indent(more) <= len(m.group(1)):
                break
            body.append(more)
        depth = min((_indent(b) for b in body if b.strip()), default=0)
        return [b[depth:] for b in body]
    return None


def shell_code(lines):
    """The lines that are shell code: neither blank nor a comment."""
    return [line for line in lines if line.strip() and not line.strip().startswith("#")]


class ApplyOverridesStepTest(unittest.TestCase):
    """S1.2c test case 10."""

    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.steps = job_steps(cls.text, "generate")
        cls.apply = next((lines for name, lines in cls.steps if name == APPLY), None)

    def setUp(self):
        self.assertIsNotNone(self.apply, f"generate has no {APPLY!r} step")
        self.code = shell_code(run_block(self.apply) or [])

    def test_the_step_runs_between_resolve_and_compare(self):
        names = [name for name, _ in self.steps]
        self.assertIn(RESOLVE, names)
        at = names.index(RESOLVE)
        self.assertEqual(names[at:at + 3], [RESOLVE, APPLY, COMPARE])

    def test_the_step_runs_the_script(self):
        self.assertTrue(any(SCRIPT in line for line in self.code), self.code)

    def test_a_failing_script_fails_the_step(self):
        # The script exits 2 on unusable input; bash -e stops on a failed command substitution.
        [line] = [line for line in self.code if SCRIPT in line]
        self.assertEqual(line.strip(), f"packages=$({SCRIPT})")
        self.assertFalse(any("continue-on-error" in line for line in self.apply))

    def test_npm_update_is_lockfile_only_without_scripts_and_named(self):
        [line] = [line for line in self.code if "npm update" in line]
        words = line.split()
        for flag in ("--package-lock-only", "--ignore-scripts"):
            with self.subTest(flag=flag):
                self.assertIn(flag, words)
        # Only the packages the script printed: a bare npm update re-resolves the whole tree.
        self.assertEqual(words[-2:], ["--", "$packages"])

    def test_npm_update_runs_only_inside_the_guard(self):
        guard = [i for i, line in enumerate(self.code) if line.strip() == GUARD]
        self.assertEqual(len(guard), 1, self.code)
        start = guard[0]
        end = next((i for i in range(start + 1, len(self.code))
                    if self.code[i].strip() == "fi" and _indent(self.code[i]) == _indent(self.code[start])), None)
        self.assertIsNotNone(end, "the guard has no matching fi")
        [at] = [i for i, line in enumerate(self.code) if "npm update" in line]
        self.assertTrue(start < at < end, self.code)
        self.assertGreater(_indent(self.code[at]), _indent(self.code[start]))

    def test_no_other_step_runs_npm_update(self):
        lines = shell_code(self.text.splitlines())
        self.assertEqual(len([line for line in lines if "npm update" in line]), 1)


class StepParserTest(unittest.TestCase):
    """`job_steps` and `run_block` read the forms the workflows use."""

    TEXT = ("jobs:\n"
            "  a:\n"
            "    runs-on: r\n"
            "    steps:\n"
            "      - uses: x@0123 # v1\n"
            "        with: {k: v}\n"
            "      # a comment between steps\n"
            "      - name: One\n"
            "        run: |\n"
            "          if [ -n \"$p\" ]; then\n"
            "            echo \"$p\"\n"
            "          fi\n"
            "      - id: two\n"
            "        name: Two\n"
            "        run: echo two\n"
            "  b:\n"
            "    runs-on: r\n")

    def test_steps_and_names(self):
        steps = job_steps(self.TEXT, "a")
        self.assertEqual([name for name, _ in steps], [None, "One", "Two"])

    def test_run_block(self):
        _, lines = job_steps(self.TEXT, "a")[1]
        self.assertEqual(run_block(lines), ['if [ -n "$p" ]; then', '  echo "$p"', "fi"])

    def test_single_line_run_is_not_a_block(self):
        _, lines = job_steps(self.TEXT, "a")[2]
        self.assertIsNone(run_block(lines))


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
