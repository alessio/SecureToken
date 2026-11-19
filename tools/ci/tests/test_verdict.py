"""The verdict (spec #22, "Verdict"): `judge(job, compared, registry)` compares exactly.

| Registry | Observed                                        | Verdict     |
|----------|-------------------------------------------------|-------------|
| no gap   | equals `expect`                                 | MEETS       |
| no gap   | anything else                                   | MISSED      |
| gap      | equals the gap's `observed`                     | KNOWN_GAP   |
| gap      | equals `expect`                                 | GAP_FIXED   |
| gap      | anything else, including other failing ids      | GAP_CHANGED |
"""
import copy
import json
import unittest

from cicheck.registry import loads
from cicheck.verdict import UnknownJobError, Verdict, judge

EXPECT = {"exit": 0, "passed": 33, "failed": 0, "failing": []}
GAP = {"exit": 1, "passed": 32, "failed": 1,
       "failing": ["a signature from a different key is rejected (succeeded)"]}


def registry(with_gap):
    data = {"version": 1,
            "jobs": {
                "e2e-js": {"parser": "e2e-result", "expect": EXPECT, "stated": "33 of 33 pass",
                           "source": "docs/secure-erc20-README.md"},
                "fuzz-31": {"parser": "fuzz-json", "expect": {"exit": 0, "ok": True, "seed": 31},
                            "stated": "Seeds 31-33 pass", "source": "docs/secure-erc20-README.md"}},
            "known_gaps": {}}
    if with_gap:
        data["known_gaps"]["e2e-js"] = {"issue": 31, "observed": GAP, "reason": "r"}
    return loads(json.dumps(data))


def changed(base, **fields):
    result = copy.deepcopy(base)
    result.update(fields)
    return result


class NoGapTest(unittest.TestCase):
    def setUp(self):
        self.registry = registry(with_gap=False)

    def test_equal_to_expect_meets(self):
        self.assertIs(judge("e2e-js", copy.deepcopy(EXPECT), self.registry), Verdict.MEETS)

    def test_one_test_fewer_with_the_same_exit_code_misses(self):
        self.assertIs(judge("e2e-js", changed(EXPECT, passed=32), self.registry), Verdict.MISSED)

    def test_equal_except_exit_misses(self):
        self.assertIs(judge("e2e-js", changed(EXPECT, exit=1), self.registry), Verdict.MISSED)

    def test_unparsed_misses(self):
        self.assertIs(judge("e2e-js", {"exit": 0, "unparsed": True}, self.registry),
                      Verdict.MISSED)

    def test_comparison_is_type_exact(self):
        # 1 == True in Python; the verdict must not treat them as equal.
        self.assertIs(judge("fuzz-31", {"exit": 0, "ok": 1, "seed": 31}, self.registry),
                      Verdict.MISSED)
        self.assertIs(judge("fuzz-31", {"exit": 0, "ok": True, "seed": 31.0}, self.registry),
                      Verdict.MISSED)
        self.assertIs(judge("fuzz-31", {"exit": 0, "ok": True, "seed": 31}, self.registry),
                      Verdict.MEETS)


class GapTest(unittest.TestCase):
    def setUp(self):
        self.registry = registry(with_gap=True)

    def test_equal_to_the_gap_is_a_known_gap(self):
        self.assertIs(judge("e2e-js", copy.deepcopy(GAP), self.registry), Verdict.KNOWN_GAP)

    def test_equal_to_expect_is_gap_fixed(self):
        self.assertIs(judge("e2e-js", copy.deepcopy(EXPECT), self.registry), Verdict.GAP_FIXED)

    def test_different_from_both_is_gap_changed(self):
        for compared in [changed(GAP, passed=31, failed=2),
                         changed(GAP, exit=2),
                         {"exit": 1, "unparsed": True}]:
            with self.subTest(compared=compared):
                self.assertIs(judge("e2e-js", compared, self.registry), Verdict.GAP_CHANGED)

    def test_same_counts_but_other_failing_tests_is_gap_changed(self):
        compared = changed(GAP, failing=["expired signature is rejected (succeeded)"])
        self.assertIs(judge("e2e-js", compared, self.registry), Verdict.GAP_CHANGED)

    def test_one_more_or_one_fewer_failing_id_is_gap_changed(self):
        # A list matches only at its full length: a registered prefix is not a match.
        for failing in [GAP["failing"] + ["zzz extra failure"], []]:
            with self.subTest(failing=failing):
                compared = changed(GAP, failing=failing)
                self.assertIs(judge("e2e-js", compared, self.registry), Verdict.GAP_CHANGED)
        no_gap = registry(with_gap=False)
        self.assertIs(judge("e2e-js", changed(EXPECT, failing=["x"]), no_gap), Verdict.MISSED)


class VerdictTest(unittest.TestCase):
    def test_the_five_verdicts(self):
        self.assertEqual([v.name for v in Verdict],
                         ["MEETS", "KNOWN_GAP", "MISSED", "GAP_CHANGED", "GAP_FIXED"])

    def test_only_meets_and_known_gap_pass(self):
        self.assertEqual({v for v in Verdict if v.passes}, {Verdict.MEETS, Verdict.KNOWN_GAP})

    def test_an_unknown_job_is_an_error(self):
        with self.assertRaises(UnknownJobError):
            judge("e2e-ts", copy.deepcopy(EXPECT), registry(with_gap=False))


if __name__ == "__main__":
    unittest.main()
