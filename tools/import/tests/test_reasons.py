"""The change-reason rule for manifest entries whose target differs from its source (S1.1b, #19).

A reason starts with `Path fix:` (S1.1 only; `.toml`, `.md` and `.sh` files only) or with a spec
tag `S<id> (#<issue>): ` (any file type). A file changed by several specs keeps every reason,
oldest first, joined by ` | `. S1.2 (#4) adds two checks: `Path fix:` only as reason 1, and
each spec id in one reason only.
"""
import unittest

from importcheck.reasons import change_reason_problems, split_reasons

S11B = "S1.1b (#19): the suite compiles the canonical token"


class PathFixTest(unittest.TestCase):
    def test_path_fix_passes_on_configs_docs_and_run_scripts(self):
        for target in ("contracts/foundry.toml", "ports/rust/README.md", "ports/kotlin/run-tests.sh"):
            with self.subTest(target=target):
                self.assertEqual(change_reason_problems(target, "Path fix: remapping"), [])

    def test_path_fix_fails_on_other_file_types(self):
        for target in ("packages/e2e-js/test_v5.js", "apps/console/src/build-abi.mjs",
                       "contracts/src/TwoFactorToken.sol", "packages/authenticator-core/vectors/vectors.json",
                       "contracts/run_mutants.py", "ports/rust/Cargo.lock", "Makefile"):
            with self.subTest(target=target):
                self.assertNotEqual(change_reason_problems(target, "Path fix: remapping"), [])


class SpecTagTest(unittest.TestCase):
    def test_spec_tag_passes_on_any_file_type(self):
        for target in ("packages/e2e-js/test_v5.js", "apps/console/test/sync.test.mjs",
                       "contracts/src/TwoFactorToken.sol", "ports/rust/src/lib.rs",
                       "ports/swift/Tests/TwoFactorAuthenticatorTests/VectorTests.swift",
                       "ports/kotlin/src/test/kotlin/com/twofa/authenticator/VectorCheck.kt",
                       "contracts/run_mutants.py", "packages/authenticator-core/vectors/vectors.json",
                       "ports/rust/README.md", "contracts/foundry.toml", "Makefile"):
            with self.subTest(target=target):
                self.assertEqual(change_reason_problems(target, S11B), [])

    def test_other_spec_ids_pass(self):
        for reason in ("S1.2 (#4): pin dependencies", "S2.2 (#7): record the authenticator kind",
                       "S10.12c (#123): later spec"):
            with self.subTest(reason=reason):
                self.assertEqual(change_reason_problems("contracts/src/TwoFactorToken.sol", reason), [])

    def test_malformed_spec_tags_fail(self):
        for reason in ("S1.1b(#19): no space", "S1.1b (#19) missing colon", "S1.1b (19): no hash",
                       "s1.1b (#19): lower case", "S1.1b (#19):no space after colon",
                       "S (#19): no id", "S1.1b (#): no issue", "S1.1B (#19): upper-case suffix",
                       " S1.1b (#19): leading space", "1.1b (#19): no S",
                       "S1. (#19): trailing dot", "S1..1b (#19): empty group"):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems("packages/e2e-js/test_v5.js", reason), [])


class NeitherPrefixTest(unittest.TestCase):
    def test_reason_with_neither_prefix_fails(self):
        for target in ("ports/rust/README.md", "packages/e2e-js/test_v5.js"):
            with self.subTest(target=target):
                self.assertNotEqual(change_reason_problems(target, "tidy the comments"), [])

    def test_empty_reason_fails(self):
        for reason in ("", "   ", None):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems("ports/rust/README.md", reason), [])

    def test_prefix_without_description_fails(self):
        for reason in ("Path fix:", "Path fix:   ", "S1.1b (#19): ", "S1.1b (#19):    "):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems("ports/rust/README.md", reason), [])


class MultipleReasonsTest(unittest.TestCase):
    def test_path_fix_then_spec_tag_passes_on_md(self):
        reason = "Path fix: the Rust port link points at ../../ports/rust | " + S11B
        self.assertEqual(change_reason_problems("packages/authenticator-core/README.md", reason), [])

    def test_path_fix_then_untagged_reason_fails(self):
        reason = "Path fix: the Rust port link points at ../../ports/rust | tidy"
        self.assertNotEqual(change_reason_problems("packages/authenticator-core/README.md", reason), [])

    def test_path_fix_on_js_fails_even_with_a_spec_tag(self):
        reason = "Path fix: contract path | " + S11B
        self.assertNotEqual(change_reason_problems("packages/e2e-js/test_v5.js", reason), [])

    def test_several_spec_tags_pass(self):
        reason = S11B + " | S1.2 (#4): import callback reads the workspace node_modules"
        self.assertEqual(change_reason_problems("packages/e2e-js/test_v5.js", reason), [])

    def test_empty_part_fails(self):
        for reason in (S11B + " | ", " | " + S11B, S11B + " |  | S1.2 (#4): pin"):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems("packages/e2e-js/test_v5.js", reason), [])

    def test_each_bad_part_is_reported(self):
        problems = change_reason_problems("packages/e2e-js/test_v5.js",
                                          "Path fix: x | " + S11B + " | tidy")
        self.assertEqual(len(problems), 2)
        self.assertIn("1", problems[0])
        self.assertIn("3", problems[1])


class ReasonOrderTest(unittest.TestCase):
    """S1.2 (#4), test case 10: `Path fix:` only as reason 1, and each spec id in one reason only."""

    def test_path_fix_then_a_later_spec_passes_on_md(self):
        self.assertEqual(change_reason_problems("docs/x.md", "Path fix: a | S1.2 (#4): b"), [])

    def test_two_specs_oldest_first_pass(self):
        self.assertEqual(change_reason_problems("packages/e2e-js/test_v5.js",
                                                "S1.1b (#19): a | S1.2 (#4): b"), [])

    def test_path_fix_after_a_spec_tag_fails(self):
        [problem] = change_reason_problems("docs/x.md", "S1.1b (#19): a | Path fix: b")
        self.assertIn("reason 2", problem)
        self.assertIn("Path fix:", problem)

    def test_the_same_spec_in_two_reasons_fails(self):
        [problem] = change_reason_problems("packages/e2e-js/test_v5.js", "S1.2 (#4): a | S1.2 (#4): b")
        self.assertIn("reason 2", problem)
        self.assertIn("S1.2", problem)

    def test_path_fix_twice_fails(self):
        [problem] = change_reason_problems("docs/x.md", "Path fix: a | Path fix: b")
        self.assertIn("reason 2", problem)

    def test_a_repeated_spec_is_reported_wherever_it_repeats(self):
        problems = change_reason_problems("packages/e2e-js/test_v5.js",
                                          "S1.2 (#4): a | S1.1b (#19): b | S1.2 (#4): c")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("reason 3", problems[0])

    def test_the_same_spec_id_with_another_issue_number_fails(self):
        self.assertNotEqual(change_reason_problems("packages/e2e-js/test_v5.js",
                                                   "S1.2 (#4): a | S1.2 (#5): b"), [])

    def test_ids_that_share_a_prefix_are_different_specs(self):
        for reason in ("S1.2 (#4): a | S1.2b (#21): b", "S1.1 (#3): a | S1.1b (#19): b",
                       "S1.2 (#4): a | S11.2 (#40): b"):
            with self.subTest(reason=reason):
                self.assertEqual(change_reason_problems("packages/e2e-js/test_v5.js", reason), [])


class DeploymentTagTest(unittest.TestCase):
    """D1.4b (#87), test case 1: a spec tag is `S<id>` (plan 0001) or `D<id>` (plan 0002)."""
    SOL = "contracts/src/TwoFactorToken.sol"

    def test_valid_tags(self):
        for reason in ("D1.4b (#87): x", "D1.4 (#68): x", "S1.1b (#19): x", "S1.2 (#4): a | D1.4b (#87): b"):
            with self.subTest(reason=reason):
                self.assertEqual(change_reason_problems(self.SOL, reason), [])

    def test_invalid_tags(self):
        for reason in ("D (#68): x", "X1.4 (#68): x", "d1.4 (#68): x", "D1.4B (#68): x"):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems(self.SOL, reason), [])

    def test_a_repeated_d_spec_is_reported(self):
        [problem] = change_reason_problems(self.SOL, "D1.4b (#87): a | D1.4b (#87): b")
        self.assertIn("repeats spec", problem)
        self.assertIn("D1.4b", problem)


class PocTagTest(unittest.TestCase):
    """P3.0 (#122), test case 3: a spec tag may also be `P<plan>.<id>` (plan 0003 on)."""
    TARGET = "apps/console/test/helpers.mjs"

    def test_valid_tags(self):
        for reason in ("P3.0 (#1): x", "P3.A1 (#1): x", "P3.C2b (#1): x", "S1.2 (#4): a | P3.A1 (#1): b"):
            with self.subTest(reason=reason):
                self.assertEqual(change_reason_problems(self.TARGET, reason), [])

    def test_invalid_tags(self):
        for reason in ("P3 (#1): x", "P3.a1 (#1): x", "P3.A (#1): x", "p3.A1 (#1): x", "P3.AB1 (#1): x"):
            with self.subTest(reason=reason):
                self.assertNotEqual(change_reason_problems(self.TARGET, reason), [])

    def test_a_repeated_p_spec_is_reported(self):
        [problem] = change_reason_problems(self.TARGET, "P3.A1 (#1): a | P3.A1 (#1): b")
        self.assertIn("repeats spec", problem)
        self.assertIn("P3.A1", problem)


class SplitReasonsTest(unittest.TestCase):
    def test_single_reason(self):
        self.assertEqual(split_reasons(S11B), [S11B])

    def test_reasons_keep_their_order(self):
        self.assertEqual(split_reasons("Path fix: a | " + S11B), ["Path fix: a", S11B])


if __name__ == "__main__":
    unittest.main()
