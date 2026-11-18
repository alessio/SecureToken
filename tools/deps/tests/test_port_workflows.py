"""The port jobs of the workflows (S1.2b, #21), read as text, as test_lockfiles_workflow.py reads them.

- ci.yml `ports-deps`: on ubuntu-24.04, installs the pinned lines of ports/kotlin/apt-packages.txt,
  runs on the distribution's JRE (not the runner's Temurin), checks run-tests.sh's default paths,
  and runs `cargo fetch --locked` in ports/rust on Rust 1.97.0 from a SHA-pinned action.
- lockfiles.yml `swift-resolve`: on macos-15 with a hardcoded Xcode, only when `swift-changes` says
  the Swift port or the shared vectors changed, Package.resolved is missing, or the run was started
  by hand (owner decision 2 on plan #1, 2026-11-18). `commit` stays the only job that can write,
  and it commits the resolved file too, after check_pins.py accepts it.

Two tests stay red until CI supplies the values: the Xcode path and the action SHA.
"""
import re
import unittest
from pathlib import Path

from test_lockfiles_workflow import JOB_INDENT, job_condition, job_lines

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
LOCKFILES = WORKFLOWS / "lockfiles.yml"

XCODE_DEVELOPER_DIR = re.compile(
    r"^ +DEVELOPER_DIR: /Applications/Xcode_\d+(?:\.\d+)*\.app/Contents/Developer(?: +#.*)?$", re.M)
RUST_TOOLCHAIN_ACTION = re.compile(r"^ +- uses: dtolnay/rust-toolchain@[0-9a-f]{40} # v1$", re.M)


def job(path, name):
    return "\n".join(job_lines(path.read_text(encoding="utf-8"), name))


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

    def test_prints_the_apt_candidates(self):
        # When Ubuntu replaces a pinned version, the log shows the new candidate.
        self.assertIn("apt-cache policy", self.job)

    def test_uses_the_distribution_jre_first_on_path(self):
        self.assertIn('echo "JAVA_HOME=/usr/lib/jvm/default-java" >> "$GITHUB_ENV"', self.job)
        self.assertIn('echo "/usr/lib/jvm/default-java/bin" >> "$GITHUB_PATH"', self.job)
        for command in ("java -version", "kotlinc -version"):
            with self.subTest(command=command):
                self.assertIn(command, self.job)

    def test_checks_the_default_paths_of_run_tests_sh(self):
        self.assertIn("ports/kotlin/run-tests.sh", self.job)

    def test_rust_toolchain_is_1_97_0_from_a_sha_pinned_action(self):
        self.assertRegex(self.job, RUST_TOOLCHAIN_ACTION)
        self.assertIn("toolchain: 1.97.0", self.job)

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

    def test_job_ids(self):
        self.assertEqual(job_ids(self.TEXT), ["a", "b-c"])

    def test_on_block(self):
        self.assertEqual(on_block(self.TEXT), "on:\n  pull_request:\n  workflow_dispatch:")


if __name__ == "__main__":
    unittest.main()
