"""The committed tree pins its JS and Solidity dependencies (S1.2, #4): test cases 5 to 8.

5. The root package.json, .npmrc and .nvmrc are as the spec defines them.
6. No tracked package.json floats or conflicts, and the shared dependencies have one pin each.
7. The root package-lock.json is the only lockfile, and it passes `lockfile_problems`.
8. The four Foundry projects pass `config_problems`.

Test case 7 stays red until the Lockfiles workflow commits package-lock.json.
"""
import json
import posixpath
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

from depcheck.foundry import config_problems
from depcheck.npm import floating_specs, lockfile_problems, version_conflicts

REPO_ROOT = Path(__file__).resolve().parents[3]

WORKSPACES = ["packages/authenticator-core", "packages/e2e-js", "apps/console", "research/pending-enroll"]
ROOT_PACKAGE = {
    "name": "securetoken",
    "private": True,
    "description": "npm workspaces: every JS package, plus the Solidity dependencies of the Foundry "
                   "projects. package-lock.json pins every version.",
    "workspaces": WORKSPACES,
    "dependencies": {"@openzeppelin/contracts": "5.0.2"},
}
NPMRC = ["save-exact=true", "install-strategy=hoisted"]
NODE_MAJOR = 22
PINS = {"ethers": "6.17.0", "ganache": "7.9.2", "solc": "0.8.24", "@openzeppelin/contracts": "5.0.2"}
SECTIONS = ("dependencies", "devDependencies", "optionalDependencies")
LOCKFILE_NAMES = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml"}
FOUNDRY_PROJECTS = {"contracts", "enterprise", "migration", "research/pending-enroll"}


def tracked():
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-z"],
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise AssertionError(f"cannot list tracked files with git: {exc}")
    return [p for p in out.decode("utf-8").split("\0") if p]


def named(basename):
    return sorted(p for p in tracked() if posixpath.basename(p) == basename)


def read_text(rel):
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def read_json(rel):
    return json.loads(read_text(rel))


class RootFilesTest(unittest.TestCase):
    """Test case 5."""

    def test_root_package_json_is_exactly_the_spec(self):
        self.assertEqual(read_json("package.json"), ROOT_PACKAGE)

    def test_nvmrc_holds_one_exact_node_22_version(self):
        m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\n?", read_text(".nvmrc"))
        self.assertIsNotNone(m, "one MAJOR.MINOR.PATCH line")
        self.assertEqual(int(m.group(1)), NODE_MAJOR)

    def test_npmrc_saves_exact_versions_and_states_the_hoisted_placement(self):
        lines = [line.strip() for line in read_text(".npmrc").splitlines()
                 if line.strip() and not line.lstrip().startswith(("#", ";"))]
        self.assertEqual(sorted(lines), sorted(NPMRC))

    def test_root_files_are_tracked(self):
        files = set(tracked())
        for rel in ("package.json", ".npmrc", ".nvmrc"):
            with self.subTest(file=rel):
                self.assertTrue(rel in files, f"{rel} is not tracked by git")


class PackageJsonPinsTest(unittest.TestCase):
    """Test case 6."""

    @classmethod
    def setUpClass(cls):
        cls.packages = {rel: read_json(rel) for rel in named("package.json")}

    def test_tracked_package_json_files_are_the_root_and_its_workspaces(self):
        self.assertEqual(set(self.packages), {"package.json"} | {w + "/package.json" for w in WORKSPACES})

    def test_no_tracked_package_json_has_a_floating_spec(self):
        for rel, package in self.packages.items():
            with self.subTest(file=rel):
                self.assertEqual(floating_specs(package), [])

    def test_no_two_package_json_files_conflict(self):
        self.assertEqual(version_conflicts(self.packages), [])

    def test_shared_dependencies_have_their_pins_wherever_declared(self):
        seen = set()
        for rel, package in self.packages.items():
            for section in SECTIONS:
                for name, spec in package.get(section, {}).items():
                    if name in PINS:
                        seen.add(name)
                        with self.subTest(file=rel, name=name):
                            self.assertEqual(spec, PINS[name])
        self.assertEqual(seen, set(PINS))


class LockfileTest(unittest.TestCase):
    """Test case 7 (red until the Lockfiles workflow commits package-lock.json)."""

    def test_root_package_lock_is_the_only_lockfile(self):
        lockfiles = sorted(p for p in tracked() if posixpath.basename(p) in LOCKFILE_NAMES)
        self.assertEqual(lockfiles, ["package-lock.json"])

    def test_root_package_lock_passes_the_lockfile_check(self):
        self.assertTrue((REPO_ROOT / "package-lock.json").is_file(),
                        "no package-lock.json: the Lockfiles workflow generates and commits it")
        root = read_json("package.json")
        workspaces = {w: read_json(w + "/package.json") for w in root["workspaces"]}
        self.assertEqual(lockfile_problems(read_json("package-lock.json"), root, workspaces), [])


class FoundryConfigTest(unittest.TestCase):
    """Test case 8."""

    def test_the_four_foundry_projects_are_tracked(self):
        self.assertEqual({posixpath.dirname(p) for p in named("foundry.toml")}, FOUNDRY_PROJECTS)

    def test_each_foundry_toml_passes(self):
        for project_dir in sorted(FOUNDRY_PROJECTS):
            with self.subTest(project=project_dir):
                config = tomllib.loads(read_text(project_dir + "/foundry.toml"))
                self.assertEqual(config_problems(config, project_dir), [])


if __name__ == "__main__":
    unittest.main()
