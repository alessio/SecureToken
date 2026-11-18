"""The committed tree pins the Kotlin and Swift ports' dependencies (S1.2b, #21): test case 3.

- `ports/kotlin/apt-packages.txt` lists exactly the nine packages, each pinned to one exact version.
- `ports/swift/Package.swift` requires its three packages with `exact:` at the versions the spec
  names, and `ports/swift/Package.resolved` passes `swift_problems` with it.

This stays red until CI supplies the apt versions and the Lockfiles workflow commits Package.resolved.
"""
import json
import subprocess
import unittest
from pathlib import Path

from depcheck.ports import KOTLIN_APT_PACKAGES, apt_names, apt_pin_problems, swift_dependencies, swift_problems

REPO_ROOT = Path(__file__).resolve().parents[3]
KOTLIN_APT = "ports/kotlin/apt-packages.txt"
SWIFT_MANIFEST = "ports/swift/Package.swift"
SWIFT_RESOLVED = "ports/swift/Package.resolved"

# The spec's table: the packages that provide run-tests.sh's default paths, plus the JRE.
NINE = {
    "kotlin", "libbcprov-java", "libjson-lib-java", "libezmorph-java", "libcommons-beanutils-java",
    "libcommons-logging-java", "libcommons-collections3-java", "libcommons-lang-java",
    "default-jre-headless",
}
# The spec's exact versions: the ones Package.swift already named with `from:`.
SWIFT_EXACT = {
    "https://github.com/attaswift/BigInt.git": "5.4.0",
    "https://github.com/krzyzanowskim/CryptoSwift.git": "1.8.0",
    "https://github.com/GigaBitcoin/secp256k1.swift.git": "0.17.0",
}


def tracked():
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-z"],
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise AssertionError(f"cannot list tracked files with git: {exc}")
    return {p for p in out.decode("utf-8").split("\0") if p}


def read_text(rel):
    with open(REPO_ROOT / rel, encoding="utf-8", newline="") as f:
        return f.read()


class KotlinAptPackagesTest(unittest.TestCase):
    def test_the_checker_knows_the_nine_packages(self):
        self.assertEqual(KOTLIN_APT_PACKAGES, NINE)

    def test_apt_packages_txt_is_tracked(self):
        self.assertIn(KOTLIN_APT, tracked())

    def test_it_lists_exactly_the_nine_packages(self):
        names = apt_names(read_text(KOTLIN_APT))
        self.assertEqual(sorted(names), sorted(NINE))

    def test_each_package_is_pinned_to_one_exact_version(self):
        self.assertEqual(apt_pin_problems(read_text(KOTLIN_APT)), [])


class SwiftPackagesTest(unittest.TestCase):
    def test_package_swift_requires_the_three_packages_exactly(self):
        deps = swift_dependencies(read_text(SWIFT_MANIFEST))
        self.assertEqual({d.url: d.version for d in deps}, SWIFT_EXACT)
        self.assertEqual(len(deps), 3)
        for d in deps:
            with self.subTest(url=d.url):
                self.assertEqual(d.requirement, f'exact: "{SWIFT_EXACT[d.url]}"')

    def test_package_resolved_is_tracked(self):
        self.assertIn(SWIFT_RESOLVED, tracked(),
                      "no Package.resolved: the Lockfiles workflow generates and commits it")

    def test_package_swift_and_package_resolved_pass(self):
        resolved = json.loads(read_text(SWIFT_RESOLVED))
        self.assertEqual(swift_problems(read_text(SWIFT_MANIFEST), resolved), [])


if __name__ == "__main__":
    unittest.main()
