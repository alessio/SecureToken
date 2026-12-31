"""Lint for .github/workflows (spec #17, T6): SHA pins, top-level permissions, no memo cache.

Unit cases for each rule, then the same rules applied to every workflow in the repository.
"""
import tempfile
import unittest
from pathlib import Path

from cicheck.workflow_lint import (
    MEMO_CACHE_WORKFLOWS,
    lint,
    memo_cache_problems,
    permissions_problems,
    pin_consistency_problems,
    uses_problems,
    workflow_files,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SHA = "0123456789abcdef0123456789abcdef01234567"  # 40 lower-case hex digits


class UsesRuleTest(unittest.TestCase):
    def test_sha_pin_with_version_comment_passes(self):
        for line in [f"      - uses: actions/checkout@{SHA} # v5",
                     f"      - uses: actions/checkout@{SHA} # v5.0.0",
                     f"        uses: actions/setup-python@{SHA}  #v6",
                     f"- uses: owner/repo/path/to/action@{SHA} # v1.2"]:
            with self.subTest(line=line):
                self.assertEqual(uses_problems(line + "\n"), [])

    def test_unpinned_or_malformed_pins_fail(self):
        for line in ["      - uses: actions/checkout@v4",
                     "      - uses: actions/checkout@main",
                     f"      - uses: actions/checkout@{SHA[:39]} # v5",   # 39 hex digits
                     f"      - uses: actions/checkout@{SHA}0 # v5",       # 41 hex digits
                     f"      - uses: actions/checkout@{SHA.upper()} # v5",
                     f"      - uses: actions/checkout@{SHA}",             # no version comment
                     f"      - uses: actions/checkout@{SHA} # latest",
                     f"      - uses: actions/checkout@{SHA} # v5 extra"]:
            with self.subTest(line=line):
                self.assertEqual(len(uses_problems(line + "\n")), 1)

    def test_local_actions_are_exempt(self):
        self.assertEqual(uses_problems("      - uses: ./.github/actions/setup\n"), [])

    def test_flow_style_uses_is_checked(self):
        self.assertEqual(len(uses_problems("      - {uses: actions/checkout@v4}\n")), 1)

    def test_comment_lines_are_not_uses_lines(self):
        self.assertEqual(uses_problems("      # uses: actions/checkout@v4\n"), [])

    def test_problem_names_the_line(self):
        text = "jobs:\n  t:\n    steps:\n      - uses: actions/checkout@v4\n"
        [problem] = uses_problems(text)
        self.assertIn("line 4", problem)
        self.assertIn("actions/checkout@v4", problem)


class PermissionsRuleTest(unittest.TestCase):
    def test_top_level_permissions_pass(self):
        for text in ["name: x\npermissions: {contents: read}\njobs: {}\n",
                     "name: x\npermissions:\n  contents: read\njobs: {}\n"]:
            with self.subTest(text=text):
                self.assertEqual(permissions_problems(text), [])

    def test_missing_or_job_level_only_permissions_fail(self):
        for text in ["name: x\njobs: {}\n",
                     "jobs:\n  t:\n    permissions: {contents: read}\n",
                     "# permissions: {contents: read}\njobs: {}\n"]:
            with self.subTest(text=text):
                self.assertEqual(len(permissions_problems(text)), 1)


CACHE_STEP = """\
    steps:
      - uses: actions/cache@{sha} # v4
        with:
          path: ~/.cache/pip
          key: {key}
      - name: Unit tests
        run: python -m unittest
"""


class MemoCacheRuleTest(unittest.TestCase):
    def test_memo_cache_dir_is_rejected_anywhere(self):
        text = "    env: {MEMO_CACHE_DIR: /tmp/memo}\n"
        self.assertEqual(len(memo_cache_problems(text)), 1)

    def test_cache_step_with_memo_key_is_rejected(self):
        text = CACHE_STEP.format(sha=SHA, key="memo-${{ github.sha }}")
        [problem] = memo_cache_problems(text)
        self.assertIn("line 5", problem)

    def test_cache_restore_step_with_memo_restore_keys_is_rejected(self):
        text = (f"      - uses: actions/cache/restore@{SHA} # v4\n"
                "        with:\n"
                "          path: ~/.cache/x\n"
                "          key: x-${{ github.sha }}\n"
                "          restore-keys: |\n"
                "            x-\n"
                "            memo-\n")
        self.assertEqual(len(memo_cache_problems(text)), 1)

    def test_flow_style_memo_key_is_rejected(self):
        text = (f"      - uses: actions/cache@{SHA} # v4\n"
                "        with: {path: ~/.cache/x, key: memo-1}\n")
        self.assertEqual(len(memo_cache_problems(text)), 1)

    def test_cache_step_with_other_key_passes(self):
        text = CACHE_STEP.format(sha=SHA, key="pip-${{ hashFiles('requirements.txt') }}")
        self.assertEqual(memo_cache_problems(text), [])

    def test_memo_key_outside_a_cache_step_passes(self):
        # A pip cache step, then another action with a `key` input: the steps do not mix.
        text = (CACHE_STEP.format(sha=SHA, key="pip-1")
                + f"      - uses: some/action@{SHA} # v1\n"
                + "        with: {key: memo-1}\n")
        self.assertEqual(memo_cache_problems(text), [])

    def test_gh_cache_command_that_names_memo_keys_passes(self):
        # As in memo-cache-reset.yml, which deletes the memo-* caches.
        text = ("      - run: |\n"
                "          gh cache list --key memo- --json id -q '.[].id' |\n"
                "            xargs -r -n1 gh cache delete\n")
        self.assertEqual(memo_cache_problems(text), [])


class LintTest(unittest.TestCase):
    MEMO_RESTORE = ("name: x\npermissions: {contents: read}\njobs:\n  t:\n    steps:\n"
                    f"      - uses: actions/cache/restore@{SHA} # v4\n"
                    "        with: {path: ~/.cache/securetoken/memo, key: memo-1}\n")

    def test_only_nightly_may_restore_the_memo_cache(self):
        self.assertEqual(MEMO_CACHE_WORKFLOWS, frozenset({"nightly.yml"}))
        self.assertEqual(lint("nightly.yml", self.MEMO_RESTORE), [])
        self.assertEqual(len(lint("ci.yml", self.MEMO_RESTORE)), 1)

    def test_every_rule_applies_to_every_workflow(self):
        text = "name: x\njobs:\n  t:\n    steps:\n      - uses: actions/checkout@v4\n"
        for name in ["ci.yml", "nightly.yml"]:
            with self.subTest(name=name):
                self.assertEqual(len(lint(name, text)), 2)  # unpinned, no permissions

    def test_workflow_files_include_yml_and_yaml(self):
        with tempfile.TemporaryDirectory() as root:
            wf = Path(root, ".github", "workflows")
            wf.mkdir(parents=True)
            for name in ["b.yaml", "a.yml", "notes.md"]:
                (wf / name).write_text("x\n")
            self.assertEqual([p.name for p in workflow_files(root)], ["a.yml", "b.yaml"])


class PinConsistencyTest(unittest.TestCase):
    OTHER = "f" * 40

    @staticmethod
    def step(action, sha, version):
        return f"      - uses: {action}@{sha} # {version}\n"

    def test_same_pin_in_two_files_passes(self):
        step = self.step("actions/checkout", SHA, "v7.0.1")
        self.assertEqual(pin_consistency_problems({"a.yml": step, "b.yml": step + step}), [])

    def test_two_shas_in_two_files_is_one_problem_that_names_every_place(self):
        texts = {"a.yml": self.step("actions/checkout", SHA, "v7.0.1"),
                 "b.yml": "\n" + self.step("actions/checkout", self.OTHER, "v5")}
        [problem] = pin_consistency_problems(texts)
        for part in ["actions/checkout", SHA, self.OTHER, "a.yml:1", "b.yml:2"]:
            self.assertIn(part, problem)

    def test_same_sha_with_two_version_comments_is_a_problem(self):
        texts = {"a.yml": self.step("actions/checkout", SHA, "v7.0.1"),
                 "b.yml": self.step("actions/checkout", SHA, "v5")}
        self.assertEqual(len(pin_consistency_problems(texts)), 1)

    def test_two_pins_in_one_file_is_a_problem(self):
        text = (self.step("actions/checkout", SHA, "v7")
                + self.step("actions/checkout", self.OTHER, "v7"))
        self.assertEqual(len(pin_consistency_problems({"a.yml": text})), 1)

    def test_different_actions_may_have_different_pins(self):
        text = (self.step("actions/checkout", SHA, "v7")
                + self.step("actions/setup-node", self.OTHER, "v6"))
        self.assertEqual(pin_consistency_problems({"a.yml": text}), [])

    def test_actions_in_one_repository_share_a_pin(self):
        text = (self.step("actions/cache", SHA, "v6")
                + self.step("actions/cache/restore", self.OTHER, "v6"))
        [problem] = pin_consistency_problems({"a.yml": text})
        self.assertIn("actions/cache", problem)

    def test_local_actions_and_comments_are_ignored(self):
        text = (self.step("actions/checkout", SHA, "v7")
                + "      # uses: actions/checkout@" + self.OTHER + " # v5\n"
                + "      - uses: ./.github/actions/setup\n"
                + "      - uses: ./.github/actions/other\n")
        self.assertEqual(pin_consistency_problems({"a.yml": text}), [])

    def test_every_line_form_the_lint_accepts_is_compared(self):
        good = self.step("dtolnay/rust-toolchain", SHA, "v7.0.1")
        for line in [f"        uses: dtolnay/rust-toolchain@{self.OTHER} # v7.0.1\n",  # after `- name:`
                     f"      - uses: dtolnay/rust-toolchain@{SHA} # v7\n",
                     f"      - uses: Dtolnay/Rust-Toolchain@{self.OTHER} # v7.0.1\n"]:  # GitHub ignores case
            with self.subTest(line=line):
                self.assertEqual(uses_problems(line), [])
                [problem] = pin_consistency_problems({"a.yml": good + good, "b.yml": line})
                for part in ["a.yml:1, a.yml:2", "b.yml:1", "# v7.0.1"]:
                    self.assertIn(part, problem)

    def test_spacing_before_the_version_does_not_matter(self):
        text = f"- uses: a/b@{SHA} # v7\n- uses: a/b@{SHA}  #v7\n"
        self.assertEqual(pin_consistency_problems({"a.yml": text}), [])


class RepositoryWorkflowsTest(unittest.TestCase):
    def test_every_action_has_one_pin_across_the_workflows(self):
        texts = {p.name: p.read_text(encoding="utf-8") for p in workflow_files(REPO_ROOT)}
        self.assertEqual(pin_consistency_problems(texts), [])
        # A mutant of the real ci.yml: its first checkout pin is left behind by an update.
        old = next(line for line in texts["ci.yml"].splitlines() if "actions/checkout@" in line)
        stale = f"      - uses: actions/checkout@{SHA} # v5"
        texts["ci.yml"] = texts["ci.yml"].replace(old, stale, 1)
        self.assertEqual(len(pin_consistency_problems(texts)), 1)

    def test_known_workflows_are_found(self):
        names = {p.name for p in workflow_files(REPO_ROOT)}
        self.assertLessEqual({"ci.yml", "labels.yml", "memo-cache-reset.yml"}, names)

    def test_every_workflow_passes_the_lint(self):
        for path in workflow_files(REPO_ROOT):
            with self.subTest(workflow=path.name):
                self.assertEqual(lint(path.name, path.read_text(encoding="utf-8")), [])

    def test_memo_guard_catches_a_restore_added_to_ci_yml(self):
        # Mutants of the real ci.yml (CLAUDE.md section 4: gating jobs never restore the cache).
        text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertEqual(memo_cache_problems(text), [])
        lines = text.splitlines(keepends=True)
        at = next(i for i, line in enumerate(lines) if line.strip() == "steps:") + 1
        indent = lines[at][:len(lines[at]) - len(lines[at].lstrip())]
        mutants = {
            "cache key": [f"- uses: actions/cache@{SHA} # v4\n",
                          "  with:\n",
                          "    path: ~/.cache/securetoken/memo\n",
                          "    key: memo-${{ github.sha }}\n"],
            "restore-keys": [f"- uses: actions/cache/restore@{SHA} # v4\n",
                             "  with:\n",
                             "    path: ~/.cache/securetoken/memo\n",
                             "    key: x-${{ github.sha }}\n",
                             "    restore-keys: |\n",
                             "      memo-\n"],
            "MEMO_CACHE_DIR": ["- run: echo \"MEMO_CACHE_DIR=$HOME/m\" >> \"$GITHUB_ENV\"\n"],
        }
        for name, step in mutants.items():
            with self.subTest(mutant=name):
                mutant = "".join(lines[:at] + [indent + s for s in step] + lines[at:])
                self.assertEqual(len(lint("ci.yml", mutant)) - len(lint("ci.yml", text)), 1)
                self.assertEqual(len(memo_cache_problems(mutant)), 1)


if __name__ == "__main__":
    unittest.main()
