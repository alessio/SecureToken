"""The committed registry, tools/ci/baselines.json (spec #22, "Registry"; the table on #5).

It loads, holds exactly the stated jobs with exactly these `expect` values (`failing: []` wherever
the parser names failing tests), and exactly the known gaps that are still open: those registered
on #5's first CI run, less the `console-e2e` gap, which #34 removed as a registry miscount. S1.3b
(#23) adds the seven nightly jobs: `echidna`, `mutants` and `fuzz-long-1` to `fuzz-long-5`. Its
first run registered a `mutants` gap (#37), which S1.3c (#40) removed once its retargeted E1 was
killed. Each job's `source` is a file in the repository. Every passing fixture parses to its job's
`expect`, so the parsers and the registry agree on every key.

Changing an `expect` or a gap here needs the decision that tools/ci/README.md requires (policy
rule 5).
"""
import unittest
from pathlib import Path

from cicheck.parsers import parse
from cicheck.registry import load

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
REGISTRY = TOOL_DIR / "baselines.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def forge(passed, runs):
    return {"exit": 0, "passed": passed, "failed": 0, "skipped": 0, "invariant_runs": runs,
            "failing": []}


def node(tests):
    return {"exit": 0, "tests": tests, "pass": tests, "fail": 0, "cancelled": 0, "skipped": 0,
            "todo": 0, "failing": []}


def cargo(passed):
    return {"exit": 0, "passed": passed, "failed": 0, "ignored": 0, "failing": []}


EXPECTED = {
    "contracts": ("forge", forge(42, [256])),
    "enterprise": ("forge", forge(12, [])),
    "migration": ("forge", forge(18, [128])),
    "pending-enroll": ("forge", forge(23, [128])),
    "e2e-js-compile": ("solc-compile", {"exit": 0, "errors": 0}),
    "e2e-js": ("e2e-result", {"exit": 0, "passed": 33, "failed": 0, "failing": []}),
    "fuzz-31": ("fuzz-json", {"exit": 0, "ok": True, "seed": 31}),
    "fuzz-32": ("fuzz-json", {"exit": 0, "ok": True, "seed": 32}),
    "fuzz-33": ("fuzz-json", {"exit": 0, "ok": True, "seed": 33}),
    "authenticator-core": ("node-test", node(46)),
    "console": ("node-test", node(43)),
    "console-abi": ("exit-only", {"exit": 0}),
    "test-chain": ("node-test", node(25)),
    "contracts-script": ("forge", forge(67, [])),
    "script-dry-run": ("node-test", node(49)),
    "console-e2e": ("console-e2e", {"exit": 0, "pass_lines": 7, "fail_lines": 0,
                                    "verdict": "PASSED", "failing": []}),
    "ports-rust": ("cargo", cargo(14)),
    "ports-rust-msrv": ("cargo", cargo(14)),
    "ports-kotlin": ("kotlin", {"exit": 0, "passed": 41, "failed": 0, "failing": []}),
    "ports-swift": ("xctest", {"exit": 0, "executed": 7, "failures": 0, "unexpected": 0,
                               "failing": []}),
    # P3.0 (#122). Each Wave 1 spec raises only its own row; the comment lines keep those edits apart.
    # P3.A1
    "console-contract": ("node-test", node(23)),
    # P3.B1
    "mobile-poc-vault": ("node-test", node(13)),
    # P3.B2
    "mobile-poc-qr": ("node-test", node(10)),
    # P3.C1
    "fuzz-scenarios-core": ("node-test", node(6)),
    # P3.C2
    "fuzz-scenarios-flows": ("node-test", node(6)),
    # P3.D1
    "poc-e2e": ("node-test", node(18)),
    # P3.D2
    "poc-bundle": ("node-test", node(7)),
    # The nightly jobs (#23). Echidna's exit code is non-zero by design, so it is not compared.
    "echidna": ("echidna", {
        "passing": ["echidna_delay_bounded", "echidna_holders_within_supply",
                    "echidna_no_early_execution", "echidna_only_guardian_proposes",
                    "echidna_only_owner_or_backup_cancels", "echidna_plain_transfer_disabled",
                    "echidna_roles_distinct", "echidna_supply_constant", "echidna_wallet_veto_cap"],
        "failed": ["echidna_reach_backup_veto", "echidna_reach_recovery_executes",
                   "echidna_reach_wallet_veto_cap"]}),
    "mutants": ("mutants", {"exit": 0, "killed": ["E1", "E2", "E3", "E4", "E5"],
                            "survived": ["E6"], "skipped": []}),
    **{f"fuzz-long-{seed}": ("fuzz-json", {"exit": 0, "ok": True, "seed": seed})
       for seed in range(1, 6)},
}

# Each passing fixture, and the job whose stated baseline it meets.
PASSING_FIXTURES = {
    "forge_pass.txt": "contracts",
    "forge_pass_migration.txt": "migration",
    "forge_pass_pending_enroll.txt": "pending-enroll",
    "solc_compile_pass.txt": "e2e-js-compile",
    "e2e_result_pass.txt": "e2e-js",
    "fuzz_json_pass.txt": "fuzz-31",
    "node_test_tap_pass.txt": "authenticator-core",
    "node_test_spec_pass.txt": "authenticator-core",
    "console_e2e_pass.txt": "console-e2e",
    "cargo_pass.txt": "ports-rust",
    "kotlin_pass.txt": "ports-kotlin",
    "xctest_pass.txt": "ports-swift",
    "echidna_pass.txt": "echidna",
    "mutants_pass.txt": "mutants",
}

# A fixture's exit code, where a passing run does not exit 0: Echidna's reach properties fail.
EXIT_CODES = {"echidna_pass.txt": 1}


class CommittedRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load(REGISTRY)

    def test_the_stated_jobs_with_exactly_these_expect_values(self):
        self.assertEqual(sorted(self.registry.jobs), sorted(EXPECTED))
        for job, (parser, expect) in EXPECTED.items():
            with self.subTest(job=job):
                self.assertEqual(self.registry.jobs[job].parser, parser)
                self.assertEqual(self.registry.jobs[job].expect, expect)

    def test_the_known_gaps(self):
        # #5's first-run procedure registered two gaps, each observed twice on the same commit,
        # each with its bug: console-e2e (#32) and ports-swift (#33). #34 removed the console-e2e
        # gap: it was a registry miscount (e2e.mjs always prints 7 PASS or FAIL lines once it
        # reaches a PASSED or FAILED verdict), not a suite defect, so the job's expect is now 7.
        # #23's first nightly run registered one more, mutants (#37): E1's pattern was absent
        # from the canonical token, so E1 was skipped. S1.3c (#40) retargeted E1 to enroll's
        # device-signature check; its PR's run killed E1 (GAP_FIXED), and it removed the gap.
        gaps = {job: (gap.issue, gap.observed) for job, gap in self.registry.known_gaps.items()}
        self.assertEqual(gaps, {
            "ports-swift": (33, {"exit": 1, "unparsed": True}),
        })

    def test_the_nightly_jobs_state_their_claims(self):
        jobs = self.registry.jobs
        self.assertIn("All 9 safety properties pass", jobs["echidna"].stated)
        self.assertIn("echidna_reach_", jobs["echidna"].stated)
        self.assertIn("E6 survives", jobs["mutants"].stated)
        for job in ("echidna", "mutants"):
            self.assertEqual(jobs[job].source, "docs/secure-erc20-README.md")
        for seed in range(1, 6):
            with self.subTest(seed=seed):
                self.assertEqual(jobs[f"fuzz-long-{seed}"].source, "packages/e2e-js/package.json")
                self.assertIn("node fuzz.js run $s 500", jobs[f"fuzz-long-{seed}"].stated)

    def test_every_source_is_a_file_in_the_repository(self):
        for job, entry in self.registry.jobs.items():
            with self.subTest(job=job):
                self.assertTrue((REPO_ROOT / entry.source).is_file(), entry.source)

    def test_every_passing_fixture_meets_its_job(self):
        for name, job in PASSING_FIXTURES.items():
            with self.subTest(fixture=name):
                text = (FIXTURES / name).read_text(encoding="utf-8")
                compared = parse(self.registry.jobs[job].parser, text,
                                 EXIT_CODES.get(name, 0)).compared
                self.assertEqual(compared, self.registry.jobs[job].expect)


if __name__ == "__main__":
    unittest.main()
