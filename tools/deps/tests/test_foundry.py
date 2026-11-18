"""Foundry config checks (S1.2, #4): test case 4, on fixtures.

Each project pins solc 0.8.24 and reads OpenZeppelin only from the repository-root node_modules,
`<up>/node_modules`, where `<up>` climbs one `..` per component of the project directory.
"""
import unittest

from depcheck.foundry import SOLC_VERSION, config_problems
from fixture import foundry_config


class ConfigProblemsTest(unittest.TestCase):
    def test_solc_pin_is_0_8_24(self):
        self.assertEqual(SOLC_VERSION, "0.8.24")

    def test_good_configs_pass(self):
        for project_dir, up in (("contracts", ".."), ("enterprise", ".."), ("migration", ".."),
                                ("research/pending-enroll", "../.."), ("a/b/c", "../../..")):
            with self.subTest(project_dir=project_dir):
                self.assertEqual(config_problems(foundry_config(up), project_dir), [])

    def test_missing_solc_version_is_reported(self):
        config = foundry_config("..")
        del config["profile"]["default"]["solc_version"]
        [problem] = config_problems(config, "contracts")
        self.assertIn("solc_version", problem)

    def test_another_solc_version_is_reported(self):
        config = foundry_config("..")
        config["profile"]["default"]["solc_version"] = "0.8.25"
        [problem] = config_problems(config, "contracts")
        self.assertIn("0.8.25", problem)

    def test_remapping_into_a_package_node_modules_is_reported(self):
        config = foundry_config("..")
        config["profile"]["default"]["remappings"] = [
            "@openzeppelin/=../packages/e2e-js/node_modules/@openzeppelin/"]
        [problem] = config_problems(config, "contracts")
        self.assertIn("remappings", problem)

    def test_wrong_depth_is_reported(self):
        problems = config_problems(foundry_config(".."), "research/pending-enroll")
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("remappings", problems[0])
        self.assertIn("allow_paths", problems[1])

    def test_allow_paths_that_differ_from_the_remapping_are_reported(self):
        config = foundry_config("..")
        config["profile"]["default"]["allow_paths"] = ["../packages/e2e-js/node_modules"]
        [problem] = config_problems(config, "contracts")
        self.assertIn("allow_paths", problem)

    def test_extra_remappings_or_allow_paths_are_reported(self):
        for key, extra in (("remappings", "forge-std/=lib/forge-std/src/"), ("allow_paths", "../lib")):
            with self.subTest(key=key):
                config = foundry_config("..")
                config["profile"]["default"][key].append(extra)
                [problem] = config_problems(config, "contracts")
                self.assertIn(key, problem)

    def test_missing_profile_reports_each_setting(self):
        for config in ({}, {"profile": {}}, {"profile": {"default": {}}}):
            with self.subTest(config=config):
                self.assertEqual(len(config_problems(config, "contracts")), 3)

    def test_settings_outside_profile_default_do_not_count(self):
        config = foundry_config("..")
        default = config["profile"].pop("default")
        config["profile"]["ci"] = default
        self.assertEqual(len(config_problems(config, "contracts")), 3)

    def test_project_dir_must_be_a_normalised_relative_path(self):
        for project_dir in ("", ".", "/contracts", "contracts/", "./contracts", "a/../b", "a//b", ".."):
            with self.subTest(project_dir=project_dir):
                with self.assertRaises(ValueError):
                    config_problems(foundry_config(".."), project_dir)


if __name__ == "__main__":
    unittest.main()
