"""The committed tree pins its JS and Solidity dependencies (S1.2, #4): test cases 5 to 8.

5. The root package.json, .npmrc and .nvmrc are as the spec defines them.
6. No tracked package.json floats or conflicts, and the shared dependencies have one pin each.
7. The root package-lock.json is the only lockfile, and it passes `lockfile_problems`.
8. The four Foundry projects pass `config_problems`.

Test case 7 stays red until the Lockfiles workflow commits package-lock.json.

Overrides (S1.2c, #52), test case 5: the root package.json has exactly the two overrides, the
README's "Overrides" table lists exactly them, and the committed lockfile resolves solc's tmp to
0.2.7 and ethers' ws to 8.23.4 (#183). The lockfile part stays red until the Lockfiles workflow commits it.
"""
import json
import posixpath
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

from depcheck.foundry import config_problems
from depcheck.npm import floating_specs, lockfile_problems, override_entries, override_problems, version_conflicts

REPO_ROOT = Path(__file__).resolve().parents[3]

WORKSPACES = ["packages/authenticator-core", "packages/e2e-js", "apps/console", "research/pending-enroll",
              "apps/mobile-poc", "packages/fuzz-scenarios"]
ROOT_PACKAGE = {
    "name": "securetoken",
    "private": True,
    "description": "npm workspaces: every JS package, plus the Solidity dependencies of the Foundry "
                   "projects. package-lock.json pins every version.",
    "workspaces": WORKSPACES,
    "dependencies": {"@openzeppelin/contracts": "5.0.2"},
    "overrides": {"ethers": {"ws": "8.23.4"}, "solc": {"tmp": "0.2.7"}},
}
OVERRIDES = [("ethers", "ws", "8.23.4"), ("solc", "tmp", "0.2.7")]
README = "tools/deps/README.md"
OVERRIDES_HEADING = "## Overrides"
OVERRIDES_COLUMNS = ["Parent", "Package", "Version", "Fixes", "Why not move the parent", "Remove when"]
NPMRC = ["save-exact=true", "install-strategy=hoisted"]
NODE_MAJOR = 22
PINS = {"ethers": "6.18.0", "solc": "0.8.24", "@openzeppelin/contracts": "5.0.2"}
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


def overrides_table(text):
    """The header and the rows of the first table in the README section `OVERRIDES_HEADING`, each a
    list of cells with surrounding whitespace and backticks removed."""
    lines = text.splitlines()
    if lines.count(OVERRIDES_HEADING) != 1:
        raise AssertionError(f"{README} needs exactly one {OVERRIDES_HEADING!r} heading")
    section = []
    for line in lines[lines.index(OVERRIDES_HEADING) + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    table = []
    for line in section:
        if line.startswith("|"):
            table.append(line)
        elif table:
            break  # the end of the first table
    if len(table) < 2:
        raise AssertionError(f"no table under {OVERRIDES_HEADING!r} in {README}")
    cells = [[c.strip().strip("`") for c in row.strip().strip("|").split("|")] for row in table]
    return cells[0], cells[2:]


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


class GanacheIsGoneTest(unittest.TestCase):
    """S1.5d (#51) test 2: anvil, through tools/test-chain, replaced ganache."""

    LOADS = re.compile(r"""(?:\brequire\s*\(|\bimport\s*\(|\bimport\b|\bfrom\b)\s*['"`]ganache(?:/[^'"`]*)?['"`]""")

    def test_no_package_json_names_it(self):
        for rel in named("package.json"):
            with self.subTest(file=rel):
                self.assertNotIn("ganache", read_text(rel))

    def test_the_lockfile_has_no_entry_at_any_depth(self):
        keys = [k for k in read_json("package-lock.json")["packages"] if "ganache" in k.split("/")]
        self.assertEqual(keys, [])

    def test_no_js_file_loads_it(self):
        loaders = [p for p in tracked() if p.endswith((".js", ".mjs", ".cjs")) and self.LOADS.search(read_text(p))]
        self.assertEqual(loaders, [])

    def test_the_pattern_finds_each_way_to_load_it(self):
        for line in ("const g = require('ganache');", 'import g from "ganache";', "import 'ganache';",
                     "await import('ganache')", "require('ganache/dist/node/core.js')"):
            with self.subTest(line=line):
                self.assertRegex(line, self.LOADS)
        self.assertNotRegex("// as ganache's 'evm_mine' did", self.LOADS)


class OverridesTest(unittest.TestCase):
    """S1.2c test case 5 (the lockfile part is red until the Lockfiles workflow commits it)."""

    @classmethod
    def setUpClass(cls):
        cls.root = read_json("package.json")
        cls.workspaces = {w: read_json(w + "/package.json") for w in cls.root["workspaces"]}

    def test_root_has_exactly_the_two_overrides(self):
        self.assertEqual(override_entries(self.root), OVERRIDES)

    def test_overrides_follow_the_rule(self):
        self.assertEqual(override_problems(self.root, self.workspaces), [])

    def test_readme_table_lists_exactly_the_root_overrides(self):
        header, rows = overrides_table(read_text(README))
        self.assertEqual(header, OVERRIDES_COLUMNS)
        self.assertEqual(sorted(tuple(row[:3]) for row in rows), override_entries(self.root))

    def test_each_readme_row_gives_advisories_issue_reason_and_removal(self):
        _, rows = overrides_table(read_text(README))
        for row in rows:
            with self.subTest(row=row[:3]):
                self.assertEqual(len(row), len(OVERRIDES_COLUMNS), row)
                self.assertTrue(all(row), f"every cell is filled: {row}")
                self.assertRegex(row[3], r"GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}", "the advisories it fixes")
                self.assertRegex(row[3], r"#\d+", "the issue")

    def test_tmp_row_names_every_tmp_advisory(self):
        """S1.2d (#56) test 2: alerts 9, 15 and 18."""
        _, rows = overrides_table(read_text(README))
        (row,) = [r for r in rows if tuple(r[:2]) == ("solc", "tmp")]
        for ghsa in ("GHSA-52f5-9888-hmc6", "GHSA-ph9p-34f9-6g65", "GHSA-7c78-jf6q-g5cm"):
            with self.subTest(ghsa=ghsa):
                self.assertIn(ghsa, row[3])

    def test_committed_lockfile_resolves_the_overrides(self):
        packages = read_json("package-lock.json")["packages"]
        for parent, package, version in OVERRIDES:
            with self.subTest(parent=parent, package=package):
                copies = sorted(k for k in packages if k == f"node_modules/{parent}"
                                or k.endswith(f"/node_modules/{parent}"))
                self.assertEqual(copies, [f"node_modules/{parent}"], "one copy, at the root")
                entry = packages[f"node_modules/{parent}"]
                depends = {**entry.get("dependencies", {}), **entry.get("optionalDependencies", {})}
                self.assertIn(package, depends, f"{parent} depends on {package}")
                # Node looks in the parent's own node_modules first, then in the root's.
                nested = f"node_modules/{parent}/node_modules/{package}"
                resolved = nested if nested in packages else f"node_modules/{package}"
                self.assertIn(resolved, packages)
                self.assertEqual(packages[resolved]["version"], version, resolved)

    def test_committed_lockfile_has_one_copy_of_each_overridden_package(self):
        """#183: when ethers moved, npm first left a copy of ethers and ws in each workspace."""
        packages = read_json("package-lock.json")["packages"]
        for _, package, _ in OVERRIDES:
            with self.subTest(package=package):
                copies = [k for k in packages if k.endswith(f"node_modules/{package}")]
                self.assertEqual(copies, [f"node_modules/{package}"])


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
