"""Shared test helpers: fixture loading and temporary repository trees (D1.2, #66)."""
import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
TOOL_DIR = HERE.parent
SCRIPT = TOOL_DIR / "deploy_tool.py"
RELEASE = "v0.1.0-testnet"
NOTICE = "> **Research code, not audited, testnet only.** Do not hold real value with this contract."
FULL_COMMIT = "c3dccf3608171ad25796c354cbfa716ca862c9fb"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


def run_latest():
    return load("run-latest.json")


def artifact():
    return load("artifact.json")


def expected_record():
    return load("expected-record.json")


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def release_md(extra=""):
    return f"# {RELEASE}\n\n{NOTICE}\n\n{extra}"


def make_project(root):
    """A repository-shaped tree holding the fixture sources: <root>/contracts/src and <root>/node_modules."""
    root = Path(root)
    shutil.copytree(FIXTURES / "sources" / "project" / "src", root / "contracts" / "src")
    shutil.copytree(FIXTURES / "sources" / "openzeppelin",
                    root / "node_modules" / "@openzeppelin" / "contracts")
    return root / "contracts"


def readme_md(extra=""):
    return f"# SecureToken\n\nA token.\n\n{NOTICE}\n\n{extra}"


def make_repo(root, record=None, release=True, readme=True):
    """A temporary repository with a root README.md, a record at deployments/sepolia/ and a release folder."""
    root = Path(root)
    if readme:
        write(root / "README.md", readme_md())
    rec = expected_record() if record is None else record
    write(root / "deployments" / "sepolia" / "TwoFactorToken.json", json.dumps(rec, indent=2) + "\n")
    if release:
        write(root / "releases" / RELEASE / "RELEASE.md", release_md())
    return root


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def sub(self, name):
        p = self.tmp / name
        p.mkdir(parents=True, exist_ok=True)
        return p


def changed(obj, **kw):
    out = copy.deepcopy(obj)
    out.update(kw)
    return out
