"""npm pin checks (S1.2, #4): test cases 1 to 3, on fixtures.

1. `floating_specs`: only exact versions pass, in every checked section.
2. `version_conflicts`: one spec per dependency across package.json files.
3. `lockfile_problems`: lockfile v3, the root's workspaces, one root copy of each direct
   dependency at its spec, and a registry URL and an integrity hash for every package.
"""
import unittest

from depcheck import InputError
from depcheck.npm import floating_specs, lockfile_problems, version_conflicts
from fixture import (
    INTEGRITY, OZ, REGISTRY, WORKSPACE_DIR, good_lock, registry_entry, root_package, workspaces,
)

EXACT = ("5.0.2", "0.8.24", "1.0.0-rc.1")
FLOATING = (
    "^6.13.0", "~7.9.2", ">=1.0.0", "6.x", "6", "6.17", "*", "latest", "", "1.2.3 - 2.0.0",
    "1.2.3 || 2.0.0", "github:a/b", "git+https://x/y.git", "https://x/y.tgz", "file:../x",
    "npm:ethers@6.17.0", "workspace:*",
)


class FloatingSpecsTest(unittest.TestCase):
    def test_exact_versions_pass(self):
        for spec in EXACT:
            with self.subTest(spec=spec):
                self.assertEqual(floating_specs({"dependencies": {"x": spec}}), [])

    def test_ranges_tags_and_non_registry_specs_are_reported(self):
        for spec in FLOATING:
            with self.subTest(spec=spec):
                self.assertEqual(floating_specs({"dependencies": {"x": spec}}), ["x"])

    def test_other_inexact_forms_are_reported(self):
        # A leading v or =, build metadata, leading zeros, whitespace, malformed pre-releases,
        # and specs that are not strings.
        for spec in ("v1.2.3", "=1.2.3", "1.2.3+build.1", "01.2.3", "1.02.3", " 1.2.3", "1.2.3 ",
                     "1.2.3-", "1.2.3-rc..1", "1.2.3-01", "1.2.3.4", None, 6, ["1.2.3"]):
            with self.subTest(spec=spec):
                self.assertEqual(floating_specs({"dependencies": {"x": spec}}), ["x"])

    def test_non_ascii_digits_are_reported(self):
        # semver digits are ASCII 0-9. npm reads "1\u0660.0.0" as a dist-tag name, which floats.
        for spec in ("1\u0660.0.0", "1.2\u0663.0", "1.2.3\u0663", "1.2.3-1\u0660", "1.2.3-rc.1\u0660",
                     "\uff11.2.3"):
            with self.subTest(spec=spec):
                self.assertEqual(floating_specs({"dependencies": {"x": spec}}), ["x"])

    def test_dev_and_optional_dependencies_are_checked(self):
        package = {"dependencies": {"a": "1.0.0"}, "devDependencies": {"b": "^1.0.0"},
                   "optionalDependencies": {"c": "~1.0.0"}}
        self.assertEqual(floating_specs(package), ["b", "c"])

    def test_peer_dependencies_are_ignored(self):
        self.assertEqual(floating_specs({"peerDependencies": {"ethers": "^6.0.0"}}), [])

    def test_names_are_sorted_and_each_is_reported_once(self):
        package = {"dependencies": {"z": "^1.0.0", "a": "*"}, "devDependencies": {"z": "~1.0.0"}}
        self.assertEqual(floating_specs(package), ["a", "z"])

    def test_package_without_dependencies_passes(self):
        self.assertEqual(floating_specs({"name": "x", "private": True}), [])

    def test_section_that_is_not_an_object_is_unusable(self):
        for section in (["ethers"], "ethers", 1):
            with self.subTest(section=section):
                with self.assertRaises(InputError):
                    floating_specs({"dependencies": section})


class VersionConflictsTest(unittest.TestCase):
    def test_different_specs_in_two_files_are_reported(self):
        packages = {"a/package.json": {"dependencies": {"ethers": "6.17.0"}},
                    "b/package.json": {"dependencies": {"ethers": "6.16.0"}}}
        self.assertEqual(version_conflicts(packages), ["ethers"])

    def test_the_same_spec_everywhere_passes(self):
        packages = {"a/package.json": {"dependencies": {"ethers": "6.17.0", "solc": "0.8.24"}},
                    "b/package.json": {"dependencies": {"ethers": "6.17.0"}},
                    "c/package.json": {"devDependencies": {"solc": "0.8.24"}}}
        self.assertEqual(version_conflicts(packages), [])

    def test_sections_are_compared_together(self):
        packages = {"a/package.json": {"dependencies": {"ethers": "6.17.0"}},
                    "b/package.json": {"devDependencies": {"ethers": "6.16.0"}}}
        self.assertEqual(version_conflicts(packages), ["ethers"])

    def test_peer_dependencies_are_ignored(self):
        packages = {"a/package.json": {"dependencies": {"ethers": "6.17.0"}},
                    "b/package.json": {"peerDependencies": {"ethers": "^6.0.0"}}}
        self.assertEqual(version_conflicts(packages), [])

    def test_names_are_sorted_and_each_is_reported_once(self):
        packages = {"a/package.json": {"dependencies": {"z": "1.0.0", "a": "1.0.0"}},
                    "b/package.json": {"dependencies": {"z": "2.0.0", "a": "2.0.0"}},
                    "c/package.json": {"dependencies": {"z": "3.0.0"}}}
        self.assertEqual(version_conflicts(packages), ["a", "z"])

    def test_no_packages_pass(self):
        self.assertEqual(version_conflicts({}), [])


class LockfileProblemsTest(unittest.TestCase):
    def setUp(self):
        self.lock = good_lock()
        self.root = root_package()
        self.workspaces = workspaces()

    @property
    def entries(self):
        return self.lock["packages"]

    def problems(self):
        return lockfile_problems(self.lock, self.root, self.workspaces)

    def assert_one_problem_about(self, *words):
        problems = self.problems()
        self.assertEqual(len(problems), 1, problems)
        for word in words:
            self.assertIn(word, problems[0])

    def test_minimal_good_lockfile_passes(self):
        self.assertEqual(self.problems(), [])

    def test_lockfile_version_2_is_reported(self):
        self.lock["lockfileVersion"] = 2
        self.assert_one_problem_about("lockfileVersion")

    def test_missing_lockfile_version_is_reported(self):
        del self.lock["lockfileVersion"]
        self.assert_one_problem_about("lockfileVersion")

    def test_workspaces_that_differ_from_the_root_are_reported(self):
        self.entries[""]["workspaces"] = ["packages/other"]
        self.assert_one_problem_about("workspaces")

    def test_nested_copy_of_a_direct_dependency_is_reported(self):
        nested = f"{WORKSPACE_DIR}/node_modules/{OZ}"
        self.entries[nested] = registry_entry(OZ, "5.0.2")
        self.assert_one_problem_about(nested)

    def test_copy_nested_under_another_package_is_reported(self):
        nested = f"node_modules/ganache/node_modules/{OZ}"
        self.entries["node_modules/ganache"] = registry_entry("ganache", "7.9.2")
        self.entries[nested] = registry_entry(OZ, "5.0.1")
        self.assert_one_problem_about(nested)

    def test_nested_transitive_dependency_passes(self):
        self.entries["node_modules/ganache"] = registry_entry("ganache", "7.9.2")
        self.entries["node_modules/ganache/node_modules/ws"] = registry_entry("ws", "8.0.0")
        self.assertEqual(self.problems(), [])

    def test_root_entry_at_another_version_is_reported(self):
        self.entries["node_modules/" + OZ]["version"] = "5.0.1"
        self.assert_one_problem_about("node_modules/" + OZ, "5.0.1", "5.0.2")

    def test_direct_dependency_without_a_root_entry_is_reported(self):
        del self.entries["node_modules/" + OZ]
        self.assert_one_problem_about("node_modules/" + OZ)

    def test_workspace_dependencies_are_direct_dependencies(self):
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            with self.subTest(section=section):
                self.setUp()
                self.workspaces[WORKSPACE_DIR][section] = {"ethers": "6.17.0"}
                self.assert_one_problem_about("node_modules/ethers")
                self.entries["node_modules/ethers"] = registry_entry("ethers", "6.17.0")
                self.assertEqual(self.problems(), [])

    def test_root_dependencies_are_direct_dependencies(self):
        self.root["dependencies"]["solc"] = "0.8.24"
        self.assert_one_problem_about("node_modules/solc")

    def test_git_resolved_url_is_reported(self):
        self.entries["node_modules/" + OZ]["resolved"] = (
            "git+ssh://git@github.com/OpenZeppelin/openzeppelin-contracts.git#dbb6104")
        self.assert_one_problem_about("node_modules/" + OZ, "resolved")

    def test_resolved_url_outside_the_https_registry_is_reported(self):
        for url in ("http://registry.npmjs.org/x/-/x-1.0.0.tgz",
                    "https://registry.npmjs.org.example.com/x/-/x-1.0.0.tgz",
                    "https://registry.yarnpkg.com/x/-/x-1.0.0.tgz",
                    "file:../x-1.0.0.tgz"):
            with self.subTest(url=url):
                self.setUp()
                self.entries["node_modules/" + OZ]["resolved"] = url
                self.assert_one_problem_about("node_modules/" + OZ, "resolved")

    def test_entry_without_resolved_is_reported(self):
        del self.entries["node_modules/" + OZ]["resolved"]
        self.assert_one_problem_about("node_modules/" + OZ, "resolved")

    def test_entry_without_integrity_is_reported(self):
        for integrity in (None, ""):
            with self.subTest(integrity=integrity):
                self.setUp()
                if integrity is None:
                    del self.entries["node_modules/" + OZ]["integrity"]
                else:
                    self.entries["node_modules/" + OZ]["integrity"] = integrity
                self.assert_one_problem_about("node_modules/" + OZ, "integrity")

    def test_transitive_entries_need_a_registry_url_and_integrity_too(self):
        self.entries["node_modules/ws"] = {"version": "8.0.0", "resolved": REGISTRY + "ws/-/ws-8.0.0.tgz"}
        self.assert_one_problem_about("node_modules/ws", "integrity")

    def test_link_entries_need_no_integrity(self):
        link = self.entries["node_modules/two-factor-token-tools"]
        self.assertTrue(link["link"])
        self.assertNotIn("integrity", link)
        self.assertEqual(self.problems(), [])

    def test_link_to_a_path_that_is_not_a_workspace_is_reported(self):
        self.entries["node_modules/local"] = {"resolved": "../outside", "link": True}
        self.assert_one_problem_about("node_modules/local")

    def test_lockfile_without_packages_is_reported(self):
        del self.lock["packages"]
        self.assertNotEqual(self.problems(), [])

    def test_integrity_value_is_not_checked_for_format(self):
        # npm writes sha512 (or sha1 for very old packages); the hash itself is npm ci's to verify.
        self.entries["node_modules/" + OZ]["integrity"] = "sha1-" + INTEGRITY[7:35]
        self.assertEqual(self.problems(), [])


if __name__ == "__main__":
    unittest.main()
