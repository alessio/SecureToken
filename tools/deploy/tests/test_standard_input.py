"""Spec #66 test 8: standard_input from a temporary project tree."""
import tempfile
import unittest
from pathlib import Path

from deploytool.artefacts import standard_input

from tests.helpers import TmpCase, artifact, make_project

OUTPUT_SELECTION = {"*": {"*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object", "metadata"]}}


class TestStandardInput(TmpCase):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.tmp)
        self.art = artifact()

    def build(self, art=None):
        return standard_input(art or self.art, str(self.project), str(self.tmp))

    def test_sources_keys_equal_metadata(self):
        si = self.build()
        self.assertEqual(sorted(si["sources"]), sorted(self.art["metadata"]["sources"]))
        self.assertEqual(len(si["sources"]), 16)

    def test_contents_are_the_files(self):
        si = self.build()
        text = (self.project / "src" / "TwoFactorToken.sol").read_text(encoding="utf-8")
        self.assertEqual(si["sources"]["src/TwoFactorToken.sol"], {"content": text})

    def test_settings(self):
        si = self.build()
        meta = self.art["metadata"]["settings"]
        self.assertEqual(si["language"], "Solidity")
        self.assertEqual(si["settings"], {
            "remappings": meta["remappings"], "optimizer": meta["optimizer"], "metadata": meta["metadata"],
            "evmVersion": "cancun", "libraries": {}, "outputSelection": OUTPUT_SELECTION})
        self.assertNotIn("compilationTarget", si["settings"])
        self.assertEqual(list(si), ["language", "sources", "settings"])

    def test_edited_source_names_the_file(self):
        f = self.project / "src" / "TwoFactorToken.sol"
        f.write_text(f.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaises(ValueError) as cm:
            self.build()
        self.assertIn("src/TwoFactorToken.sol", str(cm.exception))

    def test_edited_dependency_names_the_file(self):
        f = self.tmp / "node_modules/@openzeppelin/contracts/utils/Context.sol"
        f.write_bytes(f.read_bytes().replace(b"msg.sender", b"msg.sendeR", 1))
        with self.assertRaises(ValueError) as cm:
            self.build()
        self.assertIn("Context.sol", str(cm.exception))

    def test_missing_file(self):
        (self.project / "src" / "TwoFactorToken.sol").unlink()
        with self.assertRaises(ValueError) as cm:
            self.build()
        self.assertIn("TwoFactorToken.sol", str(cm.exception))

    def test_name_outside_the_repo(self):
        art = artifact()
        meta = art["metadata"]["sources"]
        meta["../../etc/passwd"] = meta.pop("src/TwoFactorToken.sol")
        with self.assertRaises(ValueError) as cm:
            self.build(art)
        self.assertIn("outside", str(cm.exception))

    def test_absolute_name(self):
        art = artifact()
        meta = art["metadata"]["sources"]
        meta["/etc/passwd"] = meta.pop("src/TwoFactorToken.sol")
        with self.assertRaises(ValueError):
            self.build(art)

    def test_symlink_out_of_the_repo(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        outside = Path(other.name)
        (outside / "x.sol").write_text("x", encoding="utf-8")
        f = self.project / "src" / "TwoFactorToken.sol"
        f.unlink()
        f.symlink_to(outside / "x.sol")
        with self.assertRaises(ValueError) as cm:
            self.build()
        self.assertIn("outside", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
