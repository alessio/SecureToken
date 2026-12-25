"""The run_suite.py command line (spec #22, "CLI"), with a temporary registry.

    run_suite.py <job-id> [--cwd DIR] [--registry PATH] [--log PATH] -- <command> [args...]

It runs the command without a shell, echoes its combined output as it arrives, then parses,
judges and reports. `--log` also writes the suite's output to a file as it arrives, for a job
that uploads it (the nightly `mutants` job, #23). Exit codes: 0 for MEETS or KNOWN_GAP; 1 for
MISSED, GAP_CHANGED or GAP_FIXED; 2 for an unknown job, an unusable registry, `--cwd` or `--log`,
or no command. A command that cannot start is a result (`exit` 127, unparsed), not a crash.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from cicheck.run_cli import run

SCRIPT = Path(__file__).resolve().parents[1] / "run_suite.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PY = sys.executable

E2E_EXPECT = {"exit": 0, "passed": 2, "failed": 0, "failing": []}
SWIFT_EXPECT = {"exit": 0, "executed": 7, "failures": 0, "unexpected": 0, "failing": []}
# The committed `mutants` expect, and the #37 gap's `observed` (#40 removed it): E1 skipped.
MUTANTS_EXPECT = {"exit": 0, "killed": ["E1", "E2", "E3", "E4", "E5"], "survived": ["E6"],
                  "skipped": []}
MUTANTS_37 = {"exit": 0, "killed": ["E2", "E3", "E4", "E5"], "survived": ["E6"], "skipped": ["E1"]}


def print_command(*lines, exit_code=0):
    """A python3 -c command that prints `lines` and exits with `exit_code`."""
    body = "".join(f"print({line!r});" for line in lines)
    return [PY, "-c", f"import sys;{body}sys.exit({exit_code})"]


class RunSuiteCliTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.dir = Path(self._dir.name)
        self.registry_data = {
            "version": 1,
            "jobs": {
                "e2e-js": {"parser": "e2e-result", "expect": E2E_EXPECT, "stated": "2 of 2 pass",
                           "source": "docs/secure-erc20-README.md"},
                "ports-swift": {"parser": "xctest", "expect": SWIFT_EXPECT,
                                "stated": "VectorTests and HelperTests must pass",
                                "source": "ports/swift/README.md"},
                "here": {"parser": "exit-only", "expect": {"exit": 0}, "stated": "runs",
                         "source": "README.md"},
            },
            "known_gaps": {},
        }

    def registry(self):
        path = self.dir / "baselines.json"
        path.write_text(json.dumps(self.registry_data), encoding="utf-8")
        return str(path)

    def run_cli(self, *args, env=None):
        full_env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        full_env.update(env or {})
        return subprocess.run([PY, str(SCRIPT), *args], capture_output=True, text=True,
                              errors="replace", env=full_env, timeout=60)

    def test_a_matching_command_meets(self):
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("  PASS a", "  PASS b", "", "Result: 2 passed, 0 failed"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("  PASS a\n", proc.stdout)  # the suite's own output is echoed
        self.assertIn('BASELINE e2e-js: MEETS | expected {"exit": 0, "failed": 0, "failing": [], '
                      '"passed": 2} | observed {"exit": 0, "failed": 0, "failing": [], '
                      '"passed": 2} | info {}', proc.stdout)
        self.assertNotIn("::error", proc.stdout)

    def test_a_missed_baseline_exits_1_with_an_error(self):
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("  PASS a", "Result: 1 passed, 0 failed"))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("BASELINE e2e-js: MISSED", proc.stdout)
        self.assertIn("::error title=Baseline missed (e2e-js)::", proc.stdout)

    def test_a_registered_precise_gap_exits_0_with_a_warning_that_lists_the_failing_ids(self):
        self.registry_data["known_gaps"]["e2e-js"] = {
            "issue": 31, "reason": "r",
            "observed": {"exit": 1, "passed": 1, "failed": 1, "failing": ["b (succeeded)"]}}
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("  PASS a", "  FAIL b (succeeded)",
                                           "Result: 1 passed, 1 failed", exit_code=1))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("BASELINE e2e-js: KNOWN_GAP", proc.stdout)
        self.assertIn("::warning title=Known gap #31 (e2e-js)::", proc.stdout)
        warning = [l for l in proc.stdout.splitlines() if l.startswith("::warning")][0]
        self.assertIn("b (succeeded)", warning)
        self.assertNotIn("coarse", warning)

    def test_a_registered_coarse_gap_says_coarse(self):
        self.registry_data["known_gaps"]["ports-swift"] = {
            "issue": 28, "reason": "the port does not build",
            "observed": {"exit": 1, "unparsed": True}}
        proc = self.run_cli("ports-swift", "--registry", self.registry(), "--",
                            *print_command("error: emit-module command failed", exit_code=1))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        warning = [l for l in proc.stdout.splitlines() if l.startswith("::warning")][0]
        self.assertIn("#28", warning)
        self.assertIn("coarse", warning)

    def test_a_registered_mutants_gap_like_37_names_the_mutant_and_is_not_coarse(self):
        # #41, test case 5: policy rule 2, as amended by decision 3 on #37.
        self.registry_data["jobs"]["mutants"] = {
            "parser": "mutants", "expect": MUTANTS_EXPECT, "stated": "E1-E5 killed. E6 survives",
            "source": "docs/secure-erc20-README.md"}
        self.registry_data["known_gaps"]["mutants"] = {
            "issue": 37, "reason": "E1's pattern does not occur in the token, so it is skipped",
            "observed": MUTANTS_37}
        # The runner's six lines from #23's first nightly run: E1 skipped.
        lines = (FIXTURES / "mutants_fail.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 6)
        summary = self.dir / "summary.md"
        proc = self.run_cli("mutants", "--registry", self.registry(), "--",
                            *print_command(*lines), env={"GITHUB_STEP_SUMMARY": str(summary)})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("BASELINE mutants: KNOWN_GAP", proc.stdout)
        warnings = [l for l in proc.stdout.splitlines() if l.startswith("::warning")]
        self.assertEqual(len(warnings), 1, proc.stdout)
        self.assertTrue(warnings[0].startswith("::warning title=Known gap #37 (mutants)::"),
                        warnings[0])
        self.assertIn("E1 (expected killed, observed skipped)", warnings[0])
        self.assertNotIn("coarse", warnings[0])
        self.assertIn("precise, 1 differing", summary.read_text(encoding="utf-8"))

    def test_a_fixed_gap_exits_1(self):
        self.registry_data["known_gaps"]["e2e-js"] = {
            "issue": 31, "reason": "r",
            "observed": {"exit": 1, "passed": 1, "failed": 1, "failing": ["b (succeeded)"]}}
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("Result: 2 passed, 0 failed"))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("BASELINE e2e-js: GAP_FIXED", proc.stdout)
        self.assertIn("remove the gap, and close or update #31", proc.stdout)

    def test_a_changed_gap_exits_1(self):
        self.registry_data["known_gaps"]["e2e-js"] = {
            "issue": 31, "reason": "r",
            "observed": {"exit": 1, "passed": 1, "failed": 1, "failing": ["b (succeeded)"]}}
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("  FAIL a (succeeded)", "Result: 1 passed, 1 failed",
                                           exit_code=1))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("BASELINE e2e-js: GAP_CHANGED", proc.stdout)

    def test_an_unknown_job_exits_2(self):
        proc = self.run_cli("e2e-ts", "--registry", self.registry(), "--", *print_command("x"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("e2e-ts", proc.stderr)
        self.assertNotIn("BASELINE", proc.stdout)

    def test_no_command_exits_2(self):
        for args in (["e2e-js", "--registry", self.registry(), "--"],
                     ["e2e-js", "--registry", self.registry()]):
            with self.subTest(args=args[-1]):
                self.assertEqual(self.run_cli(*args).returncode, 2)

    def test_an_unusable_registry_exits_2(self):
        bad = self.dir / "bad.json"
        bad.write_text('{"version": 2, "jobs": {}, "known_gaps": {}}', encoding="utf-8")
        for path in (str(bad), str(self.dir / "missing.json")):
            with self.subTest(path=path):
                proc = self.run_cli("e2e-js", "--registry", path, "--", *print_command("x"))
                self.assertEqual(proc.returncode, 2)

    def test_a_command_that_does_not_exist_is_an_unparsed_127(self):
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            str(self.dir / "no-such-command"), "--flag")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn('BASELINE e2e-js: MISSED | expected', proc.stdout)
        self.assertIn('observed {"exit": 127, "unparsed": true}', proc.stdout)

    def test_output_is_echoed_as_it_arrives(self):
        command = [PY, "-c", "import time; print('early', flush=True); time.sleep(1); "
                             "print('late', flush=True)"]
        proc = subprocess.Popen([PY, str(SCRIPT), "here", "--registry", self.registry(), "--",
                                 *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)
        seen = {}
        for line in proc.stdout:
            seen.setdefault(line.strip(), time.monotonic())
        self.assertEqual(proc.wait(timeout=60), 0)
        self.assertIn("early", seen)
        self.assertIn("late", seen)
        self.assertGreaterEqual(seen["late"] - seen["early"], 0.5)

    def test_stderr_is_captured_with_stdout(self):
        command = [PY, "-c", "import sys; print('  PASS a'); print('  PASS b', file=sys.stderr);"
                             "print('Result: 2 passed, 0 failed', file=sys.stderr)"]
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--", *command)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_the_step_summary_gains_a_line(self):
        summary = self.dir / "summary.md"
        summary.write_text("# earlier step\n", encoding="utf-8")
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--",
                            *print_command("Result: 1 passed, 0 failed"),
                            env={"GITHUB_STEP_SUMMARY": str(summary)})
        self.assertEqual(proc.returncode, 1)
        lines = summary.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "# earlier step")
        self.assertEqual(len(lines), 2)
        self.assertIn("e2e-js", lines[1])
        self.assertIn("MISSED", lines[1])

    def test_cwd_runs_the_command_in_that_directory(self):
        work = self.dir / "work"
        work.mkdir()
        (work / "marker").write_text("x", encoding="utf-8")
        command = [PY, "-c", "import os, sys; sys.exit(0 if os.path.exists('marker') else 3)"]
        proc = self.run_cli("here", "--cwd", str(work), "--registry", self.registry(), "--",
                            *command)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("BASELINE here: MEETS", proc.stdout)
        proc = self.run_cli("here", "--registry", self.registry(), "--", *command)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('observed {"exit": 3}', proc.stdout)

    def test_a_missing_cwd_exits_2(self):
        proc = self.run_cli("here", "--cwd", str(self.dir / "nowhere"), "--registry",
                            self.registry(), "--", *print_command("x"))
        self.assertEqual(proc.returncode, 2)

    def test_log_writes_the_suites_output_and_nothing_else(self):
        log = self.dir / "suite.log"
        proc = self.run_cli("e2e-js", "--registry", self.registry(), "--log", str(log), "--",
                            *print_command("  PASS a", "Result: 1 passed, 0 failed"))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(log.read_text(encoding="utf-8"), "  PASS a\nResult: 1 passed, 0 failed\n")
        self.assertIn("  PASS a\n", proc.stdout)  # still echoed
        self.assertIn("BASELINE e2e-js: MISSED", proc.stdout)

    def test_log_keeps_the_exact_bytes(self):
        log = self.dir / "suite.log"
        command = [PY, "-c", "import sys; sys.stdout.buffer.write(b'caf\\xc3\\xa9 \\xff\\r\\n');"
                             "sys.stdout.flush(); sys.stderr.buffer.write(b'err\\n')"]
        proc = self.run_cli("here", "--registry", self.registry(), "--log", str(log), "--", *command)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(log.read_bytes(), b"caf\xc3\xa9 \xff\r\nerr\n")

    def test_log_is_written_as_the_output_arrives(self):
        log = self.dir / "suite.log"
        command = [PY, "-c", "import time; print('early', flush=True); time.sleep(5)"]
        proc = subprocess.Popen([PY, str(SCRIPT), "here", "--registry", self.registry(),
                                 "--log", str(log), "--", *command],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            self.assertEqual(proc.stdout.readline().split(":")[0], "run_suite.py")
            self.assertEqual(proc.stdout.readline(), "early\n")
            self.assertEqual(log.read_text(encoding="utf-8"), "early\n")
        finally:
            proc.kill()
            proc.wait(timeout=60)
            proc.stdout.close()

    def test_output_is_in_the_log_before_it_is_echoed(self):
        """#114: a reader that acts on the echo must find the same bytes in the log, however loaded the machine."""
        path = self.dir / "suite.log"
        seen = []

        class Echo(io.BytesIO):
            def write(self, data):
                seen.append((data, path.read_bytes().endswith(data)))
                return super().write(data)

        two_chunks = "import time; print('one', flush=True); time.sleep(0.2); print('two', flush=True)"
        for command in ([PY, "-c", two_chunks], [str(self.dir / "no-such-command")]):
            with self.subTest(command=command[-1]), open(path, "wb") as log:
                seen.clear()
                run(command, None, out=Echo(), log=log)
                self.assertTrue(seen)
                self.assertEqual([data for data, logged in seen if not logged], [])

    def test_log_holds_the_reason_a_command_cannot_start(self):
        log = self.dir / "suite.log"
        proc = self.run_cli("here", "--registry", self.registry(), "--log", str(log), "--",
                            str(self.dir / "no-such-command"))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("cannot start", log.read_text(encoding="utf-8"))

    def test_a_log_that_cannot_be_written_exits_2_before_the_suite_runs(self):
        marker = self.dir / "ran"
        command = [PY, "-c", f"open({str(marker)!r}, 'w').close()"]
        for log in (self.dir / "missing" / "suite.log", self.dir):
            with self.subTest(log=str(log)):
                proc = self.run_cli("here", "--registry", self.registry(), "--log", str(log),
                                    "--", *command)
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertIn("--log", proc.stderr)
                self.assertFalse(marker.exists(), "the suite must not run")
                self.assertNotIn("BASELINE", proc.stdout)

    def test_the_default_registry_is_the_committed_one(self):
        proc = self.run_cli("console-abi", "--", *print_command("abi matches"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("BASELINE console-abi: MEETS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
