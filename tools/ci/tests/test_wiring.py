"""Wiring of the suite workflows (spec #5, S1.3): the PR gate runs every registry job.

The workflows are read as text, line by line, as the workflow lint reads them (standard library
only). The gate is `ci.yml` (every pull request, and pushes to `main`), `swift.yml` (the Swift
port on macOS, path-filtered by the owner's decision 2 on #1) and `nightly.yml` (S1.3b, #23: the
slow suites, nightly and on pull requests that change them; test_nightly.py checks the rest).

1. The suites named in the gate (the `suite:` matrix keys, and literal `run_suite.py <id>`
   arguments) are exactly the registry's job ids, each named once.
2. No floating runners or toolchains: no `-latest` runner, `foundry-toolchain` has an exact
   `version: vX.Y.Z`, `rust-toolchain` has an exact `toolchain`, and `setup-node` reads `.nvmrc`.
3. Every matrix that calls `run_suite.py` sets `fail-fast: false`.

Also, from the review of PR #29 (#30): every gate job has `timeout-minutes`, every checkout sets
`persist-credentials: false`, and no `run:` block holds a `${{ }}` expression, so a matrix value
reaches a command only through `env`. From the review of PR #31: nothing skips or silences a gate
job (no `continue-on-error`, no job-level `if:`, no condition on a suite step, and the suite is
the step's last command, with no pipe or list), and only the `test` job widens the read-only token.

One job is exempt, by name, from the last two rules: `nightly.yml`'s `report` (#23). It runs no
suite. It runs only when a scheduled or manual nightly run fails (`REPORT_IF`), and its token may
write issues, so that it can open or update the issue that surfaces the failure.
"""
import json
import re
import tomllib
import unittest
from collections import Counter
from pathlib import Path

from cicheck.registry import load
from cicheck.workflow_lint import workflow_files

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REGISTRY = REPO_ROOT / "tools" / "ci" / "baselines.json"
GATE = ("ci.yml", "swift.yml", "nightly.yml")
# The one job with a condition, and with a write permission (#23): it runs no suite.
REPORT = ("nightly.yml", "report")
REPORT_IF = ("failure() && (github.event_name == 'schedule' || "
             "github.event_name == 'workflow_dispatch')")
WIDENED = {("ci.yml", "test"): "{contents: read, issues: read}", REPORT: "{issues: write}"}
# ports-deps' pinned Kotlin setup (S1.2b, #21), which ports-kotlin copies step for step. A local
# action would share it, but tools/deps/tests/test_port_workflows.py reads it inline in ports-deps.
KOTLIN_SETUP = ["Install the Kotlin port's packages (ports/kotlin/apt-packages.txt)",
                "Restore the Kotlin port's jars from the cache",
                "Download the Kotlin port's jars (ports/kotlin/maven-jars.txt)",
                "Check the jars against their SHA-256 pins (sha256sum --check --strict)",
                "Point JSON_JAR at the checked json-lib jar",
                "Use the distribution's JRE",
                "Java and Kotlin versions"]
SWIFT_PATHS = ["ports/swift/**", "packages/authenticator-core/vectors/**",
               ".github/workflows/swift.yml"]
EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+")


# --- Reading workflows as text -------------------------------------------------------------------

def read(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def code_lines(text):
    """Lines that are neither blank nor comments."""
    return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def jobs(text):
    """{name: text} for each job: a `  <name>:` line under `jobs:`, up to the next one.

    A comment indented two spaces or less sits between jobs, so it belongs to neither.
    """
    lines = text.splitlines()
    found, current = {}, None
    for line in lines[lines.index("jobs:") + 1:]:
        m = re.fullmatch(r"  ([A-Za-z0-9_-]+):\s*", line)
        if m:
            current = m.group(1)
            found[current] = []
        elif line and not line.startswith((" ", "#")):
            break
        elif re.match(r"^ {0,2}#", line):
            continue
        elif current is not None:
            found[current].append(line)
    return {name: "\n".join(body) for name, body in found.items()}


def gate_jobs():
    """[(workflow, job name, job text)] for every job of the gate."""
    return [(wf, name, body) for wf in GATE for name, body in jobs(read(wf)).items()]


def steps(job):
    """Each step of a job: from its `      - ` line to the next line indented six spaces or less."""
    found, current = [], None
    for line in job.splitlines():
        if line.startswith("      - "):
            current = [line]
            found.append(current)
        elif current is not None and (line.startswith("        ") or not line.strip()):
            current.append(line)
        elif line.strip():
            current = None  # a comment or key at six spaces or less ends the step
    return ["\n".join(step) for step in found]


def step_name(step):
    """The step's `name:`, in full, or None."""
    m = re.search(r"^ {6}(?:- | {2})name: (.+?)\s*$", step, re.M)
    return m.group(1) if m else None


def uses(step):
    m = re.search(r"uses:\s*([^@\s]+)", step)
    return m.group(1) if m else None


def values(text, key):
    """Every value of `key` in `text`, in block (`key: v`) or flow (`{key: v, ...}`) style."""
    pattern = re.compile(r"(?:^|[\s{,])" + re.escape(key)
                         + r""":\s*(\$\{\{[^}]*\}\}|"[^"]*"|'[^']*'|[^,}\s]+)""")
    found = []
    for line in code_lines(text):
        found += [v.strip("\"'") for v in pattern.findall(line)]
    return found


def run_blocks(step):
    """The text of a step's `run:` value, block scalars included."""
    lines = step.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*(?:- )?)run:(.*)$", line)
        if m:
            indent = len(m.group(1))
            body = [m.group(2)]
            for more in lines[i + 1:]:
                if more.strip() and len(more) - len(more.lstrip()) <= indent:
                    break
                body.append(more)
            return "\n".join(body)
    return None


_RUN_SUITE = re.compile(r"run_suite\.py\s+(\S+)")


def run_suite_args(text):
    """The first argument of every `run_suite.py` call in `text`."""
    found = []
    for line in code_lines(text):
        found += _RUN_SUITE.findall(line)
    return found


def suite_ids(text):
    """The suites a workflow names: `suite:` matrix keys and literal `run_suite.py <id>` arguments."""
    literal = [a for a in run_suite_args(text) if not a.startswith(("\"", "'", "$"))]
    return values(text, "suite") + literal


# --- 1. The gate runs every registry job, each once ----------------------------------------------

class SuiteIdsTest(unittest.TestCase):
    def test_the_gate_names_every_registry_job_exactly_once(self):
        named = Counter(i for wf in GATE for i in suite_ids(read(wf)))
        registry = set(load(REGISTRY).jobs)
        self.assertEqual({i: n for i, n in named.items() if n > 1}, {}, "named more than once")
        self.assertEqual(set(named) - registry, set(), "not in the registry")
        self.assertEqual(registry - set(named), set(), "in the registry, but no job runs it")

    def test_swift_yml_runs_only_the_swift_port(self):
        self.assertEqual(suite_ids(read("swift.yml")), ["ports-swift"])

    def test_each_call_names_a_literal_suite_or_the_matrix_suite(self):
        for wf, name, job in gate_jobs():
            for arg in run_suite_args(job):
                with self.subTest(workflow=wf, job=name, arg=arg):
                    self.assertTrue(arg == '"$SUITE"' or re.fullmatch(r"[a-z0-9][a-z0-9-]*", arg))

    def test_each_job_runs_at_most_one_suite(self):
        for wf, name, job in gate_jobs():
            with self.subTest(workflow=wf, job=name):
                self.assertLessEqual(len(run_suite_args(job)), 1)

    def test_a_matrix_suite_reaches_the_command_through_env(self):
        matrix_jobs = 0
        for wf, name, job in gate_jobs():
            if run_suite_args(job) != ['"$SUITE"']:
                continue
            matrix_jobs += 1
            with self.subTest(workflow=wf, job=name):
                self.assertIn("matrix:", job)
                self.assertTrue(values(job, "suite"), "a matrix job lists its suites")
                [step] = [s for s in steps(job) if "run_suite.py" in s]
                self.assertEqual(values(step, "SUITE"), ["${{ matrix.suite }}"])
                self.assertEqual(values(job, "name")[:1], ["${{ matrix.suite }}"],
                                 "each matrix job is named after its suite")
        self.assertGreater(matrix_jobs, 0)

    def test_a_job_with_a_literal_suite_has_no_suite_matrix(self):
        for wf, name, job in gate_jobs():
            args = run_suite_args(job)
            if args and args != ['"$SUITE"']:
                with self.subTest(workflow=wf, job=name):
                    self.assertEqual(values(job, "suite"), [])


# --- 2. No floating runners or toolchains ---------------------------------------------------------

class ToolchainTest(unittest.TestCase):
    def all_steps(self):
        for path in workflow_files(REPO_ROOT):
            for name, job in jobs(path.read_text(encoding="utf-8")).items():
                for step in steps(job):
                    yield path.name, name, job, step

    def test_no_workflow_uses_a_floating_runner(self):
        for path in workflow_files(REPO_ROOT):
            for runner in values(path.read_text(encoding="utf-8"), "runs-on"):
                with self.subTest(workflow=path.name, runner=runner):
                    self.assertNotIn("latest", runner)
                    self.assertRegex(runner, r"^(ubuntu-\d\d\.\d\d|macos-\d+)$")

    def test_the_gate_runs_on_its_named_images(self):
        self.assertEqual(set(values(read("ci.yml"), "runs-on")), {"ubuntu-24.04"})
        self.assertEqual(set(values(read("swift.yml"), "runs-on")), {"macos-15"})
        # macOS minutes cost ten times Linux minutes: the nightly jobs run on Linux (#23).
        self.assertEqual(set(values(read("nightly.yml"), "runs-on")), {"ubuntu-24.04"})

    def test_foundry_has_one_exact_version_and_no_cache(self):
        versions = set()
        for wf, name, _, step in self.all_steps():
            if uses(step) != "foundry-rs/foundry-toolchain":
                continue
            with self.subTest(workflow=wf, job=name):
                [version] = values(step, "version")
                self.assertRegex(version, r"^v\d+\.\d+\.\d+$")
                self.assertEqual(values(step, "cache"), ["false"])
                versions.add(version)
        self.assertEqual(len(versions), 1, versions)

    def test_rust_toolchains_are_exact(self):
        found = 0
        for wf, name, job, step in self.all_steps():
            if uses(step) != "dtolnay/rust-toolchain":
                continue
            found += 1
            with self.subTest(workflow=wf, job=name):
                [toolchain] = values(step, "toolchain")
                if toolchain == "${{ matrix.toolchain }}":
                    matrix = [v for v in values(job, "toolchain") if v != toolchain]
                    self.assertTrue(matrix)
                    for v in matrix:
                        self.assertTrue(EXACT_VERSION.fullmatch(v), v)
                else:
                    self.assertTrue(EXACT_VERSION.fullmatch(toolchain), toolchain)
        self.assertGreater(found, 0)

    def test_the_rust_suites_use_their_stated_toolchains(self):
        lines = code_lines(read("ci.yml"))
        for suite, toolchain in [("ports-rust", "1.101.0"), ("ports-rust-msrv", "1.89.0")]:
            with self.subTest(suite=suite):
                [entry] = [line for line in lines if suite in values(line, "suite")]
                self.assertEqual(values(entry, "toolchain"), [toolchain])

    def test_the_rust_minimum_is_the_same_everywhere(self):
        [entry] = [line for line in code_lines(read("ci.yml"))
                   if "ports-rust-msrv" in values(line, "suite")]
        [toolchain] = values(entry, "toolchain")
        minimum = toolchain.removesuffix(".0")
        port = REPO_ROOT / "ports" / "rust"
        package = tomllib.loads((port / "Cargo.toml").read_text(encoding="utf-8"))["package"]
        self.assertEqual(package["rust-version"], minimum)
        self.assertIn(f"Requires Rust {minimum} or later",
                      (port / "README.md").read_text(encoding="utf-8"))
        jobs = json.loads(REGISTRY.read_text(encoding="utf-8"))["jobs"]
        self.assertIn(f"Requires Rust {minimum} or later", jobs["ports-rust-msrv"]["stated"])
        self.assertIn(f"the README's minimum {toolchain} ",
                      (REPO_ROOT / "tools" / "ci" / "README.md").read_text(encoding="utf-8"))

    def test_setup_node_reads_nvmrc(self):
        found = 0
        for wf, name, _, step in self.all_steps():
            if uses(step) != "actions/setup-node":
                continue
            found += 1
            with self.subTest(workflow=wf, job=name):
                self.assertEqual(values(step, "node-version-file"), [".nvmrc"])
                self.assertEqual(values(step, "node-version"), [])
        self.assertGreater(found, 0)

    def test_swift_uses_the_pinned_xcode(self):
        pinned = values(read("lockfiles.yml"), "DEVELOPER_DIR")
        self.assertEqual(pinned, ["/Applications/Xcode_16.4.app/Contents/Developer"])
        self.assertEqual(values(read("swift.yml"), "DEVELOPER_DIR"), pinned)


# --- 3. fail-fast: false --------------------------------------------------------------------------

class FailFastTest(unittest.TestCase):
    def test_every_suite_matrix_sets_fail_fast_false(self):
        matrices = 0
        for wf, name, job in gate_jobs():
            if run_suite_args(job) and "matrix:" in job:
                matrices += 1
                with self.subTest(workflow=wf, job=name):
                    self.assertEqual(values(job, "fail-fast"), ["false"])
        self.assertGreater(matrices, 0)


# --- The review of PR #29 (#30), and the gate's other rules ---------------------------------------

class HardeningTest(unittest.TestCase):
    def test_every_gate_job_has_a_timeout(self):
        for wf, name, job in gate_jobs():
            with self.subTest(workflow=wf, job=name):
                self.assertRegex(job, re.compile(r"^    timeout-minutes: [1-9]\d*$", re.M))

    def test_every_checkout_drops_its_credentials(self):
        for wf, name, job in gate_jobs():
            for step in steps(job):
                if uses(step) == "actions/checkout":
                    with self.subTest(workflow=wf, job=name):
                        self.assertEqual(values(step, "persist-credentials"), ["false"])

    def test_no_run_block_holds_an_expression(self):
        for wf, name, job in gate_jobs():
            for step in steps(job):
                block = run_blocks(step)
                if block is not None:
                    with self.subTest(workflow=wf, job=name, step=step.splitlines()[0]):
                        self.assertNotIn("${{", block)

    # From the review of PR #31: #22's decision rules out continue-on-error and a job that does
    # not gate, because they silence a miss. These kept every other test green as mutants.
    def test_nothing_skips_or_silences_a_gate_job(self):
        for wf in GATE:
            with self.subTest(workflow=wf):
                self.assertNotIn("continue-on-error", "\n".join(code_lines(read(wf))))
        for wf, name, job in gate_jobs():
            with self.subTest(workflow=wf, job=name):
                conditions = re.findall(r"^    if:\s*(.*?)\s*$", job, re.M)
                self.assertEqual(conditions, [REPORT_IF] if (wf, name) == REPORT else [],
                                 "a job-level condition")
                for step in steps(job):
                    if "run_suite.py" in step:
                        self.assertEqual(values(step, "if"), [], "a condition on the suite step")

    def test_the_exempt_report_job_runs_no_suite_and_waits_for_every_suite_job(self):
        wf, name = REPORT
        nightly = jobs(read(wf))
        report = nightly[name]
        self.assertEqual(run_suite_args(report), [])
        self.assertNotIn("uses:", report, "no action, and no checkout of the code under test")
        [needs] = re.findall(r"^    needs: \[(.*)\]\s*$", report, re.M)
        self.assertEqual(sorted(n.strip() for n in needs.split(",")),
                         sorted(n for n in nightly if n != name))
        for other, job in nightly.items():
            if other != name:
                with self.subTest(job=other):
                    self.assertTrue(run_suite_args(job), "every other nightly job runs a suite")

    def test_a_suite_step_ends_with_run_suite_and_keeps_its_exit_code(self):
        found = 0
        for wf, name, job in gate_jobs():
            for step in steps(job):
                block = run_blocks(step)
                if block is None or "run_suite.py" not in block:
                    continue
                found += 1
                with self.subTest(workflow=wf, job=name):
                    last = [line.strip() for line in block.splitlines() if line.strip()][-1]
                    self.assertIn("run_suite.py", last, "nothing runs after the suite")
                    self.assertNotRegex(last, r"[|;&]", "no pipe, list or background job")
        self.assertGreater(found, 0)

    def test_only_the_test_and_report_jobs_change_the_read_only_token(self):
        for wf in GATE:
            with self.subTest(workflow=wf):
                top = [line for line in read(wf).splitlines() if line.startswith("permissions:")]
                self.assertEqual(top, ["permissions: {contents: read}"])
        for wf, name, job in gate_jobs():
            with self.subTest(workflow=wf, job=name):
                granted = re.findall(r"^    permissions:\s*(.*?)\s*$", job, re.M)
                self.assertEqual(granted, [WIDENED[wf, name]] if (wf, name) in WIDENED else [])

    def test_every_suite_job_prints_the_tokens_sha256(self):
        for wf, name, job in gate_jobs():
            if run_suite_args(job):
                with self.subTest(workflow=wf, job=name):
                    self.assertRegex(job, r"(sha256sum|shasum -a 256) contracts/src/TwoFactorToken\.sol")

    def test_cargo_test_does_not_stop_at_the_first_failing_target(self):
        blocks = [run_blocks(step) or "" for _, _, job in gate_jobs() for step in steps(job)]
        calls = [line for block in blocks for line in block.splitlines() if "cargo test" in line]
        self.assertTrue(calls)
        for line in calls:
            with self.subTest(line=line.strip()):
                self.assertIn("--no-fail-fast", line)
                self.assertIn("--locked", line)

    def test_swift_test_uses_the_committed_package_resolved(self):
        self.assertIn("-- swift test --force-resolved-versions", read("swift.yml"))

    def test_the_kotlin_port_copies_the_pinned_setup_step_for_step(self):
        ci = jobs(read("ci.yml"))

        def setup(job):
            named = {step_name(s): i for i, s in enumerate(steps(job))}
            return [named.get(n) for n in KOTLIN_SETUP], steps(job)

        (deps_at, deps_steps), (kotlin_at, kotlin_steps) = setup(ci["ports-deps"]), setup(ci["ports-kotlin"])
        self.assertNotIn(None, deps_at + kotlin_at, "every setup step is in both jobs")
        self.assertEqual(kotlin_at, sorted(kotlin_at), "in the same order")
        self.assertEqual([kotlin_steps[i] for i in kotlin_at], [deps_steps[i] for i in deps_at])
        [run] = [i for i, s in enumerate(kotlin_steps) if "run_suite.py" in s]
        self.assertGreater(run, max(kotlin_at), "the suite runs after the setup")
        self.assertIn("-- bash ports/kotlin/run-tests.sh", kotlin_steps[run])


class TriggersTest(unittest.TestCase):
    def test_ci_runs_on_every_pull_request_and_on_main(self):
        text = read("ci.yml")
        self.assertRegex(text, re.compile(r"^  pull_request:\s*$", re.M))
        self.assertRegex(text, re.compile(r"^  push: \{branches: \[main\]\}$", re.M))
        self.assertEqual(values(text, "paths") + values(text, "paths-ignore"), [])

    def test_swift_runs_only_when_its_inputs_change_or_on_demand(self):
        text = read("swift.yml")
        lines = code_lines(text)
        paths = [line for line in lines if re.match(r"^    paths:", line)]
        self.assertEqual(len(paths), 2, "pull_request and push each have one filter")
        for line in paths:
            with self.subTest(line=line):
                flow = re.fullmatch(r"    paths: \[(.*)\]", line)
                self.assertIsNotNone(flow)
                self.assertEqual([p.strip() for p in flow.group(1).split(",")], SWIFT_PATHS)
        self.assertRegex(text, re.compile(r"^  pull_request:\n    paths:", re.M))
        self.assertRegex(text, re.compile(r"^  push:\n    branches: \[main\]\n    paths:", re.M))
        self.assertRegex(text, re.compile(r"^  workflow_dispatch:\s*$", re.M))

    def test_a_newer_commit_cancels_only_its_own_pull_requests_swift_run(self):
        # The run id makes every other run its own group, so nothing on main is ever cancelled.
        lines = code_lines(read("swift.yml"))
        starts = [i for i, line in enumerate(lines) if line.strip().startswith("concurrency:")]
        self.assertEqual(len(starts), 1)
        self.assertEqual(lines[starts[0]:starts[0] + 3], [
            "concurrency:",
            "  group: swift-${{ github.event.pull_request.number || github.run_id }}",
            "  cancel-in-progress: true"])


class GitignoreTest(unittest.TestCase):
    def test_the_console_web_build_output_is_ignored(self):
        lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("apps/console/web/vendor/", lines)


# --- The helpers themselves -----------------------------------------------------------------------

SAMPLE = """\
name: x
on:
  pull_request:
permissions: {contents: read}
jobs:
  suites:
    name: ${{ matrix.suite }}
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    strategy:
      fail-fast: false
      matrix:
        include:
          - {suite: a, dir: x}
          - suite: b
            dir: "y"
    steps:
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567 # v5
        with: {persist-credentials: false}
      # a comment between steps
      - name: Run
        env: {SUITE: "${{ matrix.suite }}"}
        run: |
          python tools/ci/run_suite.py "$SUITE" -- true

          echo done
  # a comment between jobs: run_suite.py x
  one:
    runs-on: macos-15
    steps:
      - run: python tools/ci/run_suite.py c -- true
"""


class HelpersTest(unittest.TestCase):
    def test_jobs_and_steps(self):
        found = jobs(SAMPLE)
        self.assertEqual(list(found), ["suites", "one"])
        self.assertNotIn("between jobs", found["suites"] + found["one"])
        [checkout, run] = steps(found["suites"])
        self.assertEqual(uses(checkout), "actions/checkout")
        self.assertIsNone(step_name(checkout))
        self.assertEqual(step_name(run), "Run")
        self.assertEqual(step_name("      - name: Use the JRE (default-java)\n        run: x\n"),
                         "Use the JRE (default-java)")
        self.assertIn("echo done", run)
        self.assertNotIn("a comment", run + checkout)

    def test_values_read_block_and_flow_styles(self):
        self.assertEqual(values(SAMPLE, "suite"), ["a", "b"])
        self.assertEqual(values(SAMPLE, "dir"), ["x", "y"])
        self.assertEqual(values(SAMPLE, "SUITE"), ["${{ matrix.suite }}"])
        self.assertEqual(values(SAMPLE, "runs-on"), ["ubuntu-24.04", "macos-15"])
        self.assertEqual(values("# suite: z\n", "suite"), [])

    def test_suite_ids_count_matrix_keys_and_literal_arguments(self):
        self.assertEqual(suite_ids(SAMPLE), ["a", "b", "c"])
        self.assertEqual(run_suite_args(SAMPLE), ['"$SUITE"', "c"])

    def test_run_blocks(self):
        [_, run] = steps(jobs(SAMPLE)["suites"])
        self.assertIn('run_suite.py "$SUITE"', run_blocks(run))
        self.assertIn("echo done", run_blocks(run))
        self.assertNotIn("SUITE: ", run_blocks(run))
        [inline] = steps(jobs(SAMPLE)["one"])
        self.assertEqual(run_blocks(inline).strip(), "python tools/ci/run_suite.py c -- true")


if __name__ == "__main__":
    unittest.main()
