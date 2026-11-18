"""S1.2b (#21), test case 4: the only imported file that S1.2b changes is ports/swift/Package.swift.

Its three `from:` requirements become `exact:`, with secp256k1.swift at 0.25.1. The three new pin
files, ports/kotlin/apt-packages.txt, ports/kotlin/maven-jars.txt and ports/swift/Package.resolved,
are not imported, so the manifest does not list them.
"""
import os
import unittest

from importcheck.manifest import load_manifest
from importcheck.reasons import split_reasons

MANIFEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "manifest.json")

S12B_TAG = "S1.2b (#21): "
PACKAGE_SWIFT = "ports/swift/Package.swift"
# The reason the spec gives, word for word.
S12B_REASON = ("S1.2b (#21): the three dependencies are pinned with exact: (was from:), "
               "as the Swift README requires; secp256k1.swift is pinned at 0.25.1 (was from: \"0.17.0\"), "
               "because 0.17.0 has no P256K product and 0.25.x is the only line upstream supports.")
# Package.swift was byte-identical to the ZIP until S1.2b, so its old sha256 is its source_sha256.
SOURCE_SHA256 = "bd610ea2691fd8ddef6736aab992404566bc456d949066e5fee34fbba309c995"
NEW_FILES = ("ports/kotlin/apt-packages.txt", "ports/kotlin/maven-jars.txt", "ports/swift/Package.resolved")


class S12bScopeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_target = {e.target: e for e in load_manifest(MANIFEST).entries}

    def test_entries_with_an_s12b_reason_are_exactly_package_swift(self):
        tagged = {t for t, e in self.by_target.items()
                  if e.change is not None and any(r.startswith(S12B_TAG) for r in split_reasons(e.change))}
        self.assertEqual(tagged, {PACKAGE_SWIFT})

    def test_package_swift_has_the_spec_reason_alone(self):
        self.assertEqual(self.by_target[PACKAGE_SWIFT].change, S12B_REASON)

    def test_package_swift_keeps_its_source_hash(self):
        entry = self.by_target[PACKAGE_SWIFT]
        self.assertEqual(entry.source_sha256, SOURCE_SHA256)
        self.assertNotEqual(entry.sha256, SOURCE_SHA256)

    def test_the_new_pin_files_are_not_imported(self):
        for target in NEW_FILES:
            with self.subTest(target=target):
                self.assertNotIn(target, self.by_target)


if __name__ == "__main__":
    unittest.main()
