"""Port pin checks (S1.2b, #21): test cases 1 and 2, on fixtures.

1. `apt_pin_problems`: `ports/kotlin/apt-packages.txt` holds one `name=version` line per Ubuntu
   package, sorted by name, and nothing else.
1b. `maven_pin_problems`: `ports/kotlin/maven-jars.txt` holds one `<sha256>  <path>` line per jar
   (`sha256sum` check format), with a Maven Central repository path, sorted by path, and nothing else.
2. `swift_problems`: every `.package(url: …)` in Package.swift uses `exact:`, and Package.resolved
   pins exactly those package identities, at those versions, each with a 40-hex git revision.
"""
import unittest

from depcheck import InputError
from depcheck.ports import (
    KOTLIN_APT_PACKAGES,
    KOTLIN_MAVEN_JARS,
    apt_names,
    apt_pin_problems,
    maven_paths,
    maven_pin_problems,
    package_identity,
    swift_dependencies,
    swift_pin_problems,
    swift_problems,
    swift_requirement_problems,
)
from fixture import (
    JAR_SHA256, JSON_LIB_JAR, KOTLIN_PACKAGES, REVISION, SWIFT_PACKAGES, apt_packages_text,
    maven_jars_text, package_resolved, package_swift, resolved_pin,
)

BIGINT, CRYPTOSWIFT, SECP = (url for url, _, _ in SWIFT_PACKAGES)


class AptPinProblemsTest(unittest.TestCase):
    """Test case 1."""

    def test_an_exact_pin_passes(self):
        self.assertEqual(apt_pin_problems("kotlin=1.3.31+ds1-1\n"), [])

    def test_the_eight_packages_pass(self):
        self.assertEqual(apt_pin_problems(apt_packages_text()), [])

    def test_epochs_tildes_and_a_missing_final_newline_pass(self):
        text = "default-jre-headless=2:1.21-75+exp1\nlibbcprov-java=1.77-1~24.04.1"
        self.assertEqual(apt_pin_problems(text), [])

    def test_a_name_with_no_version_is_reported(self):
        [problem] = apt_pin_problems("kotlin\n")
        self.assertIn("line 1", problem)
        self.assertIn("kotlin", problem)

    def test_a_wildcard_is_reported(self):
        for line in ("kotlin=*", "kotlin=1.3*", "kotlin=1.3.31+ds1-?"):
            with self.subTest(line=line):
                [problem] = apt_pin_problems(line + "\n")
                self.assertIn("line 1", problem)

    def test_a_range_is_reported(self):
        for line in ("kotlin>=1.3", "kotlin<<1.4", "kotlin (>= 1.3)"):
            with self.subTest(line=line):
                [problem] = apt_pin_problems(line + "\n")
                self.assertIn("line 1", problem)

    def test_other_inexact_or_malformed_lines_are_reported(self):
        # An empty version, spaces, a release instead of a version, a carriage return, an
        # inline comment, a version that does not start with a digit, and an upper-case name.
        for line in ("kotlin=", "kotlin = 1.3", "kotlin=1.3 ", " kotlin=1.3", "kotlin/noble",
                     "kotlin=1.3\r", "kotlin=1.3 # pinned", "kotlin=latest", "Kotlin=1.3",
                     "kotlin==1.3", "=1.3"):
            with self.subTest(line=line):
                [problem] = apt_pin_problems(line + "\n")
                self.assertIn("line 1", problem)

    def test_a_duplicate_name_is_reported(self):
        [problem] = apt_pin_problems("kotlin=1.3.31+ds1-1\nkotlin=1.3.31+ds1-2\n")
        self.assertIn("line 2", problem)
        self.assertIn("kotlin", problem)

    def test_unsorted_lines_are_reported(self):
        [problem] = apt_pin_problems("libbcprov-java=1.77-1\nkotlin=1.3.31+ds1-1\n")
        self.assertIn("line 2", problem)
        self.assertIn("kotlin", problem)

    def test_a_blank_line_is_reported(self):
        for text, line in (("kotlin=1.3.31+ds1-1\n\nlibbcprov-java=1.77-1\n", 2),
                           ("kotlin=1.3.31+ds1-1\n   \nlibbcprov-java=1.77-1\n", 2),
                           ("kotlin=1.3.31+ds1-1\n\n", 2),
                           ("\nkotlin=1.3.31+ds1-1\n", 1)):
            with self.subTest(text=text):
                [problem] = apt_pin_problems(text)
                self.assertIn(f"line {line}", problem)

    def test_a_comment_line_is_reported(self):
        for comment in ("# pinned from CI", "  # indented"):
            with self.subTest(comment=comment):
                [problem] = apt_pin_problems(comment + "\nkotlin=1.3.31+ds1-1\n")
                self.assertIn("line 1", problem)

    def test_an_empty_file_is_reported(self):
        for text in ("", "\n"):
            with self.subTest(text=text):
                self.assertEqual(len(apt_pin_problems(text)), 1)

    def test_each_bad_line_is_reported(self):
        text = "# x\nkotlin\n\nlibbcprov-java=*\ndefault-jre-headless=1-1\n"
        # The comment, the missing version, the blank line, the wildcard, and the last line, out of order.
        self.assertEqual(len(apt_pin_problems(text)), 5)

    def test_text_is_required(self):
        with self.assertRaises(InputError):
            apt_pin_problems(b"kotlin=1.3.31+ds1-1\n")


class AptNamesTest(unittest.TestCase):
    def test_names_in_file_order(self):
        self.assertEqual(apt_names("libbcprov-java=1.77-1\nkotlin=1.3.31+ds1-1\n"),
                         ["libbcprov-java", "kotlin"])

    def test_names_of_malformed_lines_are_included(self):
        self.assertEqual(apt_names("kotlin\nkotlin>=1.3\nlibbcprov-java=*\n"),
                         ["kotlin", "kotlin", "libbcprov-java"])

    def test_blank_and_comment_lines_have_no_name(self):
        self.assertEqual(apt_names("# x\n\nkotlin=1.3.31+ds1-1\n"), ["kotlin"])


class KotlinPackagesTest(unittest.TestCase):
    def test_the_eight_packages_of_the_spec(self):
        self.assertEqual(KOTLIN_APT_PACKAGES, frozenset(KOTLIN_PACKAGES))
        self.assertEqual(len(KOTLIN_APT_PACKAGES), 8)

    def test_json_lib_is_not_an_apt_package(self):
        # Ubuntu 24.04 does not package it, so it comes from Maven Central (maven-jars.txt).
        self.assertNotIn("libjson-lib-java", KOTLIN_APT_PACKAGES)

    def test_the_one_maven_jar_of_the_spec(self):
        self.assertEqual(KOTLIN_MAVEN_JARS, frozenset({JSON_LIB_JAR}))
        self.assertEqual(JSON_LIB_JAR, "net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar")


H = JAR_SHA256  # a well-formed SHA-256: 64 lower-case hex digits


class MavenPinProblemsTest(unittest.TestCase):
    """Test case 1b."""

    def test_the_json_lib_line_passes(self):
        self.assertEqual(maven_pin_problems(f"{H}  net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar\n"), [])

    def test_the_fixture_passes(self):
        self.assertEqual(maven_pin_problems(maven_jars_text()), [])

    def test_other_well_formed_paths_pass(self):
        # No classifier, a one-segment group, a deep group, and a missing final newline.
        for path in ("org/example/foo/1.0.0/foo-1.0.0.jar", "junit/junit/4.13.2/junit-4.13.2.jar",
                     "org/bouncycastle/bcprov-jdk18on/1.77/bcprov-jdk18on-1.77.jar",
                     "net/sf/ezmorph/ezmorph/1.0.6/ezmorph-1.0.6-sources.jar"):
            with self.subTest(path=path):
                self.assertEqual(maven_pin_problems(f"{H}  {path}"), [])

    def test_several_sorted_jars_pass(self):
        text = (f"{H}  net/sf/ezmorph/ezmorph/1.0.6/ezmorph-1.0.6.jar\n"
                f"{H}  net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar\n")
        self.assertEqual(maven_pin_problems(text), [])

    def test_a_hash_that_is_not_64_lower_case_hex_digits_is_reported(self):
        for sha in (H[:63], H.upper(), H + "0", "g" * 64, "-" * 64, "sha256:" + H[:57]):
            with self.subTest(sha=sha):
                [problem] = maven_pin_problems(f"{sha}  {JSON_LIB_JAR}\n")
                self.assertIn("line 1", problem)
                self.assertIn("SHA-256", problem)

    def test_a_placeholder_hash_is_reported(self):
        # No real SHA-256 is one hex digit 64 times. 64 zeros is the placeholder that
        # tools/deps/README.md uses to read a new jar's hash from CI, so it must never pass.
        for sha in ("0" * 64, "f" * 64, "a" * 64):
            with self.subTest(sha=sha):
                [problem] = maven_pin_problems(f"{sha}  {JSON_LIB_JAR}\n")
                self.assertIn("line 1", problem)
                self.assertIn("placeholder", problem)

    def test_one_space_or_another_separator_is_reported(self):
        # sha256sum's check format is the hash, two spaces, then the path.
        for sep in (" ", "\t", " *", "\t\t", ""):
            with self.subTest(sep=sep):
                [problem] = maven_pin_problems(f"{H}{sep}{JSON_LIB_JAR}\n")
                self.assertIn("line 1", problem)
                self.assertIn("two spaces", problem)

    def test_an_absolute_path_is_reported(self):
        [problem] = maven_pin_problems(f"{H}  /{JSON_LIB_JAR}\n")
        self.assertIn("line 1", problem)
        self.assertIn("absolute", problem)

    def test_a_dot_dot_or_empty_segment_is_reported(self):
        for path in ("net/sf/../json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar",
                     "../net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar",
                     "net/./sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar",
                     "net/sf//json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar"):
            with self.subTest(path=path):
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)
                self.assertIn("segment", problem)

    def test_a_file_name_that_does_not_match_its_directories_is_reported(self):
        for path in ("net/sf/json-lib/json-lib/2.4/json-lib-2.5-jdk15.jar",   # the spec's example
                     "net/sf/json-lib/json-lib/2.4/json-lob-2.4-jdk15.jar",   # another artifact
                     "net/sf/json-lib/json-lib/2.4/json-lib-2.4.1.jar",       # a longer version
                     "net/sf/json-lib/json-lib/2.4/json-lib-2.4-.jar",        # an empty classifier
                     "net/sf/json-lib/json-lib/2.4.jar/json-lib-2.4.jar",     # the version ends in .jar
                     "net/sf/json-lib/json-lib/2.4/json-lib.jar"):
            with self.subTest(path=path):
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)
                self.assertIn("does not match", problem)

    def test_a_path_without_group_artifact_and_version_directories_is_reported(self):
        for path in ("json-lib/2.4/json-lib-2.4-jdk15.jar", "2.4/json-lib-2.4-jdk15.jar",
                     "json-lib-2.4-jdk15.jar"):
            with self.subTest(path=path):
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)

    def test_a_snapshot_version_is_reported(self):
        for version in ("2.4-SNAPSHOT", "2.4-snapshot"):
            with self.subTest(version=version):
                path = f"net/sf/json-lib/json-lib/{version}/json-lib-{version}-jdk15.jar"
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)
                self.assertIn("SNAPSHOT", problem)

    def test_a_range_or_floating_version_is_reported(self):
        for version in ("[2.4,2.5)", "(,2.4]", "[2.4]", "2.4,2.5", "LATEST", "RELEASE"):
            with self.subTest(version=version):
                path = f"net/sf/json-lib/json-lib/{version}/json-lib-{version}.jar"
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)
                self.assertIn("version", problem)

    def test_a_path_that_does_not_end_in_jar_is_reported(self):
        for path in ("net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.pom",
                     "net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar.sha1",
                     "net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.JAR"):
            with self.subTest(path=path):
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)
                self.assertIn(".jar", problem)

    def test_whitespace_or_other_characters_in_the_path_are_reported(self):
        for path in (JSON_LIB_JAR + " ", " " + JSON_LIB_JAR, JSON_LIB_JAR + "\r",
                     "net/sf/json-lib/json-lib/2.4/json lib-2.4.jar", "net\\sf/json-lib/json-lib/2.4/json-lib-2.4.jar",
                     JSON_LIB_JAR + " # pinned"):
            with self.subTest(path=path):
                [problem] = maven_pin_problems(f"{H}  {path}\n")
                self.assertIn("line 1", problem)

    def test_a_duplicate_path_is_reported(self):
        other = H[::-1]  # another well-formed SHA-256 (64 times "f" is a placeholder)
        [problem] = maven_pin_problems(f"{H}  {JSON_LIB_JAR}\n{other}  {JSON_LIB_JAR}\n")
        self.assertIn("line 2", problem)
        self.assertIn(JSON_LIB_JAR, problem)

    def test_unsorted_lines_are_reported(self):
        text = (f"{H}  net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar\n"
                f"{H}  net/sf/ezmorph/ezmorph/1.0.6/ezmorph-1.0.6.jar\n")
        [problem] = maven_pin_problems(text)
        self.assertIn("line 2", problem)
        self.assertIn("ezmorph", problem)

    def test_a_blank_line_is_reported(self):
        line = f"{H}  {JSON_LIB_JAR}\n"
        for text, n in ((line + "\n", 2), ("\n" + line, 1), (line + "   \n", 2)):
            with self.subTest(text=text):
                [problem] = maven_pin_problems(text)
                self.assertIn(f"line {n}", problem)

    def test_a_comment_line_is_reported(self):
        for comment in ("# json-lib 2.4 from Maven Central", "  # indented"):
            with self.subTest(comment=comment):
                [problem] = maven_pin_problems(f"{comment}\n{H}  {JSON_LIB_JAR}\n")
                self.assertIn("line 1", problem)

    def test_an_empty_file_is_reported(self):
        for text in ("", "\n"):
            with self.subTest(text=text):
                self.assertEqual(len(maven_pin_problems(text)), 1)

    def test_each_bad_line_is_reported(self):
        text = (f"# x\n{H[:63]}  {JSON_LIB_JAR}\n\n{H} /abs/x/1/x-1.jar\n"
                f"{H}  net/sf/ezmorph/ezmorph/1.0.6/ezmorph-1.0.6.jar\n")
        # The comment, the short hash, the blank line, the one space, and the last line, out of order.
        self.assertEqual(len(maven_pin_problems(text)), 5)

    def test_text_is_required(self):
        with self.assertRaises(InputError):
            maven_pin_problems(f"{H}  {JSON_LIB_JAR}\n".encode())


class MavenPathsTest(unittest.TestCase):
    def test_paths_in_file_order(self):
        text = f"{H}  b/b/1/b-1.jar\n{H}  a/a/1/a-1.jar\n"
        self.assertEqual(maven_paths(text), ["b/b/1/b-1.jar", "a/a/1/a-1.jar"])

    def test_paths_of_malformed_lines_are_included(self):
        text = f"{H} {JSON_LIB_JAR}\n{H[:10]}  {JSON_LIB_JAR}\n{H}\t/abs/x.jar\n"
        self.assertEqual(maven_paths(text), [JSON_LIB_JAR, JSON_LIB_JAR, "/abs/x.jar"])

    def test_blank_comment_and_hash_only_lines_have_no_path(self):
        self.assertEqual(maven_paths(f"# x\n\n{H}\n{H}  {JSON_LIB_JAR}\n"), [JSON_LIB_JAR])


class PackageIdentityTest(unittest.TestCase):
    def test_last_path_component_without_git_in_lower_case(self):
        for url, identity in (("https://github.com/attaswift/BigInt.git", "bigint"),
                              ("https://github.com/GigaBitcoin/secp256k1.swift.git", "secp256k1.swift"),
                              ("https://github.com/apple/swift-docc-plugin", "swift-docc-plugin"),
                              ("https://github.com/apple/swift-docc-plugin/", "swift-docc-plugin")):
            with self.subTest(url=url):
                self.assertEqual(package_identity(url), identity)


class SwiftDependenciesTest(unittest.TestCase):
    def test_the_url_packages_with_their_requirements(self):
        deps = swift_dependencies(package_swift({CRYPTOSWIFT: 'from: "1.8.0"'}))
        self.assertEqual([(d.url, d.identity, d.version) for d in deps],
                         [(BIGINT, "bigint", "5.4.0"), (CRYPTOSWIFT, "cryptoswift", None),
                          (SECP, "secp256k1.swift", "0.25.1")])
        self.assertEqual(deps[1].requirement, 'from: "1.8.0"')

    def test_products_are_not_packages(self):
        # `.product(name:package:)` names a package, but it does not declare one.
        self.assertEqual(len(swift_dependencies(package_swift())), 3)

    def test_comments_are_ignored(self):
        text = package_swift().replace(
            "    dependencies: [\n",
            "    dependencies: [\n"
            '        // .package(url: "https://github.com/a/b.git", from: "1.0.0"),\n'
            '        /* .package(url: "https://github.com/c/d.git", branch: "main"),\n'
            '           /* nested */ .package(url: "https://github.com/e/f.git", from: "1.0.0") */\n', 1)
        self.assertEqual([d.identity for d in swift_dependencies(text)],
                         ["bigint", "cryptoswift", "secp256k1.swift"])

    def test_a_package_added_later_is_found(self):
        # As in CryptoSwift's own manifest: `package.dependencies.append(.package(...))`.
        text = package_swift() + 'package.dependencies.append(.package(url: "https://x/y.git", exact: "1.0.0"))\n'
        self.assertEqual(swift_dependencies(text)[-1].identity, "y")

    def test_strings_may_hold_comment_markers_and_parentheses(self):
        text = package_swift().replace('name: "TwoFactorAuthenticator",\n',
                                       'name: "Two//Factor /* (Authenticator",\n')
        self.assertEqual(len(swift_dependencies(text)), 3)

    def test_unbalanced_or_unterminated_input_is_unusable(self):
        for text in ('.package(url: "https://x/y.git", exact: "1.0.0"\n',
                     '/* .package(url: "https://x/y.git", exact: "1.0.0")\n',
                     '.package(url: "https://x/y.git, exact: "1.0.0")\n'):
            with self.subTest(text=text):
                with self.assertRaises(InputError):
                    swift_dependencies(text)


class SwiftProblemsTest(unittest.TestCase):
    """Test case 2."""

    def test_three_exact_packages_and_a_matching_resolved_pass(self):
        self.assertEqual(swift_problems(package_swift(), package_resolved()), [])

    def test_resolved_format_2_passes(self):
        resolved = package_resolved()
        resolved["version"] = 2
        del resolved["originHash"]
        self.assertEqual(swift_problems(package_swift(), resolved), [])

    def test_floating_requirements_are_reported(self):
        for requirement in ('from: "5.4.0"', '.upToNextMajor(from: "5.4.0")', '.upToNextMinor(from: "5.4.0")',
                            'branch: "main"', f'revision: "{REVISION}"', '"5.4.0"..<"6.0.0"',
                            '"5.4.0"..."5.4.9"', '.exact("5.4.0")'):
            with self.subTest(requirement=requirement):
                [problem] = swift_problems(package_swift({BIGINT: requirement}), package_resolved())
                self.assertIn("Package.swift", problem)
                self.assertIn(BIGINT, problem)

    def test_an_exact_requirement_that_is_not_a_full_version_is_reported(self):
        for version in ("5.4", "v5.4.0", "5.4.0.1", ""):
            with self.subTest(version=version):
                problems = swift_problems(package_swift({BIGINT: f'exact: "{version}"'}), package_resolved())
                self.assertTrue(any("Package.swift" in p and BIGINT in p for p in problems), problems)

    def test_a_package_that_is_not_a_url_package_is_reported(self):
        text = package_swift().replace("    dependencies: [\n",
                                       '    dependencies: [\n        .package(path: "../Local"),\n', 1)
        [problem] = swift_problems(text, package_resolved())
        self.assertIn("path:", problem)

    def test_a_package_declared_twice_is_reported(self):
        text = package_swift().replace("    dependencies: [\n",
                                       f'    dependencies: [\n        .package(url: "{BIGINT}", exact: "5.4.0"),\n', 1)
        [problem] = swift_problems(text, package_resolved())
        self.assertIn("bigint", problem)

    def test_a_pin_at_another_version_is_reported(self):
        resolved = package_resolved()
        resolved["pins"][0]["state"]["version"] = "5.4.1"
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("Package.resolved", problem)
        self.assertIn("5.4.1", problem)

    def test_a_missing_pin_is_reported(self):
        resolved = package_resolved()
        del resolved["pins"][2]
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("secp256k1.swift", problem)

    def test_an_extra_pin_is_reported(self):
        resolved = package_resolved()
        resolved["pins"].append(resolved_pin("https://github.com/apple/swift-docc-plugin", "1.4.3",
                                             "swift-docc-plugin"))
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("swift-docc-plugin", problem)

    def test_a_revision_that_is_not_40_hex_characters_is_reported(self):
        for revision in (REVISION[:39], REVISION[:7], REVISION + "0", REVISION.upper(), "g" * 40, None, 40):
            with self.subTest(revision=revision):
                resolved = package_resolved()
                resolved["pins"][1]["state"]["revision"] = revision
                [problem] = swift_problems(package_swift(), resolved)
                self.assertIn("cryptoswift", problem)
                self.assertIn("revision", problem)

    def test_a_missing_revision_or_state_is_reported(self):
        for change in ("revision", "state"):
            with self.subTest(change=change):
                resolved = package_resolved()
                if change == "state":
                    del resolved["pins"][1]["state"]
                else:
                    del resolved["pins"][1]["state"]["revision"]
                problems = swift_problems(package_swift(), resolved)
                self.assertTrue(problems)
                self.assertTrue(all("cryptoswift" in p for p in problems), problems)

    def test_a_branch_pin_is_reported(self):
        resolved = package_resolved()
        resolved["pins"][0]["state"] = {"branch": "main", "revision": REVISION}
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("bigint", problem)

    def test_a_pin_from_another_location_is_reported(self):
        resolved = package_resolved()
        resolved["pins"][0]["location"] = "https://github.com/someone-else/BigInt.git"
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("someone-else", problem)

    def test_a_package_pinned_twice_is_reported(self):
        resolved = package_resolved()
        resolved["pins"].append(resolved_pin(BIGINT, "5.4.0", "bigint"))
        [problem] = swift_problems(package_swift(), resolved)
        self.assertIn("bigint", problem)

    def test_an_unknown_resolved_format_is_reported(self):
        for version in (1, 4, "3", None):
            with self.subTest(version=version):
                resolved = package_resolved()
                resolved["version"] = version
                self.assertEqual(len(swift_problems(package_swift(), resolved)), 1)

    def test_malformed_pins_are_reported(self):
        for pins in (None, {}, "x"):
            with self.subTest(pins=pins):
                resolved = package_resolved()
                resolved["pins"] = pins
                self.assertEqual(len(swift_problems(package_swift(), resolved)), 1)
        resolved = package_resolved()
        resolved["pins"].append("not an object")
        self.assertEqual(len(swift_problems(package_swift(), resolved)), 1)

    def test_a_resolved_that_is_not_an_object_is_unusable(self):
        with self.assertRaises(InputError):
            swift_problems(package_swift(), [])

    def test_the_two_parts(self):
        # swift_problems is the manifest's problems, then the pins' problems, each named by file.
        text = package_swift({BIGINT: 'from: "5.4.0"'})
        resolved = package_resolved()
        resolved["pins"][1]["state"]["version"] = "1.8.1"
        self.assertEqual(len(swift_requirement_problems(text)), 1)
        self.assertEqual(len(swift_pin_problems(text, resolved)), 1)
        self.assertEqual(swift_problems(text, resolved),
                         ["Package.swift: " + p for p in swift_requirement_problems(text)]
                         + ["Package.resolved: " + p for p in swift_pin_problems(text, resolved)])


if __name__ == "__main__":
    unittest.main()
