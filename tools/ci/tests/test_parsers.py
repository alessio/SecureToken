"""Suite-output parsers (spec #22, "Parsers"): one passing and one failing fixture per parser.

Each parser turns a suite's combined output and exit code into a `Result`. `compared` is compared
exactly with the stated baseline; `info` is printed and never compared. When the summary is
missing or ambiguous, `compared` is `{"exit": <code>, "unparsed": true}`: a parser never guesses.

Fixture provenance (tools/ci/README.md, "Fixtures"): node --test and cargo test output was captured
from real runs; the test_v5.js, fuzz.js, compile.js, e2e.mjs and VectorCheck.kt output replays
their own print statements, except e2e.mjs's passing output, which is real (`npm run e2e`, from
#5's CI run, #34); forge's passing output is real (forge 1.9.0, from #5's first CI run); forge's
failing output and XCTest output follow the tools' documented format. S1.3b (#23) adds the
`echidna` parser, whose passing output is real (Echidna 2.4.0, from #23's first nightly run) and
whose failing output follows that real format, and the `mutants` parser, whose failing output is
real (the imported run_mutants.py on the canonical token, from the same run). Its passing output
is real too: the runner with E1 retargeted, from S1.3c's PR run (#40).
"""
import unittest
from pathlib import Path

from cicheck.parsers import NAMES, Field, Result, parse, schema, strip_ansi
from cicheck.parsers._common import (COUNT, EXIT, FAILING, FLAG, INT, SORTED_COUNTS, one_of,
                                     sorted_names)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def unparsed(code):
    return {"exit": code, "unparsed": True}


ENROLL = "test/EnrollmentTest.t.sol:EnrollmentTest"
INVARIANTS = "test/TwoFactorInvariants.t.sol:TwoFactorInvariantsTest"


def grouped(members, runs, contract="TwoFactorInvariantsTest"):
    """A passing invariant campaign as forge 1.9.0 prints it (#5's first CI run)."""
    return ("[PASS]\n" + f"{contract} invariants:\n"
            + "".join(f"[PASS] invariant_{m}\n" for m in members)
            + f" {contract} invariants (runs: {runs}, calls: {runs * 150}, reverts: 7)\n")


def forge_summary(passed, failed=0, skipped=0, suites=1):
    total = passed + failed + skipped
    s = "suite" if suites == 1 else "suites"
    return (f"Ran {suites} test {s} in 1.21s (3.40s CPU time): {passed} tests passed, "
            f"{failed} failed, {skipped} skipped ({total} total tests)\n")


class ParserNamesTest(unittest.TestCase):
    def test_the_pr_gate_and_nightly_parsers(self):
        self.assertEqual(NAMES, frozenset({
            "forge", "node-test", "e2e-result", "fuzz-json", "solc-compile", "cargo", "kotlin",
            "xctest", "console-e2e", "exit-only", "echidna", "mutants"}))

    def test_unknown_parser_is_an_error(self):
        with self.assertRaises(ValueError):
            parse("mocha", "", 0)

    def test_result_has_compared_and_info(self):
        result = parse("exit-only", "anything\n", 3)
        self.assertIsInstance(result, Result)
        self.assertEqual(result.compared, {"exit": 3})
        self.assertEqual(result.info, {})


class NameListsTest(unittest.TestCase):
    """#41, test case 1: `Field.names` marks the lists of names in each parser's `SCHEMA`.

    Policy rule 2 reads these lists (decision 3 on #37): `failing`, `echidna`'s `passing` and
    `failed`, and `mutants`' `killed`, `survived` and `skipped`.
    """

    def test_failing_and_every_nightly_list_are_lists_of_names(self):
        self.assertIs(FAILING.names, True)
        self.assertIs(sorted_names("things", r"\w+").names, True)
        for parser, keys in {"echidna": ["failed", "passing"],
                             "mutants": ["killed", "skipped", "survived"]}.items():
            for key in keys:
                with self.subTest(parser=parser, key=key):
                    self.assertIs(schema(parser)[key].names, True)

    def test_other_values_are_not_lists_of_names(self):
        # SORTED_COUNTS (forge's invariant_runs) lists run counts, not names.
        for name, field in {"EXIT": EXIT, "INT": INT, "COUNT": COUNT, "FLAG": FLAG,
                            "SORTED_COUNTS": SORTED_COUNTS, "one_of": one_of("A", "B")}.items():
            with self.subTest(field=name):
                self.assertIs(field.names, False)
        self.assertIs(schema("forge")["invariant_runs"].names, False)
        self.assertIs(schema("mutants")["exit"].names, False)

    def test_a_field_is_not_a_list_of_names_by_default(self):
        self.assertIs(Field("anything", lambda value: True).names, False)

    def test_the_lists_of_names_of_every_parser(self):
        lists = {name: sorted(k for k, f in schema(name).items() if f.names) for name in NAMES}
        self.assertEqual(lists, {
            "forge": ["failing"], "node-test": ["failing"], "e2e-result": ["failing"],
            "cargo": ["failing"], "kotlin": ["failing"], "xctest": ["failing"],
            "console-e2e": ["failing"], "echidna": ["failed", "passing"],
            "mutants": ["killed", "skipped", "survived"],
            "fuzz-json": [], "solc-compile": [], "exit-only": []})

    def test_the_parsers_with_a_list_of_names(self):
        self.assertEqual({name for name in NAMES if any(f.names for f in schema(name).values())},
                         {"forge", "node-test", "e2e-result", "cargo", "kotlin", "xctest",
                          "console-e2e", "echidna", "mutants"})


class AnsiTest(unittest.TestCase):
    """Test case 1: ANSI escape sequences are stripped before parsing."""

    def test_strip_ansi(self):
        self.assertEqual(strip_ansi("\x1b[32m[PASS]\x1b[0m x \x1b[1;31mred\x1b[m"), "[PASS] x red")
        self.assertEqual(strip_ansi("\x1b]8;;https://e.x\x07link\x1b]8;;\x07"), "link")

    def test_coloured_forge_output_parses(self):
        text = (f"Ran 1 test for {ENROLL}\n"
                "\x1b[32m[PASS]\x1b[0m test_enrollHappyPath() (gas: 69016)\n"
                "\x1b[32m[PASS]\x1b[0m invariant_x() (runs: 256, calls: 38400, reverts: 3)\n"
                "\x1b[2m" + forge_summary(2) + "\x1b[0m")
        self.assertEqual(parse("forge", text, 0).compared, {
            "exit": 0, "passed": 2, "failed": 0, "skipped": 0, "invariant_runs": [256],
            "failing": []})

    def test_coloured_spec_reporter_parses(self):
        coloured = fixture("node_test_spec_fail.txt").replace(
            "✖ ", "\x1b[31m✖ \x1b[39m").replace("ℹ ", "\x1b[34mℹ \x1b[39m")
        self.assertEqual(parse("node-test", coloured, 1).compared,
                         parse("node-test", fixture("node_test_spec_fail.txt"), 1).compared)


class MissingSummaryTest(unittest.TestCase):
    """Test case 2: a missing summary gives `unparsed` for every parser except exit-only."""

    def test_empty_output_is_unparsed_for_every_parser_but_exit_only(self):
        for name in sorted(NAMES - {"exit-only"}):
            with self.subTest(parser=name):
                self.assertEqual(parse(name, "", 1).compared, unparsed(1))
        self.assertEqual(parse("exit-only", "", 1).compared, {"exit": 1})

    def test_forge_compile_error_before_the_summary(self):
        self.assertEqual(parse("forge", fixture("forge_compile_error.txt"), 1).compared, unparsed(1))

    def test_cargo_build_failure(self):
        self.assertEqual(parse("cargo", fixture("cargo_build_failure.txt"), 101).compared,
                         unparsed(101))

    def test_harness_error_from_test_v5(self):
        self.assertEqual(parse("e2e-result", fixture("e2e_result_harness_error.txt"), 2).compared,
                         unparsed(2))

    def test_invalid_fuzz_json(self):
        for text in ['{"ok": true, "seed": 31,\n', "HARNESS Error: boom\n", "{\n  oops\n}\n",
                     '{"ok": "yes", "seed": 31}\n', '{"ok": true, "seed": "31"}\n',
                     '{"ok": true}\n', '[{"ok": true, "seed": 31}]\n']:
            with self.subTest(text=text):
                self.assertEqual(parse("fuzz-json", text, 1).compared, unparsed(1))

    def test_no_e2e_verdict(self):
        text = "PASS send: the recipient receives exactly 2.5 tokens\n"
        self.assertEqual(parse("console-e2e", text, 1).compared, unparsed(1))

    def test_partial_node_summary(self):
        text = "# tests 3\n# suites 0\n# pass 3\n# fail 0\n# cancelled 0\n# skipped 0\n"  # no todo
        self.assertEqual(parse("node-test", text, 0).compared, unparsed(0))

    def test_missing_counts_for_the_other_parsers(self):
        cases = {"solc-compile": "bytecode bytes: 22194\n",
                 "kotlin": "FAIL formatUnits 1.5 \n",
                 "xctest": "error: emit-module command failed with exit code 1\n"}
        for name, text in cases.items():
            with self.subTest(parser=name):
                self.assertEqual(parse(name, text, 1).compared, unparsed(1))


class ForgeTest(unittest.TestCase):
    """Test case 3, and the forge part of test case 9."""

    def test_passing_fixture(self):
        # Real forge 1.9.0 output (#5): its 19 invariants run as one campaign, which forge's
        # summary counts as one test (24 total), and each is still listed as [PASS].
        result = parse("forge", fixture("forge_pass.txt"), 0)
        self.assertEqual(result.compared, {
            "exit": 0, "passed": 42, "failed": 0, "skipped": 0, "invariant_runs": [256],
            "failing": []})
        self.assertEqual(result.info, {"suites": 2, "total": 24})

    def test_real_passing_output_of_every_foundry_project(self):
        for name, passed, runs, total in [("forge_pass_migration.txt", 18, [128], 15),
                                          ("forge_pass_pending_enroll.txt", 23, [128], 15)]:
            with self.subTest(fixture=name):
                result = parse("forge", fixture(name), 0)
                self.assertEqual(result.compared, {
                    "exit": 0, "passed": passed, "failed": 0, "skipped": 0,
                    "invariant_runs": runs, "failing": []})
                self.assertEqual(result.info, {"suites": 2, "total": total})

    def test_failing_fixture(self):
        self.assertEqual(parse("forge", fixture("forge_fail.txt"), 1).compared, {
            "exit": 1, "passed": 40, "failed": 2, "skipped": 0, "invariant_runs": [256],
            "failing": [f"{ENROLL}::test_enrollRejectsWrongDeviceKey()",
                        f"{INVARIANTS}::invariant_noSpendWhileLocked()"]})

    def test_a_rerun_that_differs_only_in_gas_timings_runs_and_counterexamples(self):
        first = fixture("forge_fail.txt")
        second = fixture("forge_fail_rerun.txt")
        self.assertNotEqual(first, second)
        self.assertEqual(parse("forge", first, 1).compared, parse("forge", second, 1).compared)

    def test_one_suite(self):
        text = (f"Ran 2 tests for {ENROLL}\n"
                "[PASS] test_a() (gas: 1)\n[PASS] test_b() (gas: 2)\n"
                "Suite result: ok. 2 passed; 0 failed; 0 skipped; finished in 1.00ms\n\n"
                + forge_summary(2))
        self.assertEqual(parse("forge", text, 0).compared, {
            "exit": 0, "passed": 2, "failed": 0, "skipped": 0, "invariant_runs": [],
            "failing": []})

    def test_one_test_passed(self):
        text = f"Ran 1 test for {ENROLL}\n[PASS] test_a() (gas: 1)\n" + forge_summary(1)
        self.assertIn("1 tests passed", text)
        self.assertEqual(parse("forge", text, 0).compared["passed"], 1)

    def test_the_last_summary_wins(self):
        text = forge_summary(1) + forge_summary(3, skipped=1, suites=2)
        compared = parse("forge", text, 0).compared
        self.assertEqual((compared["passed"], compared["skipped"]), (3, 1))

    def test_three_invariants_at_256_runs(self):
        lines = "".join(f"[PASS] invariant_{n}() (runs: 256, calls: 38400, reverts: {r})\n"
                        for n, r in (("a", 1), ("b", 20), ("c", 300)))
        text = f"Ran 3 tests for {INVARIANTS}\n" + lines + forge_summary(3)
        self.assertEqual(parse("forge", text, 0).compared["invariant_runs"], [256])

    def test_invariant_runs_are_sorted_and_distinct(self):
        lines = ("[PASS] invariant_a() (runs: 256, calls: 1, reverts: 0)\n"
                 "[PASS] invariant_b() (runs: 128, calls: 1, reverts: 0)\n"
                 "[PASS] invariant_c() (runs: 256, calls: 1, reverts: 0)\n")
        text = f"Ran 3 tests for {INVARIANTS}\n" + lines + forge_summary(3)
        self.assertEqual(parse("forge", text, 0).compared["invariant_runs"], [128, 256])

    def test_an_invariant_campaign_counts_each_invariant(self):
        # forge 1.9 runs a contract's invariants as one campaign and counts it as one test. Each
        # invariant still counts once, so a deleted invariant lowers `passed`.
        for members, passed in [(["a", "b", "c"], 4), (["a", "b"], 3), (["a"], 2)]:
            with self.subTest(members=members):
                text = (f"Ran 2 tests for {INVARIANTS}\n" + grouped(members, 256)
                        + "[PASS] test_x() (gas: 1)\n" + forge_summary(2))
                compared = parse("forge", text, 0).compared
                self.assertEqual((compared["passed"], compared["invariant_runs"]), (passed, [256]))

    def test_two_campaigns_in_two_suites(self):
        text = (f"Ran 1 test for {INVARIANTS}\n" + grouped(["a", "b"], 256)
                + "Ran 1 test for test/M.t.sol:MTest\n" + grouped(["c"], 128, contract="MTest")
                + forge_summary(2, suites=2))
        compared = parse("forge", text, 0).compared
        self.assertEqual((compared["passed"], compared["invariant_runs"]), (3, [128, 256]))

    def test_campaign_metrics_table_is_not_a_result(self):
        table = ("\n╭-------+----------+-------╮\n| Contract | Selector | Calls |\n"
                 "+=======+\n| H | f | 12 |\n╰-------+----------+-------╯\n\n")
        text = (f"Ran 1 test for {INVARIANTS}\n" + grouped(["a", "b"], 256) + table
                + forge_summary(1))
        self.assertEqual(parse("forge", text, 0).compared["passed"], 2)

    def test_a_campaign_in_a_form_not_seen_in_a_real_log_is_unparsed(self):
        # Only a passing campaign has been seen in a real forge 1.9.0 log (#5), so anything else
        # is unparsed rather than guessed, and stays red (an unparsed forge gap is rejected).
        good = grouped(["a", "b"], 256)
        header, title, first, second, stats = good.splitlines()
        cases = {
            "a failing campaign": "\n".join(["[FAIL: invariant_b broken]", title, first,
                                             "[FAIL: invariant_b broken] invariant_b", stats]),
            "a failing member": "\n".join([header, title, first,
                                           "[FAIL: invariant_b broken] invariant_b", stats]),
            "no title": "\n".join([header, first, second, stats]),
            "no invariants": "\n".join([header, title, stats]),
            "no statistics": "\n".join([header, title, first, second]),
            "another contract's statistics": "\n".join(
                [header, title, first, second, stats.replace("TwoFactorInvariantsTest", "Other")]),
            "a member with arguments": "\n".join([header, title, first, "[PASS] invariant_b()", stats]),
            "a bare [PASS] and nothing else": header,
            # From the review of PR #31: each of these survived as a mutant of the parser.
            "a bare [FAIL] member": "\n".join([header, title, first, "[FAIL] invariant_b", stats]),
            "a skipped member": "\n".join([header, title, first, "[SKIP] invariant_b", stats]),
            "text after the statistics": "\n".join([header, title, first, second, stats + " [FAIL]"]),
            "a title without its colon": "\n".join([header, title.rstrip(":"), first, second, stats]),
        }
        for label, block in cases.items():
            with self.subTest(case=label):
                text = f"Ran 1 test for {INVARIANTS}\n" + block + "\n" + forge_summary(1)
                failed_text = f"Ran 1 test for {INVARIANTS}\n" + block + "\n" + forge_summary(0, failed=1)
                self.assertEqual(parse("forge", text, 0).compared, unparsed(0))
                self.assertEqual(parse("forge", failed_text, 1).compared, unparsed(1))

    def test_a_log_cut_off_in_a_campaign_is_unparsed(self):
        # forge stopped mid-campaign, for example by the job's timeout: no summary follows.
        header, title, first, _second, _stats = grouped(["a", "b"], 256).splitlines()
        for label, block in {"right after the bare [PASS]": [header],
                             "after its title": [header, title],
                             "after an invariant": [header, title, first]}.items():
            with self.subTest(case=label):
                text = f"Ran 1 test for {INVARIANTS}\n" + "\n".join(block)
                self.assertEqual(parse("forge", text, 124).compared, unparsed(124))

    def test_a_fuzz_test_is_not_an_invariant(self):
        text = (f"Ran 1 test for {ENROLL}\n"
                "[PASS] testFuzz_amount(uint256) (runs: 256, μ: 31420, ~: 31377)\n"
                + forge_summary(1))
        self.assertEqual(parse("forge", text, 0).compared["invariant_runs"], [])

    def test_a_failing_invariant_adds_nothing_to_invariant_runs(self):
        text = (f"Ran 2 tests for {INVARIANTS}\n"
                "[PASS] invariant_a() (runs: 256, calls: 38400, reverts: 0)\n"
                "[FAIL: invariant_b replay failure]\n"
                "\t[Sequence] (original: 3, shrunk: 1)\n"
                "\t\tsender=0x01 addr=[test/H.sol:H]0x02 calldata=f() args=[]\n"
                " invariant_b() (runs: 7, calls: 1000, reverts: 3)\n"
                + forge_summary(1, failed=1))
        compared = parse("forge", text, 1).compared
        self.assertEqual(compared["invariant_runs"], [256])
        self.assertEqual(compared["failing"], [f"{INVARIANTS}::invariant_b()"])

    def test_a_failure_listed_inline_and_under_failing_tests_appears_once(self):
        text = fixture("forge_fail.txt")
        self.assertEqual(text.count("test_enrollRejectsWrongDeviceKey() (gas:"), 2)
        failing = parse("forge", text, 1).compared["failing"]
        self.assertEqual(failing.count(f"{ENROLL}::test_enrollRejectsWrongDeviceKey()"), 1)

    def test_fuzz_failure_with_a_counterexample(self):
        text = (f"Ran 1 test for {ENROLL}\n"
                "[FAIL: panic: assertion failed (0x01); counterexample: calldata=0x12ab "
                "args=[115792089237316195423570985008687907853269984665640564039457584007913129639935 "
                "[1.157e77]]] testFuzz_amount(uint256) (runs: 4, μ: 0, ~: 0)\n"
                + forge_summary(0, failed=1))
        self.assertEqual(parse("forge", text, 1).compared["failing"],
                         [f"{ENROLL}::testFuzz_amount(uint256)"])

    def test_setup_failure_and_reason_with_brackets(self):
        text = (f"Ran 1 test for {ENROLL}\n"
                "[FAIL: setup failed: revert: bad [x] (y)] setUp() (gas: 0)\n"
                + forge_summary(0, failed=1))
        self.assertEqual(parse("forge", text, 1).compared["failing"], [f"{ENROLL}::setUp()"])

    def test_skipped_tests_are_counted_not_failing(self):
        text = (f"Ran 2 tests for {ENROLL}\n[PASS] test_a() (gas: 1)\n"
                "[SKIP: not on this chain] test_b() (gas: 0)\n" + forge_summary(1, skipped=1))
        compared = parse("forge", text, 0).compared
        self.assertEqual((compared["skipped"], compared["failing"]), (1, []))

    def test_ambiguous_output_is_unparsed(self):
        cases = {
            # The totals do not add up.
            "totals": "Ran 1 test suite in 1s (1s CPU time): 2 tests passed, 0 failed, 0 skipped "
                      "(3 total tests)\n",
            # A failure is counted, but no [FAIL] line names it.
            "unnamed failure": f"Ran 1 test for {ENROLL}\n" + forge_summary(1, failed=1),
            # A [FAIL] line before any suite header.
            "no suite": "[FAIL: x] test_a() (gas: 1)\n" + forge_summary(0, failed=1),
            # The same, even when the Failing tests: section names it again under a suite.
            "no suite, listed later": "[FAIL: x] test_a() (gas: 1)\n" + forge_summary(0, failed=1)
                                      + f"\nFailing tests:\nEncountered 1 failing test in {ENROLL}\n"
                                        "[FAIL: x] test_a() (gas: 1)\n",
            # A [FAIL] block that never names its test.
            "no name": f"Ran 1 test for {ENROLL}\n[FAIL: x]\n\t[Sequence]\n" + forge_summary(0, failed=1),
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                self.assertEqual(parse("forge", text, 1).compared, unparsed(1))

    def test_a_fail_block_never_takes_the_name_of_the_next_result(self):
        # Without the boundary check, this failure would be pinned on test_b, which passed.
        text = (f"Ran 2 tests for {ENROLL}\n[FAIL: x]\n[PASS] test_b() (gas: 1)\n"
                + forge_summary(1, failed=1))
        self.assertEqual(parse("forge", text, 1).compared, unparsed(1))

    def test_a_one_line_failing_invariant_adds_nothing_to_invariant_runs(self):
        text = (f"Ran 2 tests for {INVARIANTS}\n"
                "[PASS] invariant_a() (runs: 256, calls: 38400, reverts: 0)\n"
                "[FAIL: assertion failed] invariant_b() (runs: 1, calls: 150, reverts: 0)\n"
                + forge_summary(1, failed=1))
        compared = parse("forge", text, 1).compared
        self.assertEqual(compared["invariant_runs"], [256])
        self.assertEqual(compared["failing"], [f"{INVARIANTS}::invariant_b()"])


class NodeTestTest(unittest.TestCase):
    """Test case 4: TAP and the spec reporter give the same counts; the last summary wins."""

    # The passing fixtures are authenticator-core's 48-test run (D6f, #207); the failing ones have 36.
    PASSING = {"exit": 0, "tests": 48, "pass": 48, "fail": 0, "cancelled": 0, "skipped": 0,
               "todo": 0, "failing": []}
    FAILING = {"exit": 1, "tests": 36, "pass": 33, "fail": 3, "cancelled": 0, "skipped": 0,
               "todo": 0, "failing": [
                   "a replayed transfer is rejected by the contract",
                   "rejects an expired deadline",
                   "vector disable-2fa reproduces digest, summary and signature"]}

    def test_tap_passing(self):
        self.assertEqual(parse("node-test", fixture("node_test_tap_pass.txt"), 0).compared,
                         self.PASSING)

    def test_spec_reporter_passing(self):
        self.assertEqual(parse("node-test", fixture("node_test_spec_pass.txt"), 0).compared,
                         self.PASSING)

    def test_tap_failing(self):
        self.assertEqual(parse("node-test", fixture("node_test_tap_fail.txt"), 1).compared,
                         self.FAILING)

    def test_spec_reporter_failing_lists_each_failure_once(self):
        text = fixture("node_test_spec_fail.txt")
        self.assertEqual(text.count("✖ rejects an expired deadline ("), 2)
        self.assertEqual(parse("node-test", text, 1).compared, self.FAILING)

    def test_the_last_summary_wins(self):
        first = "# tests 99\n# suites 0\n# pass 99\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        for reporter in ("tap", "spec"):
            with self.subTest(reporter=reporter):
                text = first + fixture(f"node_test_{reporter}_pass.txt")
                self.assertEqual(parse("node-test", text, 0).compared, self.PASSING)

    def test_a_last_summary_never_borrows_a_count_from_an_earlier_one(self):
        first = "# tests 36\n# suites 0\n# pass 36\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        last = "# tests 36\n# suites 0\n# pass 35\n# fail 1\n# cancelled 0\n# skipped 0\n"  # no todo
        self.assertEqual(parse("node-test", first + last, 1).compared, unparsed(1))

    def test_a_count_that_is_not_a_whole_number_is_unparsed(self):
        text = "# tests 36\n# suites 0\n# pass 35.5\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(parse("node-test", text, 0).compared, unparsed(0))

    def test_tap_escapes_directives_subtests_and_cancelled_tests(self):
        # Captured from node 22.23.4 (TAP, the default when output is piped).
        text = ("TAP version 13\n"
                "# Subtest: hash \\# in name, back\\\\slash\n"
                "not ok 1 - hash \\# in name, back\\\\slash\n"
                "# Subtest: todo with reason\n"
                "not ok 2 - todo with reason # TODO later\n"
                "ok 3 - skip with reason # SKIP nope\n"
                "# Subtest: cancel me\n"
                "    not ok 1 - inner\n"
                "not ok 4 - cancel me\n"
                "# tests 5\n# suites 0\n# pass 0\n# fail 2\n# cancelled 1\n# skipped 1\n# todo 1\n"
                "# duration_ms 111.513377\n")
        spec = ("✖ hash # in name, back\\slash (0.793244ms)\n"
                "✖ todo with reason (0.126448ms) # later\n"
                "﹣ skip with reason (0.128947ms) # nope\n"
                "▶ cancel me\n"
                "  ✖ inner (0.270982ms)\n"
                "✖ cancel me (0.459278ms)\n"
                "ℹ tests 5\nℹ suites 0\nℹ pass 0\nℹ fail 2\nℹ cancelled 1\n"
                "ℹ skipped 1\nℹ todo 1\nℹ duration_ms 105.391495\n"
                "✖ failing tests:\n"
                "✖ hash # in name, back\\slash (0.793244ms)\n"
                "✖ todo with reason (0.126448ms) # later\n"
                "✖ inner (0.270982ms)\n")
        expected = {"exit": 1, "tests": 5, "pass": 0, "fail": 2, "cancelled": 1, "skipped": 1,
                    "todo": 1, "failing": ["cancel me", "hash # in name, back\\slash", "inner",
                                           "todo with reason"]}
        self.assertEqual(parse("node-test", text, 1).compared, expected)
        self.assertEqual(parse("node-test", spec, 1).compared, expected)


class E2eResultTest(unittest.TestCase):
    def test_passing_fixture(self):
        self.assertEqual(parse("e2e-result", fixture("e2e_result_pass.txt"), 0).compared,
                         {"exit": 0, "passed": 33, "failed": 0, "failing": []})

    def test_failing_fixture(self):
        self.assertEqual(parse("e2e-result", fixture("e2e_result_fail.txt"), 1).compared, {
            "exit": 1, "passed": 30, "failed": 3, "failing": [
                "a signature from a different key is rejected (succeeded)",
                "expired signature is rejected (harness error)",
                "old device (devB) no longer signs transfers (succeeded)"]})

    def test_fail_line_ids(self):
        """Test case 9: the rest of the FAIL line, trimmed; a harness error is cut after its tag."""
        cases = {
            "  FAIL x (harness error) boom": "x (harness error)",
            "  FAIL old device (devB) no longer signs transfers (succeeded)":
                "old device (devB) no longer signs transfers (succeeded)",
            "  FAIL guardian re-set with the device signature ": "guardian re-set with the device signature",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                text = f"{line}\n\nResult: 0 passed, 1 failed\n"
                self.assertEqual(parse("e2e-result", text, 1).compared["failing"], [expected])

    def test_the_last_result_line_wins(self):
        text = "Result: 1 passed, 0 failed\n" + fixture("e2e_result_pass.txt")
        self.assertEqual(parse("e2e-result", text, 0).compared["passed"], 33)

    def test_a_count_that_disagrees_with_the_fail_lines_is_unparsed(self):
        text = "  FAIL a (succeeded)\n\nResult: 32 passed, 2 failed\n"
        self.assertEqual(parse("e2e-result", text, 1).compared, unparsed(1))


class FuzzJsonTest(unittest.TestCase):
    def test_passing_fixture(self):
        result = parse("fuzz-json", fixture("fuzz_json_pass.txt"), 0)
        self.assertEqual(result.compared, {"exit": 0, "ok": True, "seed": 31})
        self.assertEqual(result.info["error"], None)
        self.assertEqual(result.info["stats"]["actions"], 300)

    def test_failing_fixture_with_last_actions(self):
        """Test case 7: the JSON object, then `last actions:` lines."""
        text = fixture("fuzz_json_fail.txt")
        self.assertIn("\nlast actions:\n", text)
        result = parse("fuzz-json", text, 1)
        self.assertEqual(result.compared, {"exit": 1, "ok": False, "seed": 32})
        self.assertIn("Locked account", result.info["error"])

    def test_compact_object(self):
        text = '{"ok": false, "seed": 32, "error": "x"}\nlast actions:\n#1 enroll\n'
        self.assertEqual(parse("fuzz-json", text, 1).compared, {"exit": 1, "ok": False, "seed": 32})

    def test_two_result_objects_are_ambiguous(self):
        text = fixture("fuzz_json_pass.txt") + fixture("fuzz_json_pass.txt")
        self.assertEqual(parse("fuzz-json", text, 0).compared, unparsed(0))

    def test_json_nested_too_deeply_to_decode_is_unparsed_not_a_crash(self):
        text = '{"ok": true, "seed": 31, "x": ' + "[" * 100_000 + "]" * 100_000 + "}\n"
        self.assertEqual(parse("fuzz-json", text, 0).compared, unparsed(0))


class SolcCompileTest(unittest.TestCase):
    def test_passing_fixture(self):
        result = parse("solc-compile", fixture("solc_compile_pass.txt"), 0)
        self.assertEqual(result.compared, {"exit": 0, "errors": 0})
        self.assertEqual(result.info, {"warnings": 0, "bytecode_bytes": 22194})

    def test_failing_fixture(self):
        result = parse("solc-compile", fixture("solc_compile_fail.txt"), 0)
        self.assertEqual(result.compared, {"exit": 0, "errors": 1})
        self.assertEqual(result.info, {"warnings": 0})

    def test_two_errors_lines_are_ambiguous(self):
        text = "errors: 0 warnings: 0\nerrors: 1 warnings: 0\n"
        self.assertEqual(parse("solc-compile", text, 0).compared, unparsed(0))


class CargoTest(unittest.TestCase):
    """Test case 5: every `test result:` line is summed."""

    def test_six_result_lines_sum_to_twenty_one(self):
        text = fixture("cargo_pass.txt")
        self.assertEqual(text.count("test result: "), 6)
        result = parse("cargo", text, 0)
        self.assertEqual(result.compared,
                         {"exit": 0, "passed": 21, "failed": 0, "ignored": 0, "failing": []})
        self.assertEqual(result.info, {"targets": 6, "measured": 0, "filtered_out": 0})

    def test_failed_lines_add_their_failures(self):
        self.assertEqual(parse("cargo", fixture("cargo_fail.txt"), 101).compared, {
            "exit": 101, "passed": 6, "failed": 3, "ignored": 0, "failing": [
                "format_units_matches_ethers",
                "positive_vectors_match_digest_summary_and_signature",
                "signatures_are_low_s_and_use_v_27_or_28"]})

    def test_a_count_that_disagrees_with_the_failed_lines_is_unparsed(self):
        text = ("test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; "
                "finished in 0.00s\n")
        self.assertEqual(parse("cargo", text, 101).compared, unparsed(101))


class KotlinTest(unittest.TestCase):
    def test_passing_fixture(self):
        self.assertEqual(parse("kotlin", fixture("kotlin_pass.txt"), 0).compared,
                         {"exit": 0, "passed": 73, "failed": 0, "failing": []})

    def test_failing_fixture(self):
        self.assertEqual(parse("kotlin", fixture("kotlin_fail.txt"), 1).compared, {
            "exit": 1, "passed": 39, "failed": 2, "failing": [
                "disable-2fa summary got [Disable two-factor protection, Account: "
                "0x00000000000000000000000000000000000000a1, New device 0x0000…]",
                "formatUnits 1.5"]})

    def test_the_last_summary_wins(self):
        text = "passed=1 failed=0\n" + fixture("kotlin_pass.txt")
        self.assertEqual(parse("kotlin", text, 0).compared["passed"], 73)

    def test_a_count_that_disagrees_with_the_fail_lines_is_unparsed(self):
        text = "FAIL formatUnits 1.5 \npassed=39 failed=2\n"
        self.assertEqual(parse("kotlin", text, 1).compared, unparsed(1))


class XctestTest(unittest.TestCase):
    def test_passing_fixture(self):
        self.assertEqual(parse("xctest", fixture("xctest_pass.txt"), 0).compared, {
            "exit": 0, "executed": 7, "failures": 0, "unexpected": 0, "failing": []})

    def test_failing_fixture(self):
        self.assertEqual(parse("xctest", fixture("xctest_fail.txt"), 1).compared, {
            "exit": 1, "executed": 7, "failures": 2, "unexpected": 0, "failing": [
                "-[TwoFactorAuthenticatorTests.VectorTests testPositiveVectors]"]})

    def test_the_all_tests_line_wins_over_the_per_suite_lines(self):
        """Test case 6: the last `Executed` line is the "All tests" suite."""
        text = fixture("xctest_pass.txt")
        self.assertIn("Executed 4 tests", text)
        self.assertIn("Executed 3 tests", text)
        self.assertEqual(parse("xctest", text, 0).compared["executed"], 7)

    def test_linux_names_and_singular_forms(self):
        text = ("Test Case 'HelperTests.testFormatUnits' failed (0.002 seconds)\n"
                "\t Executed 1 test, with 1 failure (1 unexpected) in 0.002 (0.002) seconds\n")
        self.assertEqual(parse("xctest", text, 1).compared, {
            "exit": 1, "executed": 1, "failures": 1, "unexpected": 1,
            "failing": ["HelperTests.testFormatUnits"]})

    def test_a_summary_with_skipped_tests_is_unparsed(self):
        # `compared` has no skip count, so a skipped test must not look like a pass.
        text = "\t Executed 7 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.1 (0.1) seconds\n"
        self.assertEqual(parse("xctest", text, 0).compared, unparsed(0))

    def test_a_skip_in_the_last_summary_is_not_hidden_by_an_earlier_suite_line(self):
        text = ("Test Suite 'HelperTests' passed at 2026-11-18 10:00:00.010.\n"
                "\t Executed 4 tests, with 0 failures (0 unexpected) in 0.004 (0.005) seconds\n"
                "Test Suite 'VectorTests' passed at 2026-11-18 10:00:00.020.\n"
                "\t Executed 3 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.003 (0.004) seconds\n"
                "Test Suite 'All tests' passed at 2026-11-18 10:00:00.021.\n"
                "\t Executed 7 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.007 (0.009) seconds\n")
        self.assertEqual(parse("xctest", text, 0).compared, unparsed(0))


class ConsoleE2eTest(unittest.TestCase):
    """Test case 8."""

    def test_seven_pass_lines_and_e2e_passed(self):
        # Real `npm run e2e` output (#34): 6 results, then the flow line. The npm header and
        # ganache's µWS warning count as neither PASS nor FAIL.
        self.assertEqual(parse("console-e2e", fixture("console_e2e_pass.txt"), 0).compared, {
            "exit": 0, "pass_lines": 7, "fail_lines": 0, "verdict": "PASSED", "failing": []})

    def test_a_fail_line_with_e2e_failed(self):
        # pass_lines + fail_lines is 7, as in every run that reaches a PASSED or FAILED verdict.
        self.assertEqual(parse("console-e2e", fixture("console_e2e_fail.txt"), 1).compared, {
            "exit": 1, "pass_lines": 6, "fail_lines": 1, "verdict": "FAILED", "failing": [
                "disable: the account is Locked on chain Expected values to be strictly equal:"]})

    def test_e2e_error(self):
        self.assertEqual(parse("console-e2e", fixture("console_e2e_error.txt"), 1).compared, {
            "exit": 1, "pass_lines": 0, "fail_lines": 0, "verdict": "ERROR", "failing": []})

    def test_two_verdicts_are_ambiguous(self):
        text = "E2E PASSED\nE2E FAILED\n"
        self.assertEqual(parse("console-e2e", text, 1).compared, unparsed(1))


SAFETY = ["echidna_delay_bounded", "echidna_holders_within_supply", "echidna_no_early_execution",
          "echidna_only_guardian_proposes", "echidna_only_owner_or_backup_cancels",
          "echidna_plain_transfer_disabled", "echidna_roles_distinct", "echidna_supply_constant",
          "echidna_wallet_veto_cap"]
REACH = ["echidna_reach_backup_veto", "echidna_reach_recovery_executes",
         "echidna_reach_wallet_veto_cap"]


def echidna_report(passing=(), failed=(), seed=7):
    """Echidna's final text report: one line per property, a call sequence after each failure."""
    text = ""
    for name in passing:
        text += f"{name}: passing\n"
    for name in failed:
        text += (f"{name}: failed!\U0001f4a5  \n  Call sequence:\n"
                 "    EchidnaTwoFactor.guardianPropose(0) from: 0x0000000000000000000000000000000000010000"
                 " Time delay: 1 seconds Block delay: 1\n\n")
    return (text + "\nUnique instructions: 9639\nUnique codehashes: 3\nCorpus size: 7\n"
            f"Seed: {seed}\nTotal calls: 50000\n")


class EchidnaTest(unittest.TestCase):
    """#23, test case 1: the `echidna` parser reads the final report's property lines."""

    def test_passing_fixture(self):
        # Real Echidna 2.4.0 output (#23's first nightly run): 9 safety properties pass, and the
        # 3 reach properties fail by design, each with its reason, call sequence and traces.
        # Echidna exits 1 because of them, so `exit` is in `info`, with the seed and the calls.
        result = parse("echidna", fixture("echidna_pass.txt"), 1)
        self.assertEqual(result.compared, {"passing": SAFETY, "failed": REACH})
        self.assertEqual(result.info, {"exit": 1, "seed": 3139975612405956961, "calls": 50000})

    def test_failing_fixture(self):
        # A safety property falsified, and a reach property never reached.
        result = parse("echidna", fixture("echidna_fail.txt"), 1)
        self.assertEqual(result.compared, {
            "passing": sorted(set(SAFETY) - {"echidna_no_early_execution"}
                              | {"echidna_reach_wallet_veto_cap"}),
            "failed": ["echidna_no_early_execution", "echidna_reach_backup_veto",
                       "echidna_reach_recovery_executes"]})
        self.assertEqual(result.info, {"exit": 1, "seed": 1048576, "calls": 50000})

    def test_exit_is_in_info_not_in_compared(self):
        text = echidna_report(SAFETY, REACH)
        for code in (0, 1, 2):
            with self.subTest(exit=code):
                result = parse("echidna", text, code)
                self.assertEqual(result.compared, {"passing": SAFETY, "failed": REACH})
                self.assertEqual(result.info["exit"], code)
                self.assertNotIn("exit", result.compared)

    def test_a_run_that_stopped_before_the_report_is_unparsed(self):
        report = fixture("echidna_pass.txt")
        before = report[:report.index("echidna_supply_constant: passing")]
        self.assertIn("falsified!", before)  # events name properties, but are not the report
        for text in ["", before,
                     "[2026-11-19 02:44:01.12] Compiling `.`... \n"
                     "Error: Error running forge build\n"]:
            with self.subTest(text=text[-60:]):
                self.assertEqual(parse("echidna", text, 1).compared, unparsed(1))

    def test_ansi_escapes_are_stripped(self):
        coloured = (fixture("echidna_pass.txt")
                    .replace(": passing", ": \x1b[32mpassing\x1b[0m")
                    .replace("echidna_reach_", "\x1b[1mechidna_reach_"))
        self.assertEqual(parse("echidna", coloured, 1).compared,
                         parse("echidna", fixture("echidna_pass.txt"), 1).compared)

    def test_a_status_not_seen_in_a_real_log_is_unparsed(self):
        for status in ["could not evaluate \u2623", " passed! \U0001f389", "max value: 3", "", "FUZZING"]:
            with self.subTest(status=status):
                text = echidna_report(SAFETY[1:], REACH) + f"{SAFETY[0]}: {status}\n"
                self.assertEqual(parse("echidna", text, 1).compared, unparsed(1))

    def test_a_property_listed_twice_is_unparsed(self):
        for text in [echidna_report(SAFETY, REACH) + echidna_report(SAFETY, REACH),
                     echidna_report(SAFETY, REACH + [SAFETY[0]])]:
            with self.subTest(text=text[-40:]):
                self.assertEqual(parse("echidna", text, 1).compared, unparsed(1))

    def test_call_sequences_and_indented_lines_are_not_properties(self):
        text = echidna_report(SAFETY, REACH).replace(
            "  Call sequence:\n", "  Call sequence:\n    echidna_supply_constant: passing\n", 1)
        self.assertEqual(parse("echidna", text, 1).compared, {"passing": SAFETY, "failed": REACH})

    def test_lists_are_sorted_and_the_seed_and_calls_are_optional(self):
        text = echidna_report(reversed(SAFETY), reversed(REACH))
        self.assertEqual(parse("echidna", text, 1).info, {"exit": 1, "seed": 7, "calls": 50000})
        text = text.replace("Seed: 7\n", "").replace("Total calls: 50000\n", "")
        result = parse("echidna", text, 1)
        self.assertEqual(result.compared, {"passing": SAFETY, "failed": REACH})
        self.assertEqual(result.info, {"exit": 1})

    def test_worker_events_and_their_call_sequences_are_not_the_report(self):
        # Echidna 2.4 prints each falsification as it happens, with an unindented call sequence.
        events = ("[2026-11-19 14:23:00.27] [Worker 1] Test echidna_supply_constant falsified!\n"
                  "  Call sequence:\nEchidnaTwoFactor.griefCycle(154) from: 0x0000000000000000000000"
                  "000000000000020000 Time delay: 903966 seconds Block delay: 910\n\n")
        self.assertEqual(parse("echidna", events, 1).compared, unparsed(1))
        self.assertEqual(parse("echidna", events + echidna_report(SAFETY, REACH), 1).compared,
                         {"passing": SAFETY, "failed": REACH})


MUTANT = {"E1": "E1 enroll without device signature check",
          "E2": "E2 guardian/authenticator collision allowed at enroll",
          "E6": "E6 secureTransfer lock check removed (defense in depth: _authorize still reverts)"}


class MutantsTest(unittest.TestCase):
    """#23, test case 2: the `mutants` parser reads run_mutants.py's result lines."""

    def test_six_result_lines(self):
        result = parse("mutants", fixture("mutants_pass.txt"), 0)
        self.assertEqual(result.compared, {"exit": 0, "killed": ["E1", "E2", "E3", "E4", "E5"],
                                           "survived": ["E6"], "skipped": []})
        # S1.3c's PR run (#40): the retargeted E1 is killed by the enroll tests that reject a
        # signature from another key, and by the invariant on unauthorized enrollment.
        self.assertEqual(result.info["killed_by"]["E1"],
                         "invariant_noUnauthorizedEnrollment, test_coverageReport, "
                         "test_enrollRejectsChangedRoles, test_enrollRejectsOtherSubmitter, "
                         "test_enrollRejectsWrongDeviceKey")
        self.assertEqual(sorted(result.info["killed_by"]), ["E1", "E2", "E3", "E4", "E5"])
        self.assertEqual(result.info["pattern_counts"], {})

    def test_real_output_on_the_canonical_token(self):
        # #23's first nightly run: E1's pattern is not in the canonical token, so the runner
        # skipped it; E2 to E5 were killed, and E6 survived.
        result = parse("mutants", fixture("mutants_fail.txt"), 0)
        self.assertEqual(result.compared, {"exit": 0, "killed": ["E2", "E3", "E4", "E5"],
                                           "survived": ["E6"], "skipped": ["E1"]})
        self.assertEqual(result.info["pattern_counts"], {"E1": 0})
        self.assertEqual(result.info["killed_by"]["E2"], "test_enrollRejectsGuardianIsAccount")
        self.assertEqual(sorted(result.info["killed_by"]), ["E2", "E3", "E4", "E5"])

    def test_a_skipped_pattern(self):
        # The runner skips a mutant whose pattern does not occur exactly once in the token.
        for count in (0, 2):
            with self.subTest(count=count):
                text = (f"{MUTANT['E1']}: pattern count {count}, skipped\n"
                        f"KILLED   {MUTANT['E2']} by test_enrollRejectsRoleCollision\n"
                        f"SURVIVED {MUTANT['E6']} \n")
                result = parse("mutants", text, 0)
                self.assertEqual(result.compared, {"exit": 0, "killed": ["E2"],
                                                   "survived": ["E6"], "skipped": ["E1"]})
                self.assertEqual(result.info["pattern_counts"], {"E1": count})

    def test_no_result_lines_is_unparsed(self):
        for text in ["", "Traceback (most recent call last):\n  File \"run_mutants.py\"\n"
                         "FileNotFoundError: [Errno 2] No such file or directory: 'forge'\n"]:
            with self.subTest(text=text[-40:]):
                self.assertEqual(parse("mutants", text, 1).compared, unparsed(1))

    def test_a_kill_by_timeout_names_no_test(self):
        text = f"KILLED   {MUTANT['E2']} by \n"
        result = parse("mutants", text, 0)
        self.assertEqual(result.compared["killed"], ["E2"])
        self.assertEqual(result.info["killed_by"], {"E2": ""})

    def test_a_mutant_with_two_results_is_unparsed(self):
        for second in [f"SURVIVED {MUTANT['E2']} \n", f"KILLED   {MUTANT['E2']} by test_b\n",
                       f"{MUTANT['E2']}: pattern count 0, skipped\n"]:
            with self.subTest(second=second):
                text = f"KILLED   {MUTANT['E2']} by test_a\n" + second
                self.assertEqual(parse("mutants", text, 0).compared, unparsed(0))

    def test_a_result_line_without_a_mutant_id_is_unparsed(self):
        for line in ["KILLED   guardian collision by test_a\n", "SURVIVED \n", "KILLED\n"]:
            with self.subTest(line=line):
                text = f"KILLED   {MUTANT['E2']} by test_a\n" + line
                self.assertEqual(parse("mutants", text, 0).compared, unparsed(0))

    def test_ids_are_sorted_and_the_exit_code_is_compared(self):
        text = (f"SURVIVED {MUTANT['E6']} \nKILLED   {MUTANT['E2']} by t\n"
                f"KILLED   {MUTANT['E1']} by t\n")
        self.assertEqual(parse("mutants", text, 1).compared,
                         {"exit": 1, "killed": ["E1", "E2"], "survived": ["E6"], "skipped": []})

    def test_ansi_escapes_are_stripped(self):
        coloured = fixture("mutants_pass.txt").replace("KILLED", "\x1b[32mKILLED\x1b[0m")
        self.assertEqual(parse("mutants", coloured, 0).compared,
                         parse("mutants", fixture("mutants_pass.txt"), 0).compared)


class FailingIdsTest(unittest.TestCase):
    """Test case 9: every passing fixture gives `failing: []`."""

    PASSING = {"forge": "forge_pass.txt", "node-test": "node_test_tap_pass.txt",
               "e2e-result": "e2e_result_pass.txt", "cargo": "cargo_pass.txt",
               "kotlin": "kotlin_pass.txt", "xctest": "xctest_pass.txt",
               "console-e2e": "console_e2e_pass.txt"}

    def test_every_passing_fixture_has_no_failing_tests(self):
        for name, path in self.PASSING.items():
            with self.subTest(parser=name):
                self.assertEqual(parse(name, fixture(path), 0).compared["failing"], [])

    def test_parsers_that_name_no_tests_have_no_failing_key(self):
        # echidna and mutants name every property and mutant in their own lists instead (#23).
        for name, path in {"fuzz-json": "fuzz_json_pass.txt",
                           "solc-compile": "solc_compile_pass.txt",
                           "echidna": "echidna_pass.txt",
                           "mutants": "mutants_pass.txt"}.items():
            with self.subTest(parser=name):
                self.assertNotIn("failing", parse(name, fixture(path), 0).compared)
        self.assertNotIn("failing", parse("exit-only", "", 0).compared)

    def test_failing_ids_are_sorted_and_distinct(self):
        failing = {"forge": ("forge_fail.txt", 1), "node-test": ("node_test_spec_fail.txt", 1),
                   "e2e-result": ("e2e_result_fail.txt", 1), "cargo": ("cargo_fail.txt", 101),
                   "kotlin": ("kotlin_fail.txt", 1), "xctest": ("xctest_fail.txt", 1),
                   "console-e2e": ("console_e2e_fail.txt", 1)}
        for name, (path, code) in failing.items():
            with self.subTest(parser=name):
                ids = parse(name, fixture(path), code).compared["failing"]
                self.assertTrue(ids)
                self.assertEqual(ids, sorted(set(ids)))


if __name__ == "__main__":
    unittest.main()
