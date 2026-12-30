"""The check_pins.py command line (S1.2, #4; the ports, S1.2b, #21), on temporary git trees.

Exit codes: 0 when clean, 1 when it prints problems (one per line), 2 for unusable input.
By default it checks the committed tree; `--lockfile PATH` checks another lockfile instead, and
`--swift-resolved PATH` another Package.resolved.

Overrides (S1.2c, #52), test case 4: `check_tree` and `check_pins.py` report the override rules
with the other package.json problems, and the lockfile rule with the other lockfile problems.
Test case 9: `unapplied_overrides.py` prints each package whose root override the work tree's
lockfile does not apply, and its parent (#183), one per line, and exits 0, or 2 on unusable input; never 1.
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
from depcheck.tree import check_tree
from fixture import (
    JAR_SHA256, JSON_LIB_JAR, KOTLIN_APT, KOTLIN_JARS, KOTLIN_MAVEN, KOTLIN_PACKAGES, OVERRIDES, SWIFT_MANIFEST,
    SWIFT_PACKAGES, SWIFT_RESOLVED, WORKSPACE_DIR, apt_packages_text, git_tree, good_lock, good_tree,
    maven_jars_text, overridden_lock, overridden_root_package, package_resolved, package_swift,
    registry_entry, workspace_package, write_tree,
)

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

    def other_resolved(self, resolved):
        path = os.path.join(self.etc, "Package.resolved")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(resolved, f)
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

    # The ports (S1.2b, #21)

    def test_clean_tree_reports_the_port_files(self):
        self.tree()
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0, out)
        self.assertIn(KOTLIN_APT, out)
        self.assertIn(KOTLIN_MAVEN, out)
        self.assertIn(SWIFT_RESOLVED, out)

    def test_missing_port_pin_files_are_problems(self):
        for rel in (KOTLIN_APT, KOTLIN_MAVEN, SWIFT_MANIFEST, SWIFT_RESOLVED):
            with self.subTest(file=rel):
                self.tearDown()
                self.setUp()
                self.tree(**{rel: None})
                code, out, _ = self.run_cli()
                self.assertEqual(code, 1)
                self.assertTrue(any(x.startswith(rel + ": ") for x in out.splitlines()), out)

    def test_untracked_package_resolved_is_not_the_committed_tree(self):
        self.tree(**{SWIFT_RESOLVED: None})
        write_tree(self.root, {SWIFT_RESOLVED: json.dumps(package_resolved())})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn(SWIFT_RESOLVED, out)

    def test_an_unpinned_apt_package_names_the_file_and_line(self):
        text = apt_packages_text().replace("kotlin=1.3.31+ds1-1", "kotlin")
        self.tree(**{KOTLIN_APT: text})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if x.startswith(KOTLIN_APT + ": ")]
        self.assertIn("line 2", line)
        self.assertIn("kotlin", line)

    def test_apt_packages_must_be_exactly_the_eight(self):
        missing = dict(KOTLIN_PACKAGES)
        del missing["libezmorph-java"]
        extra = dict(KOTLIN_PACKAGES, **{"openjdk-17-jre-headless": "17.0.1-1"})
        # Ubuntu 24.04 does not package json-lib, so it comes from Maven Central instead.
        json_lib = dict(KOTLIN_PACKAGES, **{"libjson-lib-java": "2.4-1"})
        for packages, name in ((missing, "libezmorph-java"), (extra, "openjdk-17-jre-headless"),
                               (json_lib, "libjson-lib-java")):
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                self.tree(**{KOTLIN_APT: apt_packages_text(packages)})
                code, out, _ = self.run_cli()
                self.assertEqual(code, 1)
                [line] = [x for x in out.splitlines() if x.startswith(KOTLIN_APT + ": ")]
                self.assertIn(name, line)

    def test_a_malformed_maven_jar_line_names_the_file_and_line(self):
        text = maven_jars_text().replace("  ", " ")
        self.tree(**{KOTLIN_MAVEN: text})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if x.startswith(KOTLIN_MAVEN + ": ")]
        self.assertIn("line 1", line)

    def test_a_placeholder_jar_hash_is_a_problem(self):
        # check_pins.py gates CI's test job and the Lockfiles commit job, so a placeholder hash
        # must fail here too, not only in ports-deps' sha256sum --check --strict.
        self.tree(**{KOTLIN_MAVEN: maven_jars_text({JSON_LIB_JAR: "0" * 64})})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1, out)
        [line] = [x for x in out.splitlines() if x.startswith(KOTLIN_MAVEN + ": ")]
        self.assertIn("line 1", line)
        self.assertIn("placeholder", line)

    def test_maven_jars_must_be_exactly_the_json_lib_jar(self):
        other = "net/sf/ezmorph/ezmorph/1.0.6/ezmorph-1.0.6.jar"
        cases = (({}, JSON_LIB_JAR),
                 ({other: JAR_SHA256}, JSON_LIB_JAR),
                 (dict(KOTLIN_JARS, **{other: JAR_SHA256}), other))
        for jars, path in cases:
            with self.subTest(jars=jars):
                self.tearDown()
                self.setUp()
                self.tree(**{KOTLIN_MAVEN: maven_jars_text(jars)})
                code, out, _ = self.run_cli()
                self.assertEqual(code, 1)
                lines = [x for x in out.splitlines() if x.startswith(KOTLIN_MAVEN + ": ")]
                self.assertTrue(any(path in x for x in lines), out)

    def test_a_floating_swift_requirement_is_a_problem(self):
        url = SWIFT_PACKAGES[0][0]
        self.tree(**{SWIFT_MANIFEST: package_swift({url: 'from: "5.4.0"'})})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if x.startswith(SWIFT_MANIFEST + ": ")]
        self.assertIn(url, line)

    def test_package_resolved_problems_are_reported(self):
        resolved = package_resolved()
        resolved["pins"][2]["state"]["version"] = "0.17.1"
        self.tree(**{SWIFT_RESOLVED: json.dumps(resolved)})
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if x.startswith(SWIFT_RESOLVED + ": ")]
        self.assertIn("0.17.1", line)

    def test_swift_resolved_option_checks_that_file_instead(self):
        self.tree(**{SWIFT_RESOLVED: None})
        code, out, _ = self.run_cli("--swift-resolved", self.other_resolved(package_resolved()))
        self.assertEqual(code, 0, out)

    def test_swift_resolved_option_reports_problems_in_that_file(self):
        self.tree()
        resolved = package_resolved()
        del resolved["pins"][0]
        path = self.other_resolved(resolved)
        code, out, _ = self.run_cli("--swift-resolved", path)
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if x.startswith(path + ": ")]
        self.assertIn("bigint", line)

    def test_both_options_together(self):
        self.tree(**{"package-lock.json": None, SWIFT_RESOLVED: None})
        code, out, _ = self.run_cli("--lockfile", self.other_lockfile(good_lock()),
                                    "--swift-resolved", self.other_resolved(package_resolved()))
        self.assertEqual(code, 0, out)

    def test_unusable_port_files(self):
        cases = {
            SWIFT_RESOLVED: "{not json",
            SWIFT_MANIFEST: '.package(url: "https://x/y.git", exact: "1.0.0"\n',
        }
        for rel, text in cases.items():
            with self.subTest(file=rel):
                self.tearDown()
                self.setUp()
                self.tree(**{rel: text})
                code, _, err = self.run_cli()
                self.assertEqual(code, 2)
                self.assertIn(rel, err)

    def test_missing_swift_resolved_option_file_is_unusable(self):
        self.tree()
        code, _, err = self.run_cli("--swift-resolved", os.path.join(self.etc, "nope.resolved"))
        self.assertEqual(code, 2)
        self.assertIn("nope.resolved", err)

    def test_script_runs_from_any_directory(self):
        self.tree()
        script = os.path.join(TOOL_DIR, "check_pins.py")
        result = subprocess.run([sys.executable, script, "--root", self.root],
                                capture_output=True, text=True, cwd=self.etc)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    # Overrides (S1.2c, #52), test case 4

    def overridden_tree(self, root=None, lock=None, **changes):
        """The good tree with the root's `OVERRIDES` and a lockfile that applies them, then `changes`."""
        root = overridden_root_package() if root is None else root
        lock = overridden_lock() if lock is None else lock
        self.tree(**{"package.json": json.dumps(root), "package-lock.json": json.dumps(lock), **changes})

    def test_check_tree_passes_good_overrides(self):
        self.overridden_tree()
        self.assertEqual(check_tree(self.root).problems, [])
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0, out)

    def test_check_tree_reports_overrides_in_a_workspace(self):
        package = workspace_package()
        package["overrides"] = OVERRIDES
        self.overridden_tree(**{WORKSPACE_DIR + "/package.json": json.dumps(package)})
        problems = check_tree(self.root).problems
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(WORKSPACE_DIR + "/package.json: "), problems)
        self.assertIn("overrides", problems[0])

    def test_check_pins_exits_one_and_prints_a_ranged_override(self):
        root = overridden_root_package()
        root["overrides"]["solc"]["tmp"] = "^0.2.6"
        self.overridden_tree(root=root)
        script = os.path.join(TOOL_DIR, "check_pins.py")
        result = subprocess.run([sys.executable, script, "--root", self.root],
                                capture_output=True, text=True, cwd=self.etc)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        [line] = [x for x in result.stdout.splitlines() if "^0.2.6" in x]
        self.assertTrue(line.startswith("package.json: "), line)
        self.assertIn("overrides.solc.tmp", line)

    def test_check_tree_reports_an_override_the_lockfile_does_not_apply(self):
        lock = overridden_lock()
        lock["packages"]["node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        self.overridden_tree(lock=lock)
        code, out, _ = self.run_cli()
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if "0.0.33" in x]
        self.assertTrue(line.startswith("package-lock.json: node_modules/tmp: "), line)

    def test_lockfile_option_applies_the_overrides_to_that_file(self):
        # What the Lockfiles commit job runs on the generated lockfile before it commits it.
        self.overridden_tree()
        lock = overridden_lock()
        lock["packages"]["node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        path = self.other_lockfile(lock)
        code, out, _ = self.run_cli("--lockfile", path)
        self.assertEqual(code, 1)
        [line] = [x for x in out.splitlines() if "0.0.33" in x]
        self.assertTrue(line.startswith(path + ": node_modules/tmp: "), line)

    def test_root_overrides_that_are_not_an_object_are_unusable(self):
        root = overridden_root_package()
        root["overrides"] = []
        self.overridden_tree(root=root)
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("package.json", err)
        self.assertIn("overrides", err)



class UnappliedOverridesScriptTest(unittest.TestCase):
    """S1.2c test case 9: tools/deps/unapplied_overrides.py on a fixture work tree (git is not needed)."""

    SCRIPT = os.path.join(TOOL_DIR, "unapplied_overrides.py")

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._dir.name, "repo")
        self.etc = os.path.join(self._dir.name, "etc")
        os.makedirs(self.etc)
        self.package = overridden_root_package()
        self.lock = overridden_lock()

    def tearDown(self):
        self._dir.cleanup()

    def add_parent(self, parent, package, spec, version=None):
        """`parent` depends on `package` at `spec`, and, with `version`, node_modules/<package> is that."""
        entry = registry_entry(parent, "1.0.0")
        entry["dependencies"] = {package: spec}
        self.lock["packages"][f"node_modules/{parent}"] = entry
        if version is not None:
            self.lock["packages"][f"node_modules/{package}"] = registry_entry(package, version)

    def run_script(self, package_json=None, lockfile=None):
        """Write package.json and package-lock.json, run the script from another directory, and return
        (exit code, stdout, stderr). Each argument is the text to write, "missing" to leave the file
        out, or None for the JSON of self.package or self.lock."""
        files = {"package.json": json.dumps(self.package) if package_json is None else package_json,
                 "package-lock.json": json.dumps(self.lock) if lockfile is None else lockfile}
        write_tree(self.root, {rel: text for rel, text in files.items() if text != "missing"})
        result = subprocess.run([sys.executable, self.SCRIPT, "--root", self.root],
                                capture_output=True, text=True, cwd=self.etc)
        return result.returncode, result.stdout, result.stderr

    def test_prints_each_unapplied_package_and_its_parent_one_per_line_sorted(self):
        # npm keeps the old copies when only the package is named and its parent has moved (#183).
        self.package["overrides"]["ethers"] = {"ws": "8.23.0"}
        self.add_parent("ethers", "ws", "8.21.0", version="8.21.0")
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "ethers\nsolc\ntmp\nws\n", ""))

    def test_prints_only_the_unapplied_override_and_its_parent(self):
        self.package["overrides"]["ethers"] = {"ws": "8.23.0"}
        self.add_parent("ethers", "ws", "8.21.0", version="8.21.0")
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "ethers\nws\n", ""))

    def test_prints_a_parent_once_when_two_of_its_packages_are_unapplied(self):
        self.package["overrides"]["solc"]["ws"] = "8.23.0"
        self.lock["packages"]["node_modules/solc"]["dependencies"]["ws"] = "8.21.0"
        self.lock["packages"]["node_modules/ws"] = registry_entry("ws", "8.21.0")
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "solc\ntmp\nws\n", ""))

    def test_prints_a_package_once_when_two_parents_override_it(self):
        self.package["overrides"]["x"] = {"tmp": "0.2.6"}
        self.add_parent("x", "tmp", "0.0.33")
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "solc\ntmp\nx\n", ""))

    def test_leaves_out_a_parent_that_is_only_asked_for_with_a_range(self):
        # npm would move it to the newest version in that range, and other packages with it.
        self.add_parent("x", "solc", "^0.8.0")
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "tmp\n", ""))

    def test_names_a_parent_that_we_pin_even_if_another_package_asks_for_it_with_a_range(self):
        self.add_parent("x", "solc", "^0.8.0")
        self.lock["packages"]["packages/app"] = {"dependencies": {"solc": "0.8.24"}}
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "solc\ntmp\n", ""))

    def test_prints_nothing_when_every_override_is_applied(self):
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "", ""))

    def test_prints_nothing_when_there_are_no_overrides(self):
        del self.package["overrides"]
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        code, out, err = self.run_script()
        self.assertEqual((code, out, err), (0, "", ""))

    def test_reads_the_work_tree_not_the_committed_tree(self):
        # The Lockfiles generate job runs it on the lockfile npm has just written, before any commit.
        self.lock["packages"]["node_modules/tmp"]["version"] = "0.0.33"
        write_tree(self.root, {"package.json": json.dumps(self.package),
                               "package-lock.json": json.dumps(overridden_lock())})
        git_tree(self.root, {})
        code, out, _ = self.run_script()
        self.assertEqual((code, out), (0, "solc\ntmp\n"))

    def test_unusable_input_exits_two_with_an_error_line(self):
        cases = {
            "a missing package-lock.json": {"lockfile": "missing"},
            "a malformed package-lock.json": {"lockfile": "{not json"},
            "a package-lock.json that is not an object": {"lockfile": "[]"},
            "a missing package.json": {"package_json": "missing"},
            "a malformed package.json": {"package_json": "{not json"},
            '"overrides": []': {"package_json": json.dumps(dict(overridden_root_package(), overrides=[]))},
        }
        for case, files in cases.items():
            with self.subTest(case=case):
                self.tearDown()
                self.setUp()
                code, out, err = self.run_script(**files)
                self.assertEqual(code, 2, out + err)
                self.assertEqual(out, "")
                self.assertTrue(err.startswith("error: "), err)

    def test_root_that_is_not_a_directory_exits_two(self):
        result = subprocess.run([sys.executable, self.SCRIPT, "--root", os.path.join(self.etc, "nope")],
                                capture_output=True, text=True, cwd=self.etc)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertTrue(result.stderr.startswith("error: "), result.stderr)


if __name__ == "__main__":
    unittest.main()
