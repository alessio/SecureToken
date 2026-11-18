"""Fixtures for the tools/deps tests: a minimal good npm workspace, its lockfile, and Foundry configs.

Every function returns a fresh copy, so a test can change it freely.
"""
import copy
import json
import os
import subprocess

REGISTRY = "https://registry.npmjs.org/"
INTEGRITY = "sha512-" + "A" * 86 + "=="
OZ = "@openzeppelin/contracts"
WORKSPACE_DIR = "packages/e2e-js"
WORKSPACE_NAME = "two-factor-token-tools"

_ROOT = {
    "name": "securetoken",
    "private": True,
    "workspaces": [WORKSPACE_DIR],
    "dependencies": {OZ: "5.0.2"},
}
_WORKSPACE = {
    "name": WORKSPACE_NAME,
    "version": "5.0.0",
    "private": True,
    "dependencies": {OZ: "5.0.2"},
}


def root_package():
    return copy.deepcopy(_ROOT)


def workspace_package():
    return copy.deepcopy(_WORKSPACE)


def workspaces():
    """The `workspaces` argument of `lockfile_problems`: workspace path -> its package.json."""
    return {WORKSPACE_DIR: workspace_package()}


def registry_entry(name, version):
    """A lockfile entry for a package from the npm registry."""
    base = name.rsplit("/", 1)[-1]
    return {"version": version, "resolved": f"{REGISTRY}{name}/-/{base}-{version}.tgz",
            "integrity": INTEGRITY, "license": "MIT"}


def good_lock():
    """The root, one workspace with its link, and one registry package (lockfileVersion 3)."""
    return {
        "name": "securetoken",
        "lockfileVersion": 3,
        "requires": True,
        "packages": {
            "": {"name": "securetoken", "workspaces": [WORKSPACE_DIR], "dependencies": {OZ: "5.0.2"}},
            "node_modules/" + OZ: registry_entry(OZ, "5.0.2"),
            "node_modules/" + WORKSPACE_NAME: {"resolved": WORKSPACE_DIR, "link": True},
            WORKSPACE_DIR: {"name": WORKSPACE_NAME, "version": "5.0.0", "dependencies": {OZ: "5.0.2"}},
        },
    }


def foundry_config(up):
    """A good `tomllib` config for a project `up` levels below the root (`up` is "..", "../..")."""
    return {
        "profile": {"default": {
            "src": "src",
            "test": "test",
            "remappings": [f"@openzeppelin/={up}/node_modules/@openzeppelin/"],
            "allow_paths": [f"{up}/node_modules"],
            "solc_version": "0.8.24",
        }},
        "invariant": {"runs": 256, "depth": 150, "fail_on_revert": False},
    }


def foundry_toml(up):
    """`foundry_config(up)` as foundry.toml text."""
    return (
        "[profile.default]\n"
        'src = "src"\n'
        'test = "test"\n'
        f'remappings = ["@openzeppelin/={up}/node_modules/@openzeppelin/"]\n'
        f'allow_paths = ["{up}/node_modules"]\n'
        'solc_version = "0.8.24"\n'
    )


def good_tree():
    """A clean repository tree: relative POSIX path -> text."""
    return {
        "package.json": json.dumps(root_package()),
        WORKSPACE_DIR + "/package.json": json.dumps(workspace_package()),
        "package-lock.json": json.dumps(good_lock()),
        "contracts/foundry.toml": foundry_toml(".."),
    }


def write_tree(root, files):
    """Create each relative POSIX path in `files` under `root` with the given text."""
    for rel, text in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)


def git_tree(root, files):
    """`write_tree`, then make `root` a git work tree that tracks every file."""
    write_tree(root, files)
    subprocess.run(["git", "init", "-q", root], check=True, capture_output=True)
    subprocess.run(["git", "-C", root, "add", "-A"], check=True, capture_output=True)
