"""The check_pins.py command line (S1.2, #4), on temporary git trees.

Exit codes: 0 when clean, 1 when it prints problems (one per line), 2 for unusable input.
By default it checks the committed tree; `--lockfile PATH` checks another lockfile instead.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from depcheck.cli import main
from fixture import WORKSPACE_DIR, git_tree, good_lock, good_tree, workspace_package, write_tree

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CliTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._dir.name, "repo")
        self.etc = os.path.join(self._dir.name, "etc")
        os.makedirs(self.etc)

    def tearDown(self):
        self._dir.cleanup()

    def tree(self, **changes):
        """The good tree with `changes` applied (path -> text, or None to leave the file out)."""
        files = good_tree()
        for rel, text in changes.items():
            files.pop(rel, None)
            if text is not None:
                files[rel] = text
        git_tree(self.root, files)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", self.root, *args])
        return code, out.getvalue(), err.getvalue()

    def other_lockfile(self, lock):
        path = os.path.join(self.etc, "package-lock.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(lock, f)
        return path

    def test_clean_tree_exits_zero(self):
        self.tree()
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)

    def test_floating_spec_exits_one_and_names_file_and_dependency(self):
        package = workspace_package()
        package["dependencies"]["ethers"] = "^6.13.0"
        self.tree(**{WORKSPACE_DIR + "/package.json": json.dumps(package)})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        line = next(x for x in out.splitlines() if "^6.13.0" in x)
        self.assertIn(WORKSPACE_DIR + "/package.json", line)
        self.assertIn("ethers", line)

    def test_each_problem_is_on_its_own_line(self):
        package = workspace_package()
        package["dependencies"]["@openzeppelin/contracts"] = "^5.0.0"
        self.tree(**{WORKSPACE_DIR + "/package.json": json.dumps(package),
                     "contracts/foundry.toml": "[profile.default]\n"})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        problems = [x for x in out.splitlines() if not x.startswith("FAILED")]
        self.assertGreaterEqual(len(problems), 5, out)  # floating, conflict, lock version, 3 foundry
        self.assertTrue(any(x.startswith("contracts/foundry.toml: ") for x in problems), out)
        self.assertIn(f"FAILED: {len(problems)} problems", out)

    def test_missing_lockfile_is_a_problem(self):
        self.tree(**{"package-lock.json": None})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("package-lock.json", out)

    def test_untracked_lockfile_is_not_the_committed_tree(self):
        self.tree(**{"package-lock.json": None})
        write_tree(self.root, {"package-lock.json": json.dumps(good_lock())})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("package-lock.json", out)

    def test_lockfile_problems_are_reported(self):
        lock = good_lock()
        del lock["packages"]["node_modules/@openzeppelin/contracts"]["integrity"]
        self.tree(**{"package-lock.json": json.dumps(lock)})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("package-lock.json: ", out)
        self.assertIn("integrity", out)

    def test_other_lockfiles_are_problems(self):
        for name in ("yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json", WORKSPACE_DIR + "/package-lock.json"):
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                self.tree(**{name: "{}"})
                code, out, _ = self.run_cli()
                self.assertEqual(code, 1)
                self.assertIn(name, out)

    def test_package_json_outside_the_workspaces_is_a_problem(self):
        self.tree(**{"tools/x/package.json": json.dumps({"name": "x", "private": True})})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("tools/x/package.json", out)

    def test_untracked_package_json_is_ignored(self):
        self.tree()
        write_tree(self.root, {"node_modules/ethers/package.json": json.dumps(
            {"name": "ethers", "dependencies": {"ws": "^8.0.0"}})})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0, out)

    def test_foundry_problems_are_reported(self):
        self.tree(**{"enterprise/foundry.toml": "[profile.default]\nsolc_version = \"0.8.25\"\n"})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("enterprise/foundry.toml: ", out)

    def test_foundry_project_at_the_repository_root_is_a_problem(self):
        self.tree(**{"foundry.toml": "[profile.default]\n"})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertTrue(any(x.startswith("foundry.toml: ") for x in out.splitlines()), out)

    def test_lockfile_option_checks_that_file_instead(self):
        self.tree(**{"package-lock.json": None})
        code, out, _ = self.run_cli("--lockfile", self.other_lockfile(good_lock()))
        self.assertEqual(code, 0, out)

    def test_lockfile_option_reports_problems_in_that_file(self):
        self.tree()
        lock = good_lock()
        lock["lockfileVersion"] = 2
        path = self.other_lockfile(lock)
        code, out, _ = self.run_cli("--lockfile", path)
        self.assertEqual(code, 1)
        self.assertIn("lockfileVersion", out)
        self.assertIn(path, out)

    def test_missing_lockfile_option_file_is_unusable(self):
        self.tree()
        code, _, err = self.run_cli("--lockfile", os.path.join(self.etc, "nope.json"))
        self.assertEqual(code, 2)
        self.assertIn("nope.json", err)

    def test_invalid_json_is_unusable(self):
        for rel in ("package.json", WORKSPACE_DIR + "/package.json", "package-lock.json"):
            with self.subTest(file=rel):
                self.tearDown()
                self.setUp()
                self.tree(**{rel: "{not json"})
                code, _, err = self.run_cli()
                self.assertEqual(code, 2)
                self.assertIn(rel, err)

    def test_json_that_is_not_an_object_is_unusable(self):
        self.tree(**{"package.json": "[]"})
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("package.json", err)

    def test_invalid_toml_is_unusable(self):
        self.tree(**{"contracts/foundry.toml": "[profile.default\n"})
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("contracts/foundry.toml", err)

    def test_missing_root_package_json_is_unusable(self):
        self.tree(**{"package.json": None})
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("package.json", err)

    def test_missing_workspace_package_json_is_unusable(self):
        self.tree(**{WORKSPACE_DIR + "/package.json": None})
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn(WORKSPACE_DIR, err)

    def test_directory_that_is_not_a_git_work_tree_is_unusable(self):
        write_tree(self.root, good_tree())
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("git", err)

    def test_script_runs_from_any_directory(self):
        self.tree()
        script = os.path.join(TOOL_DIR, "check_pins.py")
        result = subprocess.run([sys.executable, script, "--root", self.root],
                                capture_output=True, text=True, cwd=self.etc)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
