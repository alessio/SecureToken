"""What run_suite.py prints (spec #22, `cicheck.report`).

- The verdict line: `BASELINE <job>: <VERDICT> | expected <json> | observed <json> | info <json>`.
- A GitHub annotation: `::error title=Baseline missed (<job>)::...` for MISSED, GAP_CHANGED and
  GAP_FIXED; `::warning title=Known gap #<n> (<job>)::...` for KNOWN_GAP, which lists the gap's
  failing ids or says `coarse`. MEETS has no annotation.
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
    },
    "known_gaps": {
        "e2e-js": {"issue": 31, "observed": PRECISE, "reason": "r"},
        "ports-swift": {"issue": 28, "observed": UNPARSED, "reason": "does not build"},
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
