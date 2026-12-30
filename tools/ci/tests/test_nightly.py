"""The nightly workflow, .github/workflows/nightly.yml (spec #23, S1.3b).

test_wiring.py checks it as part of the gate: every registry job runs once, through run_suite.py,
with the same hardening. This file checks what only the nightly workflow does:

- its triggers: daily at 02:43 UTC, by hand with a `force_failure` input, and on pull requests
  that change the workflow, the baseline checker or the contracts;
- the three suite jobs: Echidna at 50,000 calls with pinned tools, the long fuzz over seeds 1 to
  5 at 500 steps, and the mutation runner with its restore check and its uploaded log;
- the `report` job, whose script runs here with bash against a stub `gh`: a scheduled or manual
  failure opens the issue `[Bug] Nightly baseline failed`, or comments on it if it is open;
- test case 4: #17's lint passes, and the workflow restores no memo cache.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cicheck.workflow_lint import lint
from test_wiring import REPORT_IF, code_lines, jobs, read, run_blocks, step_name, steps, uses, values

NIGHTLY = "nightly.yml"
TITLE = "[Bug] Nightly baseline failed"
LABELS = ["type:bug", "status:triage", "role:researcher"]
EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+")
SHA256 = re.compile(r"[0-9a-f]{64}")
ECHIDNA_COMMAND = ("python tools/ci/run_suite.py echidna --cwd contracts -- echidna . --contract "
                   "EchidnaTwoFactor --config echidna.yaml --test-limit 50000 --format text "
                   "--crytic-args=--foundry-compile-all")
FUZZ_COMMAND = ('python tools/ci/run_suite.py "$SUITE" --cwd packages/e2e-js -- '
                'node fuzz.js run "$SEED" 500')
MUTANTS_COMMAND = ('python tools/ci/run_suite.py mutants --cwd contracts --log '
                   '"$RUNNER_TEMP/mutants.log" -- python3 run_mutants.py')
RESTORE_CHECK = "git diff --exit-code -- contracts/src/TwoFactorToken.sol"


def nightly_jobs():
    return jobs(read(NIGHTLY))


def script(step):
    """The shell script of a step's `run:` value, block scalar or one line."""
    lines = run_blocks(step).splitlines()
    head = lines[0].strip()
    if head in ("|", "|-", ">", ">-"):
        return textwrap.dedent("\n".join(lines[1:])).strip() + "\n"
    return head + "\n"


def suite_step(job):
    [step] = [s for s in steps(job) if "run_suite.py" in s]
    return step


class TriggersTest(unittest.TestCase):
    def setUp(self):
        self.text = read(NIGHTLY)

    def test_daily_before_the_memo_cache_reset(self):
        self.assertRegex(self.text, re.compile(r'^  schedule: \[\{cron: "43 2 \* \* \*"\}\]', re.M))
        self.assertRegex(read("memo-cache-reset.yml"), r'cron: "17 3 \* \* \*"')

    def test_by_hand_with_a_force_failure_input_that_defaults_to_false(self):
        self.assertRegex(self.text, re.compile(
            r"^  workflow_dispatch:\n    inputs:\n      force_failure:\n"
            r"        description: .+\n        type: boolean\n        default: false\n", re.M))

    def test_on_pull_requests_that_change_the_workflow_the_checker_or_the_contracts(self):
        self.assertRegex(self.text, re.compile(
            r"^  pull_request:\n    paths: \[\.github/workflows/nightly\.yml, tools/ci/\*\*, "
            r"contracts/\*\*\]\n", re.M))
        self.assertNotRegex(self.text, re.compile(r"^  push:", re.M))


class EchidnaJobTest(unittest.TestCase):
    def setUp(self):
        self.job = nightly_jobs()["echidna"]

    def test_echidna_and_crytic_compile_are_pinned(self):
        [echidna] = values(self.job, "ECHIDNA_VERSION")
        [crytic] = values(self.job, "CRYTIC_COMPILE_VERSION")
        [sha256] = values(self.job, "ECHIDNA_SHA256")
        self.assertTrue(EXACT_VERSION.fullmatch(echidna), echidna)
        self.assertTrue(EXACT_VERSION.fullmatch(crytic), crytic)
        self.assertTrue(SHA256.fullmatch(sha256), sha256)
        [pip] = [s for s in steps(self.job) if "pip install" in (run_blocks(s) or "")]
        self.assertIn('"crytic-compile==$CRYTIC_COMPILE_VERSION"', script(pip))

    def test_the_release_binary_is_checked_by_sha256_before_it_is_unpacked(self):
        [install] = [s for s in steps(self.job) if "crytic/echidna/releases" in s]
        body = script(install)
        self.assertRegex(body, r"https://github\.com/crytic/echidna/releases/download/"
                               r"v\$ECHIDNA_VERSION/echidna-\$ECHIDNA_VERSION-")
        self.assertIn("--proto '=https'", body)
        [check] = [line for line in body.splitlines() if "sha256sum --check --strict" in line]
        self.assertIn('"$ECHIDNA_SHA256', check)
        self.assertLess(body.index(check), body.index("tar "), "checked before it is unpacked")

    def test_the_stated_run_50000_calls_through_foundry(self):
        self.assertEqual(script(suite_step(self.job)).strip(), ECHIDNA_COMMAND)

    def test_the_versions_are_printed(self):
        [versions] = [s for s in steps(self.job)
                      if step_name(s) == "Toolchain versions and the token's SHA-256"]
        for command in ("echidna --version", "forge --version", "python -m pip freeze"):
            with self.subTest(command=command):
                self.assertIn(command, script(versions))


class FuzzLongJobTest(unittest.TestCase):
    def setUp(self):
        self.job = nightly_jobs()["fuzz-long"]

    def test_seeds_1_to_5_at_500_steps(self):
        entries = [line.strip() for line in code_lines(self.job) if "suite: fuzz-long-" in line]
        self.assertEqual(entries, [f'- {{suite: fuzz-long-{n}, seed: "{n}"}}' for n in range(1, 6)])
        step = suite_step(self.job)
        self.assertEqual(script(step).strip(), FUZZ_COMMAND)
        self.assertEqual(values(step, "SEED"), ["${{ matrix.seed }}"])

    def test_anvil_is_installed_and_its_version_printed_before_the_suite(self):
        # fuzz.js runs its chain on anvil, through tools/test-chain (S1.5b, #49).
        order = [i for text in ("uses: foundry-rs/foundry-toolchain@", "anvil --version", "run_suite.py")
                 for i, s in enumerate(steps(self.job)) if text in s]
        self.assertEqual(len(order), 3)
        self.assertEqual(order, sorted(order))

    def test_force_failure_fails_a_last_step_and_never_the_suite_step(self):
        last = steps(self.job)[-1]
        self.assertEqual(values(last, "if"), ["inputs.force_failure"])
        self.assertNotIn("run_suite.py", last)
        self.assertEqual(script(last).splitlines()[-1], "exit 1")
        self.assertEqual(sum("force_failure" in s for s in steps(self.job)), 1)
        for name, job in nightly_jobs().items():
            if name != "fuzz-long":
                with self.subTest(job=name):
                    self.assertNotIn("force_failure", job)


class MutantsJobTest(unittest.TestCase):
    def setUp(self):
        self.steps = steps(nightly_jobs()["mutants"])

    def index(self, predicate):
        [i] = [i for i, s in enumerate(self.steps) if predicate(s)]
        return i

    def test_the_runner_runs_unchanged_and_its_log_is_kept(self):
        run = self.index(lambda s: "run_suite.py" in s)
        self.assertEqual(script(self.steps[run]).strip(), MUTANTS_COMMAND)

    def test_the_project_builds_before_the_runner(self):
        build = self.index(lambda s: (run_blocks(s) or "").strip() == "forge build")
        self.assertEqual(values(self.steps[build], "working-directory"), ["contracts"])
        self.assertLess(build, self.index(lambda s: "run_suite.py" in s))

    def test_then_the_token_must_be_restored_and_the_log_is_uploaded(self):
        run = self.index(lambda s: "run_suite.py" in s)
        restore = self.index(lambda s: RESTORE_CHECK in s)
        upload = self.index(lambda s: uses(s) == "actions/upload-artifact")
        self.assertLess(run, restore)
        self.assertLess(run, upload)
        self.assertEqual(script(self.steps[restore]).strip(), RESTORE_CHECK)
        # Both run after a missed baseline too: S1.4 (#6) needs the log most then.
        for i in (restore, upload):
            with self.subTest(step=step_name(self.steps[i])):
                self.assertEqual(values(self.steps[i], "if"), ["${{ !cancelled() }}"])
        self.assertRegex(self.steps[upload],
                         re.compile(r"^ +path: \$\{\{ runner\.temp \}\}/mutants\.log$", re.M))
        self.assertEqual(values(self.steps[upload], "if-no-files-found"), ["error"])


class ReportJobTest(unittest.TestCase):
    def setUp(self):
        self.job = nightly_jobs()["report"]

    def test_only_a_scheduled_or_manual_failure_reports(self):
        self.assertEqual(re.findall(r"^    if:\s*(.*?)\s*$", self.job, re.M), [REPORT_IF])
        self.assertIn("failure()", REPORT_IF)
        self.assertNotIn("pull_request", REPORT_IF)

    def test_the_step_gets_the_token_and_the_title_through_env(self):
        [step] = steps(self.job)
        self.assertEqual(values(step, "GH_TOKEN"), ["${{ github.token }}"])
        self.assertEqual(values(step, "TITLE"), [TITLE])
        self.assertEqual(values(step, "shell"), ["bash"])
        for key, job in [("ECHIDNA", "echidna"), ("FUZZ_LONG", "fuzz-long"),
                         ("MUTANTS", "mutants")]:
            with self.subTest(key=key):
                self.assertEqual(values(step, key), [f"${{{{ needs.{job}.result }}}}"])


class LintTest(unittest.TestCase):
    """Test case 4: #17's lint passes, and nothing restores the memo cache (nothing is memoized)."""

    def test_the_lint_passes(self):
        self.assertEqual(lint(NIGHTLY, read(NIGHTLY)), [])

    def test_no_memo_cache(self):
        text = read(NIGHTLY)
        self.assertNotIn("MEMO_CACHE_DIR", text)
        self.assertNotIn("actions/cache", text)


STUB_GH = '''\
import json, os, sys
with open(os.environ["GH_STUB_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if "--paginate" in sys.argv:
    for page in json.loads(os.environ["GH_STUB_PAGES"]):
        sys.stdout.write(json.dumps(page))
    sys.exit(int(os.environ.get("GH_STUB_LIST_EXIT", "0")))
sys.exit(int(os.environ.get("GH_STUB_POST_EXIT", "0")))
'''
REPO = "owner/repo"
RUN_URL = "https://github.com/owner/repo/actions/runs/4242"


def issue(number, title=TITLE, pull_request=False):
    found = {"number": number, "title": title, "state": "open"}
    if pull_request:
        found["pull_request"] = {"url": f"https://api.github.com/repos/{REPO}/pulls/{number}"}
    return found


class ReportScriptTest(unittest.TestCase):
    """The report step's script, run as GitHub runs it (`shell: bash`), against a stub `gh`."""

    @classmethod
    def setUpClass(cls):
        for tool in ("bash", "jq"):
            if shutil.which(tool) is None:
                raise AssertionError(f"{tool} is needed to run the report script")
        [step] = steps(nightly_jobs()["report"])
        cls.body = script(step)

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.dir = Path(self._dir.name)
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(f"#!{sys.executable}\n" + STUB_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.path = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        (self.dir / "report.sh").write_text(self.body, encoding="utf-8")

    def run_report(self, pages, list_exit=0, post_exit=0):
        log = self.dir / "gh.log"
        env = {
            "PATH": self.path, "HOME": str(self.dir), "GH_STUB_LOG": str(log),
            "GH_STUB_PAGES": json.dumps(pages), "GH_STUB_LIST_EXIT": str(list_exit),
            "GH_STUB_POST_EXIT": str(post_exit), "GH_TOKEN": "dummy", "TITLE": TITLE,
            "ECHIDNA": "success", "FUZZ_LONG": "failure", "MUTANTS": "success",
            "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": "4242", "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF_NAME": "main",
            "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
        }
        proc = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail",
                               str(self.dir / "report.sh")], env=env, capture_output=True,
                              text=True, timeout=60)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] \
            if log.exists() else []
        return proc, calls

    def assertListed(self, call):
        self.assertEqual(call, ["api", "--paginate", f"repos/{REPO}/issues?state=open&per_page=100"])

    def fields(self, call):
        return [call[i + 1] for i, arg in enumerate(call) if arg == "-f"]

    def assertBody(self, body):
        self.assertTrue(body.startswith("body="), body)
        self.assertIn(RUN_URL, body)
        for result in ("echidna success", "fuzz-long failure", "mutants success"):
            self.assertIn(result, body)

    def test_with_no_open_issue_it_opens_one_with_its_labels(self):
        proc, calls = self.run_report([[issue(7, "Something else")]])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(len(calls), 2, calls)
        self.assertListed(calls[0])
        create = calls[1]
        self.assertEqual(create[:2], ["api", f"repos/{REPO}/issues"])
        fields = self.fields(create)
        self.assertIn(f"title={TITLE}", fields)
        self.assertEqual([f for f in fields if f.startswith("labels[]=")],
                         [f"labels[]={label}" for label in LABELS])
        [body] = [f for f in fields if f.startswith("body=")]
        self.assertBody(body)

    def test_with_the_issue_open_it_comments_on_it(self):
        pages = [[issue(40, TITLE + " again"), issue(41), issue(39, TITLE, pull_request=True),
                  issue(38, TITLE.lower())]]
        proc, calls = self.run_report(pages)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(len(calls), 2, calls)
        self.assertEqual(calls[1][:2], ["api", f"repos/{REPO}/issues/41/comments"])
        [body] = self.fields(calls[1])
        self.assertBody(body)
        self.assertIn("#41", proc.stdout)

    def test_the_oldest_open_issue_wins_on_any_page(self):
        proc, calls = self.run_report([[issue(90), issue(12, "x")], [issue(45), issue(44)]])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(calls[1][:2], ["api", f"repos/{REPO}/issues/44/comments"])

    def test_a_pull_request_with_the_title_is_not_the_issue(self):
        proc, calls = self.run_report([[issue(39, TITLE, pull_request=True)]])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(calls[1][:2], ["api", f"repos/{REPO}/issues"])

    def test_a_failed_listing_fails_the_step_and_opens_nothing(self):
        proc, calls = self.run_report([[]], list_exit=1)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(len(calls), 1, calls)

    def test_a_failed_write_fails_the_step(self):
        for pages in ([[]], [[issue(41)]]):
            with self.subTest(pages=pages):
                proc, _ = self.run_report(pages, post_exit=1)
                self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
