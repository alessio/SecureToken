"""The committed tree pins the Kotlin and Swift ports' dependencies (S1.2b, #21): test case 3.

- `ports/kotlin/apt-packages.txt` lists exactly the eight packages, each pinned to one exact
  version, and not `libjson-lib-java`, which Ubuntu 24.04 does not package.
- `ports/kotlin/maven-jars.txt` passes `maven_pin_problems` and holds exactly the json-lib 2.4
  line. CI's `sha256sum --check --strict` checks its hash against the jar from Maven Central.
- `ports/swift/Package.swift` requires its three packages with `exact:` at the versions the spec
  names, `secp256k1.swift` at 0.25.1, and `ports/swift/Package.resolved` passes `swift_problems`
  with it, with the git revision of 0.25.1 that the spec names.

This stays red until the Lockfiles workflow commits Package.resolved.
"""
import json
import subprocess
import unittest
from pathlib import Path

from depcheck.ports import (
    KOTLIN_APT_PACKAGES, KOTLIN_MAVEN_JARS, apt_names, apt_pin_problems, maven_paths, maven_pin_problems,
    swift_dependencies, swift_problems,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
KOTLIN_APT = "ports/kotlin/apt-packages.txt"
KOTLIN_MAVEN = "ports/kotlin/maven-jars.txt"
SWIFT_MANIFEST = "ports/swift/Package.swift"
SWIFT_RESOLVED = "ports/swift/Package.resolved"

# The spec's table: the packages that provide run-tests.sh's default paths, except json-lib's,
# plus the JRE.
EIGHT = {
    "kotlin", "libbcprov-java", "libezmorph-java", "libcommons-beanutils-java",
    "libcommons-logging-java", "libcommons-collections3-java", "libcommons-lang-java",
    "default-jre-headless",
}
# json-lib 2.4 from Maven Central: the Java 5+ build (classifier jdk15).
JSON_LIB_JAR = "net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar"
# The spec's exact versions: BigInt and CryptoSwift as Package.swift named them with `from:`, and
# secp256k1.swift at 0.25.1, because 0.17.0 has no P256K product (Adviser decision on #21).
SWIFT_EXACT = {
    "https://github.com/attaswift/BigInt.git": "5.4.0",
    "https://github.com/krzyzanowskim/CryptoSwift.git": "1.8.0",
    "https://github.com/GigaBitcoin/secp256k1.swift.git": "0.25.1",
}
# The spec's git revision of secp256k1.swift 0.25.1, a lightweight tag.
SECP256K1_REVISION = "ba04e9db3567bf345af7334b8e9be5727a73cc42"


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
    def test_the_checker_knows_the_eight_packages(self):
        self.assertEqual(KOTLIN_APT_PACKAGES, EIGHT)

    def test_apt_packages_txt_is_tracked(self):
        self.assertIn(KOTLIN_APT, tracked())

    def test_it_lists_exactly_the_eight_packages(self):
        names = apt_names(read_text(KOTLIN_APT))
        self.assertEqual(sorted(names), sorted(EIGHT))

    def test_it_does_not_list_json_lib(self):
        self.assertNotIn("libjson-lib-java", apt_names(read_text(KOTLIN_APT)))

    def test_each_package_is_pinned_to_one_exact_version(self):
        self.assertEqual(apt_pin_problems(read_text(KOTLIN_APT)), [])


class KotlinMavenJarsTest(unittest.TestCase):
    def test_the_checker_knows_the_json_lib_jar(self):
        self.assertEqual(KOTLIN_MAVEN_JARS, {JSON_LIB_JAR})

    def test_maven_jars_txt_is_tracked(self):
        self.assertIn(KOTLIN_MAVEN, tracked())

    def test_it_passes_maven_pin_problems(self):
        self.assertEqual(maven_pin_problems(read_text(KOTLIN_MAVEN)), [])

    def test_it_holds_exactly_the_json_lib_line(self):
        text = read_text(KOTLIN_MAVEN)
        self.assertEqual(maven_paths(text), [JSON_LIB_JAR])
        self.assertEqual(len(text.splitlines()), 1)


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

    def test_secp256k1_swift_is_pinned_at_the_revision_of_0_25_1(self):
        resolved = json.loads(read_text(SWIFT_RESOLVED))
        [pin] = [p for p in resolved["pins"] if p.get("identity") == "secp256k1.swift"]
        self.assertEqual(pin["state"], {"revision": SECP256K1_REVISION, "version": "0.25.1"})


if __name__ == "__main__":
    unittest.main()
