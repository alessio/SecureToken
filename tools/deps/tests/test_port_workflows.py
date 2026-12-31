"""The port jobs of the workflows (S1.2b, #21), read as text, as test_lockfiles_workflow.py reads them.

- ci.yml `ports-deps`: on ubuntu-24.04, installs only the pinned lines of
  ports/kotlin/apt-packages.txt. It downloads the jars of ports/kotlin/maven-jars.txt from Maven
  Central over HTTPS only, checks them with `sha256sum --check --strict` in the step right after
  the download, and only then exports `JSON_JAR` (test case 4b). It runs on the distribution's JRE
  (not the runner's Temurin), checks that run-tests.sh's default paths other than json-lib's, and
  `$JSON_JAR`, exist, and runs `cargo fetch --locked` in ports/rust on Rust 1.101.0 from a SHA-pinned
  action. No workflow names `libjson-lib-java`, which Ubuntu 24.04 does not package.
- lockfiles.yml `swift-resolve`: on macos-15 with a hardcoded Xcode, only when `swift-changes` says
  the Swift port or the shared vectors changed, Package.resolved is missing, or the run was started
  by hand (owner decision 2 on plan #1, 2026-11-18). `commit` stays the only job that can write,
  and it commits the resolved file too, after check_pins.py accepts it.

The Xcode path and the action SHA were read from CI runs (#21).
"""
import re
import tomllib
import unittest
from pathlib import Path

from test_lockfiles_workflow import JOB_INDENT, job_condition, job_lines

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
LOCKFILES = WORKFLOWS / "lockfiles.yml"
RUST_PORT = WORKFLOWS.parents[1] / "ports" / "rust"

MAVEN_CENTRAL = "https://repo1.maven.org/maven2/"
HTTPS_ONLY = "--proto '=https' --proto-redir '=https'"
STEP_INDENT = 6  # `- name:` / `- uses:` lines of a job's steps are indented six spaces

XCODE_DEVELOPER_DIR = re.compile(
    r"^ +DEVELOPER_DIR: /Applications/Xcode_\d+(?:\.\d+)*\.app/Contents/Developer(?: +#.*)?$", re.M)
RUST_TOOLCHAIN_ACTION = re.compile(r"^ +- uses: dtolnay/rust-toolchain@[0-9a-f]{40} # v1$", re.M)


def job(path, name):
    return "\n".join(job_lines(path.read_text(encoding="utf-8"), name))


def workflow_texts():
    """Every workflow file's name and text."""
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.iterdir())
            if p.suffix in (".yml", ".yaml")}


def steps(job_text):
    """The steps of a job, each as the text from its `- ` line to the next step's."""
    found = []
    for line in job_text.splitlines():
        if line.startswith(" " * STEP_INDENT + "- "):
            found.append([line])
        elif found and (not line.strip() or line.startswith(" " * (STEP_INDENT + 1))):
            found[-1].append(line)
    return ["\n".join(step) for step in found]


def commands(text):
    """The logical lines of shell text: lines ending in a backslash are joined to the next."""
    return re.sub(r"[ \t]*\\\n\s*", " ", text).splitlines()


def job_ids(text):
    """The ids of `jobs.<id>`, in file order."""
    ids, in_jobs = [], False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            in_jobs = line.rstrip() == "jobs:"
            continue
        m = re.fullmatch(" " * JOB_INDENT + r"([A-Za-z0-9_-]+):\s*", line)
        if in_jobs and m:
            ids.append(m.group(1))
    return ids


def on_block(text):
    """The top-level `on:` block: its line and the deeper-indented lines that follow it."""
    lines = text.splitlines()
    start = lines.index("on:")
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].startswith((" ", "#"))), len(lines))
    return "\n".join(lines[start:end])


class PortsDepsJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.job = job(CI, "ports-deps")

    def test_runs_on_ubuntu_24_04(self):
        self.assertIn("runs-on: ubuntu-24.04", self.job)

    def test_installs_the_pinned_lines_of_apt_packages_txt(self):
        self.assertIn("sudo apt-get update", self.job)
        self.assertRegex(self.job, r"sudo apt-get install -y\b")
        self.assertIn("ports/kotlin/apt-packages.txt", self.job)

    def test_installs_only_the_lines_of_apt_packages_txt(self):
        # Test case 4b: one install command, and its package list is the file.
        installs = [c.strip() for c in commands(self.job) if "apt-get install" in c]
        self.assertEqual(installs, ["xargs -a ports/kotlin/apt-packages.txt sudo apt-get install -y"])

    def test_no_workflow_names_libjson_lib_java(self):
        # Test case 4b: Ubuntu 24.04 does not package it; json-lib comes from Maven Central.
        texts = workflow_texts()
        self.assertIn("ci.yml", texts)
        for name, text in texts.items():
            with self.subTest(workflow=name):
                self.assertNotIn("libjson-lib-java", text)

    def test_downloads_jars_only_from_maven_central_over_https(self):
        # Test case 4b: every URL is under Maven Central, and every curl refuses anything but HTTPS,
        # redirects included, and fails on an HTTP error.
        urls = re.findall(r"[a-z][a-z0-9+.-]*://\S*", self.job)
        self.assertTrue(urls)
        for url in urls:
            with self.subTest(url=url):
                self.assertTrue(url.startswith(MAVEN_CENTRAL), url)
        curls = [c for c in commands(self.job) if re.search(r"\bcurl\b", c)]
        self.assertTrue(curls)
        for command in curls:
            with self.subTest(command=command):
                self.assertIn(HTTPS_ONLY, command)
                self.assertIn("--fail", command)
        self.assertNotRegex(self.job, r"\bwget\b")

    def test_downloads_the_jars_of_maven_jars_txt_into_runner_temp(self):
        download = self.step_with(MAVEN_CENTRAL)
        self.assertIn("ports/kotlin/maven-jars.txt", download)
        self.assertIn('"$RUNNER_TEMP/maven2"', download)

    def test_prints_each_jar_hash_and_cross_checks_central_sha1(self):
        # The log shows the SHA-256 to pin, and the SHA-1 must match Central's .sha1 file.
        download = self.step_with(MAVEN_CENTRAL)
        for needle in ('sha256sum "$path"', 'sha1sum "$path"', '"$path.sha1"', "exit 1"):
            with self.subTest(needle=needle):
                self.assertIn(needle, download)

    def test_checks_the_jars_with_sha256sum_strict_right_after_the_download(self):
        # Test case 4b: from the download directory, before any later step.
        all_steps = steps(self.job)
        download = all_steps.index(self.step_with(MAVEN_CENTRAL))
        check = all_steps[download + 1]
        self.assertIn('cd "$RUNNER_TEMP/maven2"', check)
        self.assertIn('sha256sum --check --strict "$GITHUB_WORKSPACE/ports/kotlin/maven-jars.txt"', check)

    def test_exports_json_jar_only_after_the_check(self):
        # Test case 4b: no step before the check names JSON_JAR, and the export comes after it.
        all_steps = steps(self.job)
        check = all_steps.index(self.step_with("sha256sum --check --strict"))
        export = all_steps.index(self.step_with('>> "$GITHUB_ENV"', "JSON_JAR="))
        self.assertGreater(export, check)
        for step in all_steps[:check]:
            self.assertNotIn("JSON_JAR", step)
        self.assertIn('echo "JSON_JAR=$RUNNER_TEMP/maven2/', all_steps[export])

    def test_never_ignores_a_missing_jar(self):
        # Test case 4b: --ignore-missing would pass a check whose jar was never downloaded.
        for name, text in workflow_texts().items():
            with self.subTest(workflow=name):
                self.assertNotIn("--ignore-missing", text)

    def test_prints_the_apt_candidates(self):
        # When Ubuntu replaces a pinned version, the log shows the new candidate.
        self.assertIn("apt-cache policy", self.job)

    def test_uses_the_distribution_jre_first_on_path(self):
        self.assertIn('echo "JAVA_HOME=/usr/lib/jvm/default-java" >> "$GITHUB_ENV"', self.job)
        self.assertIn('echo "/usr/lib/jvm/default-java/bin" >> "$GITHUB_PATH"', self.job)
        for command in ("java -version", "kotlinc -version"):
            with self.subTest(command=command):
                self.assertIn(command, self.job)

    def test_checks_the_default_paths_of_run_tests_sh_except_json_lib_and_then_json_jar(self):
        check = self.step_with("ports/kotlin/run-tests.sh")
        self.assertIn("grep -v '^\\${JSON_JAR:-'", check)
        self.assertIn('if [ "$count" -ne 7 ]; then', check)
        self.assertIn('for p in $paths "$JSON_JAR"; do', check)
        all_steps = steps(self.job)
        self.assertGreater(all_steps.index(check), all_steps.index(self.step_with("JSON_JAR=")))

    def step_with(self, *needles):
        """The one step of the job whose text holds every needle."""
        [step] = [s for s in steps(self.job) if all(n in s for n in needles)]
        return step

    def test_rust_toolchain_is_1_101_0_from_a_sha_pinned_action(self):
        self.assertRegex(self.job, RUST_TOOLCHAIN_ACTION)
        self.assertIn("toolchain: 1.101.0", self.job)

    def test_the_rust_port_locks_a_crypto_bigint_with_the_timing_fixes(self):
        """RUSTSEC-2026-0387 (#188): signing subtracts secret scalars with this crate."""
        lock = tomllib.loads((RUST_PORT / "Cargo.lock").read_text(encoding="utf-8"))
        [version] = [p["version"] for p in lock["package"] if p["name"] == "crypto-bigint"]
        self.assertGreaterEqual(tuple(map(int, version.split("."))), (0, 7, 9))

    def test_fetches_the_locked_crates_in_ports_rust(self):
        self.assertIn("working-directory: ports/rust", self.job)
        self.assertIn("cargo fetch --locked", self.job)


class SwiftResolveJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = LOCKFILES.read_text(encoding="utf-8")
        cls.changes = job(LOCKFILES, "swift-changes")
        cls.resolve = job(LOCKFILES, "swift-resolve")

    def test_the_workflow_can_be_run_by_hand(self):
        self.assertIn("workflow_dispatch:", on_block(self.text))

    def test_swift_changes_runs_on_linux(self):
        self.assertIn("runs-on: ubuntu-24.04", self.changes)

    def test_swift_changes_watches_the_swift_port_and_the_shared_vectors(self):
        for needle in ("ports/swift/", "packages/authenticator-core/vectors/",
                       "ports/swift/Package.resolved", "workflow_dispatch"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.changes)

    def test_swift_resolve_runs_only_when_swift_changes_says_so(self):
        self.assertIn("needs: swift-changes", self.resolve)
        self.assertEqual(job_condition(self.text, "swift-resolve"), "needs.swift-changes.outputs.run == 'true'")

    def test_swift_resolve_runs_on_macos_15(self):
        self.assertIn("runs-on: macos-15", self.resolve)

    def test_swift_resolve_hardcodes_the_xcode(self):
        # The image's default Xcode, read with `xcode-select -p` in a first run.
        self.assertRegex(self.resolve, XCODE_DEVELOPER_DIR)

    def test_swift_resolve_prints_the_toolchain(self):
        for command in ("xcode-select -p", "swift --version"):
            with self.subTest(command=command):
                self.assertIn(command, self.resolve)

    def test_swift_resolve_resolves_in_ports_swift(self):
        self.assertIn("working-directory: ports/swift", self.resolve)
        self.assertIn("swift package resolve", self.resolve)

    def test_swift_resolve_uploads_a_new_or_changed_file_and_fails(self):
        for needle in ("git status --porcelain -- ports/swift/Package.resolved",
                       "name: swift-package-resolved", "path: ports/swift/Package.resolved", "exit 1"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.resolve)


class CommitJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = LOCKFILES.read_text(encoding="utf-8")
        cls.commit = job(LOCKFILES, "commit")
        cls.condition = job_condition(cls.text, "commit")

    def test_commit_waits_for_both_generators(self):
        self.assertIn("needs: [generate, swift-resolve]", self.commit)

    def test_commit_runs_when_either_file_changed(self):
        self.assertIn("contains(needs.*.outputs.changed, 'true')", self.condition)

    def test_commit_checks_the_resolved_file_before_it_commits_it(self):
        self.assertIn("name: swift-package-resolved", self.commit)
        self.assertIn("--swift-resolved", self.commit)
        self.assertIn("ports/swift/Package.resolved", self.commit)

    def test_only_the_commit_job_can_write(self):
        self.assertIn("permissions: {contents: read}", self.text.splitlines())
        ids = job_ids(self.text)
        self.assertEqual(ids, ["generate", "swift-changes", "swift-resolve", "commit"])
        for name in ids:
            with self.subTest(job=name):
                writes = [line for line in job_lines(self.text, name) if "write" in line and "permissions" in line]
                self.assertEqual(writes, ["    permissions: {contents: write}"] if name == "commit" else [])


class HelperTest(unittest.TestCase):
    TEXT = ("name: x\non:\n  pull_request:\n  workflow_dispatch:\npermissions: {contents: read}\n"
            "jobs:\n  a:\n    runs-on: r\n  # comment\n  b-c:\n    steps:\n      - run: x\n")

    def test_steps(self):
        job_text = ("  j:\n    runs-on: r\n    steps:\n      - uses: a/b@c # v1\n        with: {x: 1}\n"
                    "      # a comment\n      - name: two\n        run: |\n          one\n\n          two\n")
        self.assertEqual(steps(job_text), ["      - uses: a/b@c # v1\n        with: {x: 1}",
                                           "      - name: two\n        run: |\n          one\n\n          two"])

    def test_commands_joins_continued_lines(self):
        self.assertEqual(commands("a \\\n    b\nc\n"), ["a b", "c"])

    def test_job_ids(self):
        self.assertEqual(job_ids(self.TEXT), ["a", "b-c"])

    def test_on_block(self):
        self.assertEqual(on_block(self.TEXT), "on:\n  pull_request:\n  workflow_dispatch:")


if __name__ == "__main__":
    unittest.main()
