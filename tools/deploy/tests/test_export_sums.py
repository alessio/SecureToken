"""Spec #66 tests 9 and 10: export_artefacts and the SHA256SUMS helpers."""
import hashlib
import json
import os
import shutil
import subprocess
import unittest

from deploytool.artefacts import export_artefacts
from deploytool.sums import sums_problems, write_sums

from tests.helpers import TmpCase, artifact, make_project

FILES = ["TwoFactorToken.abi.json", "TwoFactorToken.bytecode.hex",
         "TwoFactorToken.deployed-bytecode.hex", "TwoFactorToken.standard-input.json"]


class ExportCase(TmpCase):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.tmp)
        self.art = artifact()

    def export(self, name="out"):
        out = self.tmp / name
        names = export_artefacts(self.art, str(self.project), str(self.tmp), str(out))
        return out, names


class TestExport(ExportCase):
    def test_writes_exactly_five_files(self):
        out, names = self.export()
        self.assertEqual(sorted(os.listdir(out)), sorted(FILES + ["SHA256SUMS"]))
        self.assertEqual(sorted(names), sorted(FILES + ["SHA256SUMS"]))

    def test_two_exports_are_byte_identical(self):
        a, _ = self.export("a")
        b, _ = self.export("b")
        for name in os.listdir(a):
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)

    def test_sums_lists_four_sorted_lines(self):
        out, _ = self.export()
        lines = (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self.assertEqual([l.split("  ", 1)[1] for l in lines], FILES)
        for line in lines:
            digest, name = line.split("  ", 1)
            self.assertEqual(digest, hashlib.sha256((out / name).read_bytes()).hexdigest())

    def test_contents(self):
        out, _ = self.export()
        self.assertEqual(json.loads((out / FILES[0]).read_text(encoding="utf-8")), self.art["abi"])
        creation = (out / "TwoFactorToken.bytecode.hex").read_text(encoding="ascii")
        self.assertRegex(creation, r"^0x[0-9a-f]+\n$")
        self.assertEqual(creation, "0x" + self.art["bytecode"]["object"].removeprefix("0x").lower() + "\n")
        runtime = (out / "TwoFactorToken.deployed-bytecode.hex").read_text(encoding="ascii")
        self.assertEqual(runtime, "0x" + self.art["deployedBytecode"]["object"].removeprefix("0x").lower() + "\n")

    def test_json_is_sorted_indented_and_newline_terminated(self):
        out, _ = self.export()
        for name in ("TwoFactorToken.abi.json", "TwoFactorToken.standard-input.json"):
            text = (out / name).read_text(encoding="utf-8")
            self.assertEqual(text, json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n")

    def test_refuses_a_non_empty_folder(self):
        out = self.sub("full")
        (out / "x").write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError):
            export_artefacts(self.art, str(self.project), str(self.tmp), str(out))
        self.assertEqual(os.listdir(out), ["x"])

    def test_accepts_an_empty_folder(self):
        out = self.sub("empty")
        export_artefacts(self.art, str(self.project), str(self.tmp), str(out))
        self.assertEqual(len(os.listdir(out)), 5)

    def test_another_contract_is_refused(self):
        # The fast token (#160) is almost the same contract, and forge builds it into the same folder.
        for target in ({"script/fast/FastRecoveryToken.sol": "FastRecoveryToken"}, {"src/TwoFactorToken.sol": "Other"}, {"script/Other.sol": "TwoFactorToken"}, {}, None):
            self.art["metadata"]["settings"]["compilationTarget"] = target
            with self.assertRaisesRegex(ValueError, "src/TwoFactorToken.sol:TwoFactorToken"):
                self.export()
            self.assertFalse((self.tmp / "out").exists())

    def test_an_artifact_without_usable_metadata_is_refused(self):
        for bad in ({}, {"metadata": {}}, {"metadata": None}, {"metadata": {"settings": []}}):
            self.art = bad
            with self.assertRaisesRegex(ValueError, "src/TwoFactorToken.sol:TwoFactorToken"):
                self.export()

    def test_unlinked_library_placeholder_is_refused(self):
        self.art["bytecode"]["object"] = "0x6080__$" + "a" * 34 + "$__6080"
        with self.assertRaises(ValueError):
            self.export()

    def test_stale_build_writes_nothing(self):
        f = self.project / "src" / "TwoFactorToken.sol"
        f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse((self.tmp / "out").exists() and os.listdir(self.tmp / "out"))


class TestSums(TmpCase):
    def setUp(self):
        super().setUp()
        self.d = self.sub("art")
        (self.d / "b.txt").write_bytes(b"bee\n")
        (self.d / "a.txt").write_bytes(b"ay\n")
        (self.d / ".gitkeep").write_bytes(b"")

    def sums(self):
        return write_sums(str(self.d))

    def test_write_then_check(self):
        text = self.sums()
        self.assertEqual(sums_problems(str(self.d)), [])
        self.assertEqual((self.d / "SHA256SUMS").read_text(encoding="utf-8"), text)
        ay, bee = hashlib.sha256(b"ay\n").hexdigest(), hashlib.sha256(b"bee\n").hexdigest()
        self.assertEqual(text, ay + "  a.txt\n" + bee + "  b.txt\n")

    def test_one_byte_changed(self):
        self.sums()
        (self.d / "a.txt").write_bytes(b"az\n")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("a.txt", probs[0])

    def test_extra_file(self):
        self.sums()
        (self.d / "c.txt").write_bytes(b"c")
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("c.txt", probs[0])

    def test_missing_file(self):
        self.sums()
        (self.d / "b.txt").unlink()
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("b.txt", probs[0])

    def test_one_space_separator(self):
        self.sums()
        sums = self.d / "SHA256SUMS"
        sums.write_text(sums.read_text(encoding="utf-8").replace("  a.txt", " a.txt"), encoding="utf-8")
        probs = sums_problems(str(self.d))
        self.assertTrue(probs)
        self.assertTrue(any("SHA256SUMS" in p for p in probs))

    def test_upper_case_digest(self):
        self.sums()
        sums = self.d / "SHA256SUMS"
        first, rest = sums.read_text(encoding="utf-8").split("\n", 1)
        sums.write_text(first.upper().replace("A.TXT", "a.txt") + "\n" + rest, encoding="utf-8")
        self.assertEqual(len(sums_problems(str(self.d))), 1)

    def test_unsorted(self):
        self.sums()
        sums = self.d / "SHA256SUMS"
        lines = sums.read_text(encoding="utf-8").splitlines()
        sums.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
        self.assertEqual(len(sums_problems(str(self.d))), 1)

    def test_missing_trailing_newline(self):
        self.sums()
        sums = self.d / "SHA256SUMS"
        sums.write_text(sums.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
        self.assertEqual(len(sums_problems(str(self.d))), 1)

    def test_subdirectory(self):
        self.sums()
        (self.d / "sub").mkdir()
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("sub", probs[0])

    def test_write_refuses_a_subdirectory(self):
        (self.d / "sub").mkdir()
        with self.assertRaises(ValueError):
            self.sums()

    def test_no_sums_file(self):
        probs = sums_problems(str(self.d))
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("SHA256SUMS", probs[0])

    def test_not_a_directory(self):
        probs = sums_problems(str(self.tmp / "nope"))
        self.assertEqual(len(probs), 1)

    def test_write_is_idempotent_and_ignores_its_own_file(self):
        first = self.sums()
        self.assertEqual(self.sums(), first)

    @unittest.skipUnless(shutil.which("sha256sum"), "sha256sum not on PATH")
    def test_sha256sum_strict_check_passes(self):
        self.sums()
        r = subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"], cwd=self.d,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
