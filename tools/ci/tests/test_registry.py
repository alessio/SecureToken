"""The baseline registry, tools/ci/baselines.json (spec #22, "Registry").

`load(path)` returns a Registry, or raises RegistryError on any schema problem: run_suite.py and
audit_gaps.py then exit 2. A job holds its parser, its stated baseline (`expect`), the claim and
the file that states it. A known gap holds the open `type:bug` issue, the exact `observed` result
and the reason.

Policy rule 2, as amended by decision 3 on #37 (#41): `item_changes(job, observed)` lists each
test, property or mutant whose list of names differs between the job's `expect` and `observed`,
and `is_coarse(job, observed)` is true when there is none: when `observed` is unparsed, or its
parser names nothing, or only a count or the exit code is off.

S1.3b (#23) adds the nightly parsers: `echidna`, whose `compared` has no `exit`, so neither has its
`expect`, and `mutants`. Both are contract parsers, so an unparsed gap on either is rejected.
"""
import copy
import json
import os
import tempfile
import unittest

from cicheck.registry import (
    CONTRACT_PARSERS, Gap, Job, Registry, RegistryError, is_coarse, item_changes, load, loads)

FORGE_EXPECT = {"exit": 0, "passed": 42, "failed": 0, "skipped": 0, "invariant_runs": [256],
                "failing": []}
E2E_EXPECT = {"exit": 0, "passed": 33, "failed": 0, "failing": []}
SWIFT_EXPECT = {"exit": 0, "executed": 7, "failures": 0, "unexpected": 0, "failing": []}


def base():
    """A small valid registry: a forge job, a precise-capable job, a fuzz job and the Swift job."""
    return {
        "version": 1,
        "jobs": {
            "contracts": {"parser": "forge", "expect": copy.deepcopy(FORGE_EXPECT),
                          "stated": "42 of 42 pass", "source": "docs/secure-erc20-README.md"},
            "e2e-js": {"parser": "e2e-result", "expect": copy.deepcopy(E2E_EXPECT),
                       "stated": "33 of 33 pass", "source": "docs/secure-erc20-README.md",
                       "note": "canonical token"},
            "fuzz-31": {"parser": "fuzz-json", "expect": {"exit": 0, "ok": True, "seed": 31},
                        "stated": "Seeds 31-33 pass", "source": "docs/secure-erc20-README.md"},
            "ports-swift": {"parser": "xctest", "expect": copy.deepcopy(SWIFT_EXPECT),
                            "stated": "VectorTests and HelperTests must pass",
                            "source": "ports/swift/README.md"},
        },
        "known_gaps": {},
    }


def precise_gap(issue=31):
    return {"issue": issue, "reason": "the canonical token reverts with a different error",
            "observed": {"exit": 1, "passed": 32, "failed": 1,
                         "failing": ["a signature from a different key is rejected (succeeded)"]}}


def coarse_gap(issue=32):
    return {"issue": issue, "reason": "the port does not build (#28)",
            "observed": {"exit": 1, "unparsed": True}}


class LoadTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)

    def write(self, data):
        path = os.path.join(self._dir.name, "baselines.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_a_valid_registry_loads(self):
        registry = load(self.write(base()))
        self.assertIsInstance(registry, Registry)
        self.assertEqual(sorted(registry.jobs), ["contracts", "e2e-js", "fuzz-31", "ports-swift"])
        job = registry.jobs["e2e-js"]
        self.assertIsInstance(job, Job)
        self.assertEqual((job.parser, job.expect, job.stated, job.source, job.note),
                         ("e2e-result", E2E_EXPECT, "33 of 33 pass",
                          "docs/secure-erc20-README.md", "canonical token"))
        self.assertIsNone(registry.jobs["contracts"].note)
        self.assertEqual(dict(registry.known_gaps), {})

    def test_gaps_load_and_may_share_an_issue(self):
        data = base()
        data["known_gaps"] = {"e2e-js": precise_gap(31), "ports-swift": coarse_gap(31)}
        registry = load(self.write(data))
        gap = registry.known_gaps["e2e-js"]
        self.assertIsInstance(gap, Gap)
        self.assertEqual(gap.issue, 31)
        self.assertEqual(gap.observed, precise_gap()["observed"])
        self.assertEqual(registry.known_gaps["ports-swift"].issue, 31)

    def test_a_precise_gap_on_a_forge_job_loads(self):
        data = base()
        data["known_gaps"] = {"contracts": {
            "issue": 40, "reason": "r",
            "observed": dict(FORGE_EXPECT, exit=1, passed=41, failed=1,
                             failing=["test/E.t.sol:E::test_a()"])}}
        self.assertIn("contracts", load(self.write(data)).known_gaps)

    def test_loads_reads_text(self):
        self.assertEqual(sorted(loads(json.dumps(base())).jobs)[0], "contracts")

    def test_a_missing_file_or_invalid_json_is_a_registry_error(self):
        with self.assertRaises(RegistryError):
            load(os.path.join(self._dir.name, "missing.json"))
        for text in ["{", "[]", '{"version": 1, "jobs": {}, "known_gaps": {}} x', "NaN"]:
            with self.subTest(text=text), self.assertRaises(RegistryError):
                load(self.write(text))


class RejectTest(unittest.TestCase):
    """Each schema problem raises RegistryError (and the CLIs exit 2)."""

    def assertRejected(self, data, pattern=None):
        text = data if isinstance(data, str) else json.dumps(data)
        with self.assertRaises(RegistryError) as ctx:
            loads(text)
        if pattern:
            self.assertRegex(str(ctx.exception), pattern)

    def test_version(self):
        for version in [2, 0, "1", True, 1.0, None]:
            with self.subTest(version=version):
                data = base()
                data["version"] = version
                self.assertRejected(data, "version")

    def test_missing_top_level_keys(self):
        for key in ["version", "jobs", "known_gaps"]:
            with self.subTest(key=key):
                data = base()
                del data[key]
                self.assertRejected(data, key)

    def test_unknown_keys(self):
        cases = []
        data = base()
        data["comment"] = "x"
        cases.append(data)
        data = base()
        data["jobs"]["e2e-js"]["owner"] = "x"
        cases.append(data)
        data = base()
        data["known_gaps"]["e2e-js"] = dict(precise_gap(), expires="2027-01-01")
        cases.append(data)
        for i, data in enumerate(cases):
            with self.subTest(case=i):
                self.assertRejected(data, "unknown key")

    def test_duplicate_keys(self):
        cases = [
            '{"version": 1, "version": 1, "jobs": {}, "known_gaps": {}}',
            json.dumps(base()).replace('"jobs": {', '"jobs": {"e2e-js": {}, ', 1),
            json.dumps(base()).replace('"passed": 33,', '"passed": 33, "passed": 33,', 1),
        ]
        for text in cases:
            with self.subTest(text=text[:40]):
                self.assertRejected(text, "duplicate key")

    def test_job_ids(self):
        for job_id in ["", "Contracts", "e2e js", "a::b", "-x", "e2e-js\n", "e2e-js\n::error x"]:
            with self.subTest(job_id=job_id):
                data = base()
                data["jobs"][job_id] = data["jobs"].pop("fuzz-31")
                self.assertRejected(data)

    def test_unknown_parser(self):
        for parser in ["mocha", ["forge"], None, 3]:
            with self.subTest(parser=parser):
                data = base()
                data["jobs"]["e2e-js"]["parser"] = parser
                self.assertRejected(data, "parser")

    def test_expect_without_exit_or_with_a_non_int_exit(self):
        for exit_value in [None, "0", 0.0, True]:
            with self.subTest(exit=exit_value):
                data = base()
                if exit_value is None:
                    del data["jobs"]["e2e-js"]["expect"]["exit"]
                else:
                    data["jobs"]["e2e-js"]["expect"]["exit"] = exit_value
                self.assertRejected(data, "exit")

    def test_expect_must_have_exactly_the_parser_keys(self):
        data = base()
        del data["jobs"]["contracts"]["expect"]["invariant_runs"]
        self.assertRejected(data, "invariant_runs")
        data = base()
        data["jobs"]["e2e-js"]["expect"]["skipped"] = 0
        self.assertRejected(data, "skipped")
        data = base()
        del data["jobs"]["e2e-js"]["expect"]["failing"]
        self.assertRejected(data, "failing")

    def test_expect_values_have_the_parser_types(self):
        cases = [("e2e-js", "passed", "33"), ("e2e-js", "passed", -1), ("e2e-js", "passed", True),
                 ("fuzz-31", "ok", 1), ("fuzz-31", "seed", "31"),
                 ("contracts", "invariant_runs", [256, 128]), ("contracts", "invariant_runs", 256)]
        for job, key, value in cases:
            with self.subTest(job=job, key=key, value=value):
                data = base()
                data["jobs"][job]["expect"][key] = value
                self.assertRejected(data, key)

    def test_expect_with_a_non_empty_failing(self):
        data = base()
        data["jobs"]["e2e-js"]["expect"]["failing"] = ["x"]
        self.assertRejected(data, "failing")

    def test_empty_stated_or_source(self):
        for key, value in [("stated", ""), ("stated", "   "), ("source", ""), ("stated", None)]:
            with self.subTest(key=key, value=value):
                data = base()
                data["jobs"]["e2e-js"][key] = value
                self.assertRejected(data, key)

    def test_a_non_string_note(self):
        for note in [3, None, ""]:
            with self.subTest(note=note):
                data = base()
                data["jobs"]["e2e-js"]["note"] = note
                self.assertRejected(data, "note")

    def test_a_gap_for_an_unknown_job(self):
        data = base()
        data["known_gaps"]["e2e-ts"] = precise_gap()
        self.assertRejected(data, "e2e-ts")

    def test_a_gap_issue_must_be_an_int_above_zero(self):
        for issue in [0, -3, "12", 12.0, True, None]:
            with self.subTest(issue=issue):
                data = base()
                data["known_gaps"]["e2e-js"] = dict(precise_gap(), issue=issue)
                self.assertRejected(data, "issue")

    def test_a_gap_needs_a_reason(self):
        for reason in ["", " ", None]:
            with self.subTest(reason=reason):
                data = base()
                data["known_gaps"]["e2e-js"] = dict(precise_gap(), reason=reason)
                self.assertRejected(data, "reason")

    def test_a_gap_whose_observed_equals_expect(self):
        data = base()
        data["known_gaps"]["e2e-js"] = dict(precise_gap(), observed=copy.deepcopy(E2E_EXPECT))
        self.assertRejected(data, "observed")

    def test_a_gap_whose_observed_keys_differ_and_is_not_the_unparsed_form(self):
        observed_cases = [
            {"exit": 1, "passed": 32, "failed": 1},                                # no failing
            {"exit": 1, "passed": 32, "failed": 1, "failing": [], "skipped": 0},  # an extra key
            {"exit": 1, "unparsed": False},
            {"exit": 1, "unparsed": True, "passed": 0},
            {"unparsed": True},
            {"exit": "1", "unparsed": True},
            {"exit": 1, "unparsed": 1},       # 1 is not true
            {"exit": True, "unparsed": True},  # true is not an exit code
        ]
        for observed in observed_cases:
            with self.subTest(observed=observed):
                data = base()
                data["known_gaps"]["e2e-js"] = dict(precise_gap(), observed=observed)
                self.assertRejected(data, "observed")

    def test_a_gap_whose_observed_values_could_never_be_produced(self):
        for failing in [["b", "a"], ["a", "a"], [1]]:
            with self.subTest(failing=failing):
                data = base()
                observed = dict(precise_gap()["observed"], failing=failing)
                data["known_gaps"]["e2e-js"] = dict(precise_gap(), observed=observed)
                self.assertRejected(data, "failing")

    def test_an_unparsed_gap_on_a_forge_job(self):
        data = base()
        data["known_gaps"]["contracts"] = coarse_gap()
        self.assertRejected(data, "forge")

    def test_an_unparsed_gap_on_another_job_loads(self):
        data = base()
        data["known_gaps"]["ports-swift"] = coarse_gap()
        self.assertTrue(loads(json.dumps(data)).known_gaps["ports-swift"].observed["unparsed"])

    def test_the_contract_parsers(self):
        self.assertEqual(CONTRACT_PARSERS, frozenset({"forge", "echidna", "mutants"}))

    def test_wrong_container_types(self):
        cases = [("jobs", []), ("known_gaps", []), ("jobs", {"e2e-js": "x"})]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                data = base()
                data[key] = value
                self.assertRejected(data)


SAFETY = ["echidna_delay_bounded", "echidna_supply_constant"]
REACH = ["echidna_reach_backup_veto"]
ECHIDNA_EXPECT = {"passing": SAFETY, "failed": REACH}
MUTANTS_EXPECT = {"exit": 0, "killed": ["E1", "E2"], "survived": ["E6"], "skipped": []}


def nightly():
    """A valid registry with the nightly parsers' jobs (#23)."""
    data = base()
    data["jobs"]["echidna"] = {"parser": "echidna", "expect": copy.deepcopy(ECHIDNA_EXPECT),
                               "stated": "All 9 safety properties pass",
                               "source": "docs/secure-erc20-README.md"}
    data["jobs"]["mutants"] = {"parser": "mutants", "expect": copy.deepcopy(MUTANTS_EXPECT),
                               "stated": "E1-E5 killed. E6 survives",
                               "source": "docs/secure-erc20-README.md"}
    return data


class NightlyParsersTest(unittest.TestCase):
    """#23: the echidna and mutants jobs, and their gaps."""

    def assertRejected(self, data, pattern):
        with self.assertRaises(RegistryError) as ctx:
            loads(json.dumps(data))
        self.assertRegex(str(ctx.exception), pattern)

    def test_an_echidna_expect_has_no_exit(self):
        # The echidna parser keeps `exit` in `info`: Echidna exits non-zero by design here.
        registry = loads(json.dumps(nightly()))
        self.assertEqual(registry.jobs["echidna"].expect, ECHIDNA_EXPECT)
        self.assertEqual(registry.jobs["mutants"].expect, MUTANTS_EXPECT)

    def test_an_echidna_expect_with_an_exit_is_rejected(self):
        data = nightly()
        data["jobs"]["echidna"]["expect"]["exit"] = 1
        self.assertRejected(data, "exit")

    def test_a_mutants_expect_needs_its_exit(self):
        data = nightly()
        del data["jobs"]["mutants"]["expect"]["exit"]
        self.assertRejected(data, "exit")

    def test_expect_values_have_the_parser_types(self):
        cases = [("echidna", "passing", list(reversed(SAFETY))),     # not sorted
                 ("echidna", "passing", SAFETY + SAFETY[-1:]),        # not distinct
                 ("echidna", "failed", ["reach_backup_veto"]),        # not an echidna_ property
                 ("echidna", "failed", "echidna_reach_backup_veto"),  # not a list
                 ("mutants", "killed", ["E2", "E1"]),
                 ("mutants", "survived", ["6"]),
                 ("mutants", "skipped", [1]),
                 ("mutants", "exit", "0")]
        for job, key, value in cases:
            with self.subTest(job=job, key=key, value=value):
                data = nightly()
                data["jobs"][job]["expect"][key] = value
                self.assertRejected(data, key)

    def test_a_parsed_gap_on_either_job_loads(self):
        data = nightly()
        data["known_gaps"] = {
            "echidna": {"issue": 41, "reason": "r",
                        "observed": {"passing": SAFETY[1:], "failed": SAFETY[:1] + REACH}},
            "mutants": {"issue": 42, "reason": "r",
                        "observed": dict(MUTANTS_EXPECT, killed=["E2"], skipped=["E1"])}}
        registry = loads(json.dumps(data))
        self.assertEqual(registry.known_gaps["echidna"].observed["failed"],
                         ["echidna_delay_bounded", "echidna_reach_backup_veto"])
        self.assertEqual(registry.known_gaps["mutants"].observed["skipped"], ["E1"])

    def test_an_unparsed_gap_on_either_job_is_rejected(self):
        # The unparsed form keeps its exit, even for echidna, whose parsed form has none.
        for job in ("echidna", "mutants"):
            with self.subTest(job=job):
                data = nightly()
                data["known_gaps"][job] = coarse_gap()
                self.assertRejected(data, rf"known_gaps\.{job}\.observed: an unparsed gap")

    def test_an_echidna_gap_with_an_exit_is_rejected(self):
        data = nightly()
        data["known_gaps"]["echidna"] = {"issue": 41, "reason": "r", "observed": {
            "exit": 1, "passing": SAFETY[1:], "failed": SAFETY[:1] + REACH}}
        self.assertRejected(data, "exit")


def job(parser, expect):
    """A Job with `parser` and `expect`, as the registry loads it."""
    return Job(parser, copy.deepcopy(expect), "stated", "docs/secure-erc20-README.md")


# The committed `mutants` expect, and the #37 gap's `observed`: E1's pattern did not occur in the
# canonical token, so the runner skipped E1. #40 removed that gap (df518dd has it).
MUTANTS_37_EXPECT = {"exit": 0, "killed": ["E1", "E2", "E3", "E4", "E5"], "survived": ["E6"],
                     "skipped": []}
MUTANTS_37_OBSERVED = {"exit": 0, "killed": ["E2", "E3", "E4", "E5"], "survived": ["E6"],
                       "skipped": ["E1"]}
MUTANTS_JOB = job("mutants", MUTANTS_37_EXPECT)
ECHIDNA_JOB = job("echidna", ECHIDNA_EXPECT)
# echidna_supply_constant is falsified.
ECHIDNA_SUPPLY_FAILED = {"passing": ["echidna_delay_bounded"],
                         "failed": ["echidna_reach_backup_veto", "echidna_supply_constant"]}


class ItemChangesTest(unittest.TestCase):
    """#41, test case 2: `item_changes(job, observed)` lists each name whose list differs.

    Each change is `(name, expected_list, observed_list)`, sorted by name; None means that the
    name is in none of the parser's lists of names on that side.
    """

    def test_the_37_gap(self):
        self.assertEqual(item_changes(MUTANTS_JOB, MUTANTS_37_OBSERVED),
                         [("E1", "killed", "skipped")])

    def test_an_echidna_property_that_failed(self):
        self.assertEqual(item_changes(ECHIDNA_JOB, ECHIDNA_SUPPLY_FAILED),
                         [("echidna_supply_constant", "passing", "failed")])

    def test_a_new_mutant_and_a_missing_one(self):
        new = dict(MUTANTS_37_EXPECT, survived=["E6", "E7"])
        self.assertEqual(item_changes(MUTANTS_JOB, new), [("E7", None, "survived")])
        missing = dict(MUTANTS_37_EXPECT, killed=["E1", "E2", "E4", "E5"])
        self.assertEqual(item_changes(MUTANTS_JOB, missing), [("E3", "killed", None)])
        both = dict(MUTANTS_37_EXPECT, killed=["E1", "E2", "E4", "E5"], survived=["E6", "E7"])
        self.assertEqual(item_changes(MUTANTS_JOB, both),
                         [("E3", "killed", None), ("E7", None, "survived")])

    def test_a_failing_parser_names_each_failing_test(self):
        self.assertEqual(item_changes(job("e2e-result", E2E_EXPECT), precise_gap()["observed"]),
                         [("a signature from a different key is rejected (succeeded)", None,
                           "failing")])
        observed = dict(FORGE_EXPECT, exit=1, passed=40, failed=2,
                        failing=["test/A.t.sol:A::test_a()", "test/B.t.sol:B::test_b()"])
        self.assertEqual(item_changes(job("forge", FORGE_EXPECT), observed),
                         [("test/A.t.sol:A::test_a()", None, "failing"),
                          ("test/B.t.sol:B::test_b()", None, "failing")])

    def test_an_unparsed_observed_has_no_changes(self):
        unparsed = coarse_gap()["observed"]
        for parser, expect in [("xctest", SWIFT_EXPECT), ("mutants", MUTANTS_37_EXPECT),
                               ("echidna", ECHIDNA_EXPECT), ("forge", FORGE_EXPECT)]:
            with self.subTest(parser=parser):
                self.assertEqual(item_changes(job(parser, expect), unparsed), [])

    def test_a_result_that_differs_only_in_exit_has_no_changes(self):
        self.assertEqual(item_changes(MUTANTS_JOB, dict(MUTANTS_37_EXPECT, exit=1)), [])

    def test_counts_and_other_values_are_not_names(self):
        # forge's invariant_runs lists run counts, not names (SORTED_COUNTS).
        for parser, expect, observed in [
                ("forge", FORGE_EXPECT, dict(FORGE_EXPECT, invariant_runs=[128])),
                ("e2e-result", E2E_EXPECT, dict(E2E_EXPECT, passed=32)),
                ("fuzz-json", {"exit": 0, "ok": True, "seed": 32},
                 {"exit": 1, "ok": False, "seed": 32}),
                ("exit-only", {"exit": 0}, {"exit": 1})]:
            with self.subTest(parser=parser):
                self.assertEqual(item_changes(job(parser, expect), observed), [])

    def test_sorted_by_name(self):
        observed = {"exit": 0, "killed": ["E1", "E5"], "survived": ["E10", "E6"],
                    "skipped": ["E2", "E4"]}
        changes = item_changes(MUTANTS_JOB, observed)
        self.assertEqual(changes, [("E10", None, "survived"), ("E2", "killed", "skipped"),
                                   ("E3", "killed", None), ("E4", "killed", "skipped")])
        self.assertEqual([name for name, _, _ in changes], sorted(n for n, _, _ in changes))
        moved_both_ways = {"passing": ["echidna_delay_bounded", "echidna_reach_backup_veto"],
                           "failed": ["echidna_supply_constant"]}
        self.assertEqual(item_changes(ECHIDNA_JOB, moved_both_ways),
                         [("echidna_reach_backup_veto", "failed", "passing"),
                          ("echidna_supply_constant", "passing", "failed")])

    def test_the_same_result_has_no_changes(self):
        self.assertEqual(item_changes(MUTANTS_JOB, MUTANTS_37_EXPECT), [])
        self.assertEqual(item_changes(ECHIDNA_JOB, ECHIDNA_EXPECT), [])

    def test_a_name_in_two_lists_pairs_the_lists_it_left_with_those_it_joined(self):
        # No parser prints this, but the registry's schema allows it: is_coarse still agrees
        # with rule 2, because a list of names differs. The lists it left are paired with the
        # lists it joined, in schema order, one change per pair; None marks a list with no
        # partner, even when the name is in another list on that side.
        observed = dict(MUTANTS_37_EXPECT, skipped=["E1"])
        self.assertEqual(item_changes(MUTANTS_JOB, observed), [("E1", None, "skipped")])
        job_with_e1_twice = job("mutants", observed)
        self.assertEqual(item_changes(job_with_e1_twice, MUTANTS_37_OBSERVED),
                         [("E1", "killed", None)])
        moved = dict(MUTANTS_37_EXPECT, killed=["E2", "E3", "E4", "E5"], survived=["E1", "E6"],
                     skipped=["E1"])
        self.assertEqual(item_changes(MUTANTS_JOB, moved),
                         [("E1", "killed", "survived"), ("E1", None, "skipped")])
        # Left killed and skipped, joined survived: two changes for three lists (the README's
        # example).
        e1_survived = dict(MUTANTS_37_EXPECT, killed=["E2", "E3", "E4", "E5"],
                           survived=["E1", "E6"])
        self.assertEqual(item_changes(job_with_e1_twice, e1_survived),
                         [("E1", "killed", "survived"), ("E1", "skipped", None)])

    def test_inputs_are_not_changed(self):
        expect = copy.deepcopy(MUTANTS_JOB.expect)
        observed = copy.deepcopy(MUTANTS_37_OBSERVED)
        item_changes(MUTANTS_JOB, observed)
        self.assertEqual(MUTANTS_JOB.expect, expect)
        self.assertEqual(observed, MUTANTS_37_OBSERVED)


class IsCoarseTest(unittest.TestCase):
    """Policy rule 2, as amended by decision 3 on #37 (#41).

    A gap is precise when its `observed` is parsed and at least one of its lists of names differs
    from the job's `expect`: `is_coarse(job, observed)` is true when `item_changes` is empty.
    """

    def test_precise(self):
        self.assertFalse(is_coarse(job("e2e-result", E2E_EXPECT), precise_gap()["observed"]))

    def test_coarse(self):
        for parser, expect, observed in [
                ("xctest", SWIFT_EXPECT, coarse_gap()["observed"]),              # unparsed
                ("fuzz-json", {"exit": 0, "ok": True, "seed": 32},
                 {"exit": 1, "ok": False, "seed": 32}),
                ("solc-compile", {"exit": 0, "errors": 0}, {"exit": 0, "errors": 1}),
                ("exit-only", {"exit": 0}, {"exit": 1}),
                ("e2e-result", E2E_EXPECT,
                 {"exit": 0, "passed": 32, "failed": 0, "failing": []})]:       # a count is off
            with self.subTest(parser=parser, observed=observed):
                self.assertTrue(is_coarse(job(parser, expect), observed))

    def test_nightly_gaps_that_name_what_differs_are_precise(self):
        self.assertFalse(is_coarse(MUTANTS_JOB, MUTANTS_37_OBSERVED))
        self.assertFalse(is_coarse(ECHIDNA_JOB, ECHIDNA_SUPPLY_FAILED))

    def test_a_mutants_gap_that_differs_only_in_exit_is_coarse(self):
        self.assertTrue(is_coarse(MUTANTS_JOB, dict(MUTANTS_37_EXPECT, exit=1)))

    def test_a_forge_gap_that_differs_only_in_invariant_runs_is_coarse(self):
        self.assertTrue(is_coarse(job("forge", FORGE_EXPECT),
                                  dict(FORGE_EXPECT, invariant_runs=[128])))


if __name__ == "__main__":
    unittest.main()
