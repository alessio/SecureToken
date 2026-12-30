"""npm pin checks (S1.2, #4): test cases 1 to 3, on fixtures. Overrides (S1.2c, #52): its test
cases 1 to 3 and 8.

1. `floating_specs`: only exact versions pass, in every checked section.
2. `version_conflicts`: one spec per dependency across package.json files.
3. `lockfile_problems`: lockfile v3, the root's workspaces, one root copy of each direct
   dependency at its spec, and a registry URL and an integrity hash for every package. No entry
   is shrinkwrapped, bundled or has an install script (S1.5d, #51).

S1.2c:
1. `override_entries`: the sorted (parent, package, version) triples of the root's overrides.
2. `override_problems`: only the root has overrides; each is `{"<parent>": {"<package>": "<exact
   version>"}}` with bare names; and `<package>` is not a direct dependency.
3. `lockfile_problems` with overrides: every copy of the parent depends on the package, and the
   copy Node resolves from it has the override's version.
8. `unapplied_overrides`: the overrides a lockfile does not apply, which re-resolving the package
   by name can apply (Adviser decision 1 on #52).
"""
import unittest

from depcheck import InputError
from depcheck.npm import (
    floating_specs, lockfile_problems, override_entries, override_problems, unapplied_overrides, version_conflicts,
)
from fixture import (
    INTEGRITY, OVERRIDES, OZ, REGISTRY, WORKSPACE_DIR, good_lock, overridden_lock, overridden_root_package,
    registry_entry, root_package, workspaces,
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

    def test_a_flag_that_hides_a_tree_or_runs_code_is_reported(self):
        """S1.5d (#51) test 1: on any entry, at any depth, with the key and the flag."""
        nested = "node_modules/ws/node_modules/bufferutil"
        for flag in ("hasShrinkwrap", "inBundle", "hasInstallScript"):
            for key in ("node_modules/ws", nested, WORKSPACE_DIR, ""):
                with self.subTest(flag=flag, key=key):
                    self.setUp()
                    self.entries["node_modules/ws"] = registry_entry("ws", "8.0.0")
                    self.entries[nested] = registry_entry("bufferutil", "4.0.0")
                    self.entries[key][flag] = True
                    self.assert_one_problem_about(repr(key) if key == "" else key, flag)

    def test_each_flag_on_one_entry_is_reported(self):
        self.entries["node_modules/ws"] = {**registry_entry("ws", "8.0.0"), "inBundle": True, "hasInstallScript": True}
        self.assertEqual(len(self.problems()), 2)

    def test_any_value_but_false_is_reported(self):
        # npm reads the flag as a JavaScript condition, where {} and [] are true.
        for value in (1, "true", {}, [], None):
            with self.subTest(value=value):
                self.setUp()
                self.entries["node_modules/" + OZ]["hasInstallScript"] = value
                self.assert_one_problem_about("node_modules/" + OZ, "hasInstallScript")

    def test_a_false_flag_passes(self):
        for flag in ("hasShrinkwrap", "inBundle", "hasInstallScript"):
            with self.subTest(flag=flag):
                self.setUp()
                self.entries["node_modules/" + OZ][flag] = False
                self.assertEqual(self.problems(), [])

    def test_integrity_value_is_not_checked_for_format(self):
        # npm writes sha512 (or sha1 for very old packages); the hash itself is npm ci's to verify.
        self.entries["node_modules/" + OZ]["integrity"] = "sha1-" + INTEGRITY[7:35]
        self.assertEqual(self.problems(), [])



# Overrides (S1.2c, #52)

class OverrideEntriesTest(unittest.TestCase):
    """S1.2c test case 1."""

    def test_one_scoped_override(self):
        self.assertEqual(override_entries({"overrides": {"solc": {"tmp": "0.2.6"}}}), [("solc", "tmp", "0.2.6")])

    def test_no_overrides_give_an_empty_list(self):
        self.assertEqual(override_entries(root_package()), [])

    def test_two_parents_come_back_sorted(self):
        package = {"overrides": {"solc": {"tmp": "0.2.6"}, "ethers": {"ws": "8.23.0"}}}
        self.assertEqual(override_entries(package), [("ethers", "ws", "8.23.0"), ("solc", "tmp", "0.2.6")])

    def test_two_packages_under_one_parent_come_back_sorted(self):
        package = {"overrides": {"solc": {"tmp": "0.2.6", "semver": "5.7.2"}}}
        self.assertEqual(override_entries(package), [("solc", "semver", "5.7.2"), ("solc", "tmp", "0.2.6")])

    def test_scoped_names(self):
        package = {"overrides": {"@scope/parent": {"@scope/child": "1.0.0"}}}
        self.assertEqual(override_entries(package), [("@scope/parent", "@scope/child", "1.0.0")])

    def test_overrides_that_are_not_an_object_are_unusable(self):
        for overrides in ([], "tmp", 1, None):
            with self.subTest(overrides=overrides):
                with self.assertRaises(InputError):
                    override_entries({"overrides": overrides})

    def test_package_json_that_is_not_an_object_is_unusable(self):
        with self.assertRaises(InputError):
            override_entries([])

    def test_other_shapes_are_left_to_override_problems(self):
        package = {"overrides": {
            "tmp": "0.2.6",                                   # global
            ".": "1.0.0",                                     # the root itself
            "solc@0.8.24": {"tmp": "0.2.6"},                  # a parent with a selector
            "solc": {".": "0.8.24", "tmp": "^0.2.6", "os-tmpdir": {"x": "1.0.0"}, "semver": "$semver"},
            "ganache": {},                                    # empty
            "qr-creator": ["1.0.0"],                          # not an object
            "ethers": {"ws": "8.23.0"},                       # the only well-formed one
        }}
        self.assertEqual(override_entries(package), [("ethers", "ws", "8.23.0")])


class OverrideProblemsTest(unittest.TestCase):
    """S1.2c test case 2."""

    def setUp(self):
        self.root = overridden_root_package()
        self.root["overrides"]["ethers"] = {"ws": "8.23.0"}
        self.workspaces = workspaces()
        self.workspaces[WORKSPACE_DIR]["dependencies"].update({"ethers": "6.17.0", "solc": "0.8.24"})

    def problems(self):
        return override_problems(self.root, self.workspaces)

    def set_overrides(self, overrides):
        self.root["overrides"] = overrides

    def assert_one_problem_about(self, *words):
        problems = self.problems()
        self.assertEqual(len(problems), 1, problems)
        for word in words:
            self.assertIn(word, problems[0])
        return problems[0]

    def test_good_overrides_pass(self):
        self.assertEqual(self.problems(), [])

    def test_no_overrides_pass(self):
        del self.root["overrides"]
        self.assertEqual(self.problems(), [])

    def test_scoped_names_pass(self):
        self.set_overrides({"@scope/parent": {"@scope/child": "1.0.0"}})
        self.assertEqual(self.problems(), [])

    def test_root_problems_name_the_root_package_json(self):
        self.set_overrides({"tmp": "0.2.6"})
        problem = self.assert_one_problem_about("tmp")
        self.assertTrue(problem.startswith("package.json: "), problem)

    def test_a_global_override_is_reported(self):
        self.set_overrides({"tmp": "0.2.6"})
        self.assert_one_problem_about("overrides.tmp", "global")

    def test_inexact_versions_are_reported(self):
        for version in ("^0.2.6", "~0.2.6", ">=0.2.6", "latest", "$tmp", "", "npm:tmp@0.2.6", None):
            with self.subTest(version=version):
                self.set_overrides({"solc": {"tmp": version}})
                self.assert_one_problem_about("overrides.solc.tmp", repr(version))

    def test_a_dot_key_is_reported(self):
        self.set_overrides({"solc": {".": "0.8.24"}})
        self.assert_one_problem_about('overrides.solc."."')

    def test_a_dot_key_at_the_top_is_reported(self):
        self.set_overrides({".": "1.0.0"})
        self.assert_one_problem_about('overrides."."')

    def test_deeper_nesting_is_reported(self):
        self.set_overrides({"solc": {"tmp": {"os-tmpdir": "1.0.2"}}})
        self.assert_one_problem_about("overrides.solc.tmp", "nest")

    def test_an_empty_parent_is_reported(self):
        self.set_overrides({"solc": {}})
        self.assert_one_problem_about("overrides.solc", "empty")

    def test_a_parent_that_is_not_an_object_or_a_version_is_reported(self):
        for value in (["0.2.6"], 1, None):
            with self.subTest(value=value):
                self.set_overrides({"solc": value})
                self.assert_one_problem_about("overrides.solc")

    def test_a_parent_with_a_selector_is_reported(self):
        for parent in ("solc@0.8.24", "@scope/parent@1.0.0", "solc@^0.8.0"):
            with self.subTest(parent=parent):
                self.set_overrides({parent: {"tmp": "0.2.6"}})
                self.assert_one_problem_about(f'overrides."{parent}"', "selector")

    def test_a_package_with_a_selector_is_reported(self):
        self.set_overrides({"solc": {"tmp@0.0.33": "0.2.6"}})
        self.assert_one_problem_about('overrides.solc."tmp@0.0.33"', "selector")

    def test_an_override_of_a_workspace_direct_dependency_is_reported(self):
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            with self.subTest(section=section):
                self.setUp()
                self.workspaces[WORKSPACE_DIR]["dependencies"].pop("ethers")
                self.workspaces[WORKSPACE_DIR].setdefault(section, {})["ethers"] = "6.17.0"
                self.set_overrides({"solc": {"ethers": "6.17.0"}})
                self.assert_one_problem_about("overrides.solc.ethers", "direct dependency",
                                              f"{WORKSPACE_DIR}/package.json")

    def test_an_override_of_a_root_direct_dependency_is_reported(self):
        self.set_overrides({"solc": {OZ: "5.0.2"}})
        self.assert_one_problem_about(f"overrides.solc.{OZ}", "direct dependency", "package.json")

    def test_overrides_in_a_workspace_are_reported(self):
        for overrides in (OVERRIDES, {}):
            with self.subTest(overrides=overrides):
                self.setUp()
                self.workspaces[WORKSPACE_DIR]["overrides"] = overrides
                problem = self.assert_one_problem_about("overrides", "ignore")
                self.assertTrue(problem.startswith(f"{WORKSPACE_DIR}/package.json: "), problem)

    def test_each_problem_is_reported(self):
        self.set_overrides({"tmp": "0.2.6", "solc": {"tmp": "^0.2.6", ".": "0.8.24"}, "ganache": {}})
        self.workspaces[WORKSPACE_DIR]["overrides"] = OVERRIDES
        self.assertEqual(len(self.problems()), 5, self.problems())

    def test_root_overrides_that_are_not_an_object_are_unusable(self):
        for overrides in ([], "tmp", None):
            with self.subTest(overrides=overrides):
                self.set_overrides(overrides)
                with self.assertRaises(InputError):
                    self.problems()


class LockfileOverridesTest(unittest.TestCase):
    """S1.2c test case 3: `lockfile_problems` with `{"solc": {"tmp": "0.2.6"}}`."""

    def setUp(self):
        self.lock = overridden_lock()
        self.root = overridden_root_package()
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
        return problems[0]

    def test_an_applied_override_passes(self):
        self.assertEqual(self.problems(), [])

    def test_an_override_that_was_not_applied_is_reported(self):
        self.entries["node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        problem = self.assert_one_problem_about("node_modules/tmp", "0.0.33", "0.2.6")
        self.assertTrue(problem.startswith("node_modules/tmp: "), problem)

    def test_a_nested_copy_is_what_node_resolves(self):
        nested = "node_modules/solc/node_modules/tmp"
        self.entries[nested] = registry_entry("tmp", "0.0.33")
        problem = self.assert_one_problem_about(nested, "0.0.33", "0.2.6")
        self.assertTrue(problem.startswith(nested + ": "), problem)

    def test_a_nested_copy_at_the_override_passes(self):
        self.entries["node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        self.entries["node_modules/solc/node_modules/tmp"] = registry_entry("tmp", "0.2.6")
        self.assertEqual(self.problems(), [])

    def test_no_copy_of_the_parent_is_reported(self):
        del self.entries["node_modules/solc"]
        self.assert_one_problem_about("node_modules/solc", "tmp")

    def test_a_parent_that_does_not_depend_on_the_package_is_reported(self):
        self.entries["node_modules/solc"]["dependencies"] = {"semver": "5.7.2"}
        problem = self.assert_one_problem_about("node_modules/solc", "tmp")
        self.assertTrue(problem.startswith("node_modules/solc: "), problem)

    def test_a_parent_without_dependencies_is_reported(self):
        del self.entries["node_modules/solc"]["dependencies"]
        self.assert_one_problem_about("node_modules/solc", "tmp")

    def test_optional_dependencies_count(self):
        solc = self.entries["node_modules/solc"]
        solc["optionalDependencies"] = solc.pop("dependencies")
        self.assertEqual(self.problems(), [])

    def test_no_copy_of_the_package_is_reported(self):
        del self.entries["node_modules/tmp"]
        self.assert_one_problem_about("node_modules/solc", "tmp", "0.2.6")

    def test_every_copy_of_the_parent_is_checked(self):
        # A second solc under another package resolves its own nested tmp first.
        self.entries["node_modules/x"] = registry_entry("x", "1.0.0")
        self.entries["node_modules/x/node_modules/solc"] = dict(self.entries["node_modules/solc"])
        self.entries["node_modules/x/node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        self.assert_one_problem_about("node_modules/x/node_modules/tmp", "node_modules/x/node_modules/solc")

    def test_resolution_walks_up_each_enclosing_node_modules(self):
        # node_modules/x/node_modules/solc has no tmp of its own, nor does x, so it resolves the root's.
        self.entries["node_modules/x"] = registry_entry("x", "1.0.0")
        self.entries["node_modules/x/node_modules/solc"] = dict(self.entries["node_modules/solc"])
        self.assertEqual(self.problems(), [])
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(len(self.problems()), 2, self.problems())  # one for each copy of solc

    def test_scoped_parent_and_package(self):
        self.root["overrides"] = {"@scope/parent": {"@scope/child": "1.0.0"}}
        parent = registry_entry("@scope/parent", "2.0.0")
        parent["dependencies"] = {"@scope/child": "0.9.0"}
        self.entries["node_modules/@scope/parent"] = parent
        self.entries["node_modules/@scope/child"] = registry_entry("@scope/child", "1.0.0")
        self.assertEqual(self.problems(), [])
        self.entries["node_modules/@scope/child"]["version"] = "0.9.0"
        self.assert_one_problem_about("node_modules/@scope/child", "0.9.0", "1.0.0")

    def test_malformed_overrides_are_left_to_override_problems(self):
        self.root["overrides"] = {"tmp": "0.2.6", "solc": {"tmp": "^0.2.6"}}
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.problems(), [])

    def test_no_overrides_need_no_parent(self):
        del self.root["overrides"]
        del self.entries["node_modules/solc"]
        self.assertEqual(self.problems(), [])


class UnappliedOverridesTest(unittest.TestCase):
    """S1.2c test case 8: `unapplied_overrides` with `{"solc": {"tmp": "0.2.6"}}` unless stated."""

    TMP = ("solc", "tmp", "0.2.6")
    WS = ("ethers", "ws", "8.23.0")

    def setUp(self):
        self.lock = overridden_lock()
        self.root = overridden_root_package()

    @property
    def entries(self):
        return self.lock["packages"]

    def unapplied(self):
        return unapplied_overrides(self.lock, self.root)

    def add_ethers(self, ws_version):
        """Both overrides: ethers depends on ws at exactly 8.21.0, and node_modules/ws is `ws_version`."""
        self.root["overrides"]["ethers"] = {"ws": "8.23.0"}
        ethers = registry_entry("ethers", "6.17.0")
        ethers["dependencies"] = {"ws": "8.21.0"}
        self.entries["node_modules/ethers"] = ethers
        self.entries["node_modules/ws"] = registry_entry("ws", ws_version)

    def test_an_applied_override_is_not_listed(self):
        self.assertEqual(self.unapplied(), [])

    def test_no_overrides_list_nothing(self):
        del self.root["overrides"]
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [])

    def test_an_override_that_was_not_applied_is_listed(self):
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_a_nested_copy_that_shadows_the_root_copy_is_listed(self):
        self.entries["node_modules/solc/node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_a_parent_that_resolves_no_copy_is_listed(self):
        del self.entries["node_modules/tmp"]
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_no_copy_of_the_parent_is_not_listed(self):
        # Re-resolving tmp cannot apply it; lockfile_problems reports it instead.
        del self.entries["node_modules/solc"]
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [])

    def test_a_parent_that_does_not_depend_on_the_package_is_not_listed(self):
        self.entries["node_modules/solc"]["dependencies"] = {"semver": "5.7.2"}
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [])

    def test_optional_dependencies_count(self):
        solc = self.entries["node_modules/solc"]
        solc["optionalDependencies"] = solc.pop("dependencies")
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_one_unapplied_copy_of_the_parent_is_enough(self):
        self.entries["node_modules/x"] = registry_entry("x", "1.0.0")
        self.entries["node_modules/x/node_modules/solc"] = dict(self.entries["node_modules/solc"])
        self.entries["node_modules/x/node_modules/tmp"] = registry_entry("tmp", "0.0.33")
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_only_the_unapplied_one_of_two_overrides_is_listed(self):
        self.add_ethers("8.23.0")
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [self.TMP])

    def test_two_unapplied_overrides_come_back_sorted(self):
        self.add_ethers("8.21.0")
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [self.WS, self.TMP])

    def test_malformed_overrides_are_left_to_override_problems(self):
        self.root["overrides"] = {"tmp": "0.2.6", "solc": {"tmp": "^0.2.6"}}
        self.entries["node_modules/tmp"]["version"] = "0.0.33"
        self.assertEqual(self.unapplied(), [])

    def test_unusable_input_raises_as_lockfile_problems_does(self):
        for lock, overrides in (([], OVERRIDES), (overridden_lock(), [])):
            with self.subTest(lock=type(lock).__name__, overrides=overrides):
                self.root["overrides"] = overrides
                with self.assertRaises(InputError):
                    unapplied_overrides(lock, self.root)
                with self.assertRaises(InputError):
                    lockfile_problems(lock, self.root, workspaces())


if __name__ == "__main__":
    unittest.main()
