"""What run_suite.py prints (spec #22, `cicheck.report`).

- The verdict line: `BASELINE <job>: <VERDICT> | expected <json> | observed <json> | info <json>`.
- A GitHub annotation: `::error title=Baseline missed (<job>)::...` for MISSED, GAP_CHANGED and
  GAP_FIXED; `::warning title=Known gap #<n> (<job>)::...` for KNOWN_GAP, which lists what
  differs from the baseline or says `coarse` (policy rule 2, as amended by decision 3 on #37,
  #41). MEETS has no annotation.
- One Markdown line for `$GITHUB_STEP_SUMMARY`, with the job id and the verdict.
"""
import json
import unittest

from cicheck.registry import loads
from cicheck.report import annotation, summary_line, verdict_line
from cicheck.verdict import Verdict

EXPECT = {"exit": 0, "passed": 33, "failed": 0, "failing": []}
PRECISE = {"exit": 1, "passed": 31, "failed": 2,
           "failing": ["50% of transfers (succeeded)", "expired signature is rejected (succeeded)"]}
SWIFT_EXPECT = {"exit": 0, "executed": 7, "failures": 0, "unexpected": 0, "failing": []}
UNPARSED = {"exit": 1, "unparsed": True}
# The committed `mutants` expect, and a gap like #37's (#40 removed it): E1 skipped.
MUTANTS_EXPECT = {"exit": 0, "killed": ["E1", "E2", "E3", "E4", "E5"], "survived": ["E6"],
                  "skipped": []}
MUTANTS_37 = {"exit": 0, "killed": ["E2", "E3", "E4", "E5"], "survived": ["E6"], "skipped": ["E1"]}
MUTANTS_EXIT_ONLY = dict(MUTANTS_EXPECT, exit=1)
ECHIDNA_EXPECT = {"passing": ["echidna_delay_bounded", "echidna_supply_constant"],
                  "failed": ["echidna_reach_backup_veto"]}
ECHIDNA_SUPPLY_FAILED = {"passing": ["echidna_delay_bounded"],
                         "failed": ["echidna_reach_backup_veto", "echidna_supply_constant"]}
COARSE_TEXT = ("This is a coarse gap: it cannot tell one failure from another with the same exit "
               "code and counts.")

REGISTRY = loads(json.dumps({
    "version": 1,
    "jobs": {
        "e2e-js": {"parser": "e2e-result", "expect": EXPECT, "stated": "33 of 33 pass",
                   "source": "docs/secure-erc20-README.md"},
        "ports-swift": {"parser": "xctest", "expect": SWIFT_EXPECT,
                        "stated": "VectorTests and HelperTests must pass",
                        "source": "ports/swift/README.md"},
        "console": {"parser": "node-test",
                    "expect": {"exit": 0, "tests": 16, "pass": 16, "fail": 0, "cancelled": 0,
                               "skipped": 0, "todo": 0, "failing": []},
                    "stated": "16 checks", "source": "apps/console/README.md"},
        "mutants": {"parser": "mutants", "expect": MUTANTS_EXPECT,
                    "stated": "E1-E5 killed. E6 survives", "source": "docs/secure-erc20-README.md"},
        "mutants-exit": {"parser": "mutants", "expect": MUTANTS_EXPECT,
                         "stated": "E1-E5 killed. E6 survives",
                         "source": "docs/secure-erc20-README.md"},
        "echidna": {"parser": "echidna", "expect": ECHIDNA_EXPECT,
                    "stated": "All safety properties pass",
                    "source": "docs/secure-erc20-README.md"},
    },
    "known_gaps": {
        "e2e-js": {"issue": 31, "observed": PRECISE, "reason": "r"},
        "ports-swift": {"issue": 28, "observed": UNPARSED, "reason": "does not build"},
        "mutants": {"issue": 37, "observed": MUTANTS_37, "reason": "E1 is skipped"},
        "mutants-exit": {"issue": 901, "observed": MUTANTS_EXIT_ONLY, "reason": "exits 1"},
        "echidna": {"issue": 902, "observed": ECHIDNA_SUPPLY_FAILED, "reason": "supply changes"},
    },
}))


class VerdictLineTest(unittest.TestCase):
    def test_format(self):
        line = verdict_line("console", Verdict.MEETS, {"b": 1, "a": [2]}, {"a": [2], "b": 1},
                            {"suites": 0})
        self.assertEqual(line, 'BASELINE console: MEETS | expected {"a": [2], "b": 1} | '
                               'observed {"a": [2], "b": 1} | info {"suites": 0}')

    def test_observed_is_valid_json_to_copy_into_the_registry(self):
        line = verdict_line("e2e-js", Verdict.KNOWN_GAP, EXPECT, PRECISE, {})
        observed = line.split(" | observed ", 1)[1].split(" | info ", 1)[0]
        self.assertEqual(json.loads(observed), PRECISE)


class AnnotationTest(unittest.TestCase):
    def test_meets_has_no_annotation(self):
        self.assertIsNone(annotation("console", Verdict.MEETS, REGISTRY, {}))

    def test_missed_is_an_error(self):
        observed = dict(REGISTRY.jobs["console"].expect, exit=1, fail=1, failing=["x"])
        text = annotation("console", Verdict.MISSED, REGISTRY, observed)
        self.assertTrue(text.startswith("::error title=Baseline missed (console)::"), text)
        self.assertIn("16 checks", text)
        self.assertNotIn("\n", text)

    def test_known_gap_warning_names_the_issue_and_lists_the_failing_ids(self):
        text = annotation("e2e-js", Verdict.KNOWN_GAP, REGISTRY, PRECISE)
        self.assertTrue(text.startswith("::warning title=Known gap #31 (e2e-js)::"), text)
        self.assertIn("#31", text.split("::", 2)[2])
        self.assertIn("expired signature is rejected (succeeded)", text)
        self.assertIn("50%25 of transfers (succeeded)", text)  # `%` is escaped for GitHub
        self.assertNotIn("coarse", text)

    def test_coarse_known_gap_says_coarse(self):
        text = annotation("ports-swift", Verdict.KNOWN_GAP, REGISTRY, UNPARSED)
        self.assertTrue(text.startswith("::warning title=Known gap #28 (ports-swift)::"), text)
        self.assertIn("coarse", text)

    def test_gap_fixed_says_to_remove_the_gap(self):
        text = annotation("e2e-js", Verdict.GAP_FIXED, REGISTRY, EXPECT)
        self.assertTrue(text.startswith("::error title=Baseline missed (e2e-js)::"), text)
        self.assertIn("remove the gap, and close or update #31", text)

    def test_gap_changed_is_an_error_that_names_the_issue(self):
        observed = dict(PRECISE, failing=["another test (succeeded)"])
        text = annotation("e2e-js", Verdict.GAP_CHANGED, REGISTRY, observed)
        self.assertTrue(text.startswith("::error title=Baseline missed (e2e-js)::"), text)
        self.assertIn("#31", text)

    def test_newlines_and_percent_are_escaped(self):
        registry = loads(json.dumps({
            "version": 1, "known_gaps": {},
            "jobs": {"console": {"parser": "exit-only", "expect": {"exit": 0},
                                 "stated": "100% green\nalways", "source": "x.md"}}}))
        text = annotation("console", Verdict.MISSED, registry, {"exit": 1})
        self.assertNotIn("\n", text)
        self.assertIn("100%25 green%0Aalways", text)


class PreciseNightlyGapTest(unittest.TestCase):
    """#41, test case 4: a KNOWN_GAP warning lists what differs from the baseline, or says coarse.

    Names that went from no list into `failing` keep the text `Failing: a; b.`. Any other change
    reads `Differs from the baseline: E1 (expected killed, observed skipped).`, with several
    changes separated by `; ` and a name in no list read as `not listed`.
    """

    def test_a_gap_like_37_lists_the_mutant_that_differs(self):
        text = annotation("mutants", Verdict.KNOWN_GAP, REGISTRY, MUTANTS_37)
        self.assertTrue(text.startswith("::warning title=Known gap #37 (mutants)::"), text)
        self.assertIn("E1 (expected killed, observed skipped)", text)
        self.assertTrue(text.endswith("tied to #37. Differs from the baseline: "
                                      "E1 (expected killed, observed skipped)."), text)
        self.assertNotIn("coarse", text)
        self.assertNotIn("Failing", text)

    def test_an_echidna_gap_lists_the_property_that_differs(self):
        text = annotation("echidna", Verdict.KNOWN_GAP, REGISTRY, ECHIDNA_SUPPLY_FAILED)
        self.assertIn("Differs from the baseline: echidna_supply_constant (expected passing, "
                      "observed failed).", text)
        self.assertNotIn("coarse", text)

    def test_several_changes_and_a_name_in_no_list(self):
        observed = dict(MUTANTS_EXPECT, killed=["E1", "E2", "E4", "E5"], survived=["E6", "E7"])
        registry = loads(json.dumps({
            "version": 1,
            "jobs": {"mutants": {"parser": "mutants", "expect": MUTANTS_EXPECT, "stated": "s",
                                 "source": "x.md"}},
            "known_gaps": {"mutants": {"issue": 903, "observed": observed, "reason": "r"}}}))
        text = annotation("mutants", Verdict.KNOWN_GAP, registry, observed)
        self.assertTrue(text.endswith(
            "Differs from the baseline: E3 (expected killed, observed not listed); "
            "E7 (expected not listed, observed survived)."), text)
        self.assertIn("precise, 2 differing", summary_line("mutants", Verdict.KNOWN_GAP, registry))

    def test_a_name_in_two_lists_is_counted_once(self):
        # No parser prints a name in two lists, but a hand-written `expect` may (README,
        # "Precision"): E1 left killed and skipped and joined survived, which gives two changes.
        expect = dict(MUTANTS_EXPECT, skipped=["E1"])
        observed = dict(MUTANTS_EXPECT, killed=["E2", "E3", "E4", "E5"], survived=["E1", "E6"])
        registry = loads(json.dumps({
            "version": 1,
            "jobs": {"mutants": {"parser": "mutants", "expect": expect, "stated": "s",
                                 "source": "x.md"}},
            "known_gaps": {"mutants": {"issue": 904, "observed": observed, "reason": "r"}}}))
        text = annotation("mutants", Verdict.KNOWN_GAP, registry, observed)
        self.assertTrue(text.endswith(
            "Differs from the baseline: E1 (expected killed, observed survived); "
            "E1 (expected skipped, observed not listed)."), text)
        self.assertEqual(summary_line("mutants", Verdict.KNOWN_GAP, registry),
                         "- `mutants`: **KNOWN_GAP**, known gap #904 (precise, 1 differing)")

    def test_a_mutants_gap_that_differs_only_in_exit_says_coarse(self):
        text = annotation("mutants-exit", Verdict.KNOWN_GAP, REGISTRY, MUTANTS_EXIT_ONLY)
        self.assertTrue(text.startswith("::warning title=Known gap #901 (mutants-exit)::"), text)
        self.assertTrue(text.endswith(COARSE_TEXT), text)
        self.assertNotIn("Differs", text)

    def test_the_failing_and_coarse_texts_are_unchanged(self):
        text = annotation("e2e-js", Verdict.KNOWN_GAP, REGISTRY, PRECISE)
        self.assertTrue(text.endswith("tied to #31. Failing: 50%25 of transfers (succeeded); "
                                      "expired signature is rejected (succeeded)."), text)
        self.assertNotIn("Differs", text)
        text = annotation("ports-swift", Verdict.KNOWN_GAP, REGISTRY, UNPARSED)
        self.assertTrue(text.endswith("tied to #28. " + COARSE_TEXT), text)

    def test_the_summary_line_counts_what_differs(self):
        self.assertEqual(summary_line("mutants", Verdict.KNOWN_GAP, REGISTRY),
                         "- `mutants`: **KNOWN_GAP**, known gap #37 (precise, 1 differing)")
        self.assertEqual(summary_line("echidna", Verdict.KNOWN_GAP, REGISTRY),
                         "- `echidna`: **KNOWN_GAP**, known gap #902 (precise, 1 differing)")
        self.assertEqual(summary_line("mutants-exit", Verdict.KNOWN_GAP, REGISTRY),
                         "- `mutants-exit`: **KNOWN_GAP**, known gap #901 (coarse)")
        self.assertEqual(summary_line("e2e-js", Verdict.KNOWN_GAP, REGISTRY),
                         "- `e2e-js`: **KNOWN_GAP**, known gap #31 (precise, 2 failing)")
        self.assertEqual(summary_line("ports-swift", Verdict.KNOWN_GAP, REGISTRY),
                         "- `ports-swift`: **KNOWN_GAP**, known gap #28 (coarse)")

    def test_other_verdicts_of_a_precise_nightly_gap_are_unchanged(self):
        self.assertEqual(summary_line("mutants", Verdict.GAP_FIXED, REGISTRY),
                         "- `mutants`: **GAP_FIXED**, meets its baseline again: remove known "
                         "gap #37")
        self.assertEqual(summary_line("mutants", Verdict.GAP_CHANGED, REGISTRY),
                         "- `mutants`: **GAP_CHANGED**, no longer matches known gap #37")
        changed = dict(MUTANTS_37, survived=["E6", "E7"])
        text = annotation("mutants", Verdict.GAP_CHANGED, REGISTRY, changed)
        self.assertTrue(text.startswith("::error title=Baseline missed (mutants)::GAP_CHANGED"))


class SummaryLineTest(unittest.TestCase):
    def test_each_verdict_names_the_job_and_the_verdict(self):
        for job, verdict in [("console", Verdict.MEETS), ("console", Verdict.MISSED),
                             ("e2e-js", Verdict.KNOWN_GAP), ("e2e-js", Verdict.GAP_FIXED),
                             ("e2e-js", Verdict.GAP_CHANGED)]:
            with self.subTest(verdict=verdict):
                line = summary_line(job, verdict, REGISTRY)
                self.assertIn(job, line)
                self.assertIn(verdict.name, line)
                self.assertNotIn("\n", line)

    def test_a_known_gap_names_its_issue_and_precision(self):
        self.assertIn("#31", summary_line("e2e-js", Verdict.KNOWN_GAP, REGISTRY))
        self.assertIn("precise", summary_line("e2e-js", Verdict.KNOWN_GAP, REGISTRY))
        self.assertIn("coarse", summary_line("ports-swift", Verdict.KNOWN_GAP, REGISTRY))


if __name__ == "__main__":
    unittest.main()
