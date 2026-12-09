"""Fixtures for the tools/deps tests: a minimal good npm workspace, its lockfile, Foundry configs,
and the port pin files (S1.2b, #21).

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


# One exact, scoped override (S1.2c, #52): solc's tmp at 0.2.6.
OVERRIDES = {"solc": {"tmp": "0.2.6"}}


def overridden_root_package():
    """`root_package()` with `OVERRIDES`."""
    root = root_package()
    root["overrides"] = copy.deepcopy(OVERRIDES)
    return root


def overridden_lock():
    """`good_lock()` plus solc, which depends on tmp at exactly 0.0.33, and tmp at 0.2.6: how npm locks
    `OVERRIDES`. The dependent keeps its own spec, and the copy it resolves has the override's version."""
    lock = good_lock()
    solc = registry_entry("solc", "0.8.24")
    solc["dependencies"] = {"tmp": "0.0.33"}
    lock["packages"]["node_modules/solc"] = solc
    lock["packages"]["node_modules/tmp"] = registry_entry("tmp", "0.2.6")
    return lock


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


KOTLIN_APT = "ports/kotlin/apt-packages.txt"
KOTLIN_MAVEN = "ports/kotlin/maven-jars.txt"
SWIFT_MANIFEST = "ports/swift/Package.swift"
SWIFT_RESOLVED = "ports/swift/Package.resolved"

# The eight apt packages of the Kotlin port (spec #21), with made-up versions. The real pins come from CI.
KOTLIN_PACKAGES = {
    "default-jre-headless": "2:1.0-1",
    "kotlin": "1.3.31+ds1-1",
    "libbcprov-java": "1.0-1",
    "libcommons-beanutils-java": "1.0-1",
    "libcommons-collections3-java": "1.0-1",
    "libcommons-lang-java": "1.0-1",
    "libcommons-logging-java": "1.0-1",
    "libezmorph-java": "1.0-1",
}

# The Kotlin port's one Maven Central jar (spec #21), with a made-up SHA-256. The real one comes from CI.
JSON_LIB_JAR = "net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar"
JAR_SHA256 = "0123456789abcdef" * 4
KOTLIN_JARS = {JSON_LIB_JAR: JAR_SHA256}

# The Swift port's packages: (url, exact version, SwiftPM identity), and a made-up git revision.
SWIFT_PACKAGES = [
    ("https://github.com/attaswift/BigInt.git", "5.4.0", "bigint"),
    ("https://github.com/krzyzanowskim/CryptoSwift.git", "1.8.0", "cryptoswift"),
    ("https://github.com/GigaBitcoin/secp256k1.swift.git", "0.25.1", "secp256k1.swift"),
]
REVISION = "0123456789abcdef0123456789abcdef01234567"


def apt_packages_text(packages=None):
    """`ports/kotlin/apt-packages.txt` text: one name=version line per package, sorted by name."""
    packages = KOTLIN_PACKAGES if packages is None else packages
    return "".join(f"{name}={version}\n" for name, version in sorted(packages.items()))


def maven_jars_text(jars=None):
    """`ports/kotlin/maven-jars.txt` text: one `<sha256>  <path>` line per jar, sorted by path."""
    jars = KOTLIN_JARS if jars is None else jars
    return "".join(f"{sha256}  {path}\n" for path, sha256 in sorted(jars.items()))


def package_swift(requirements=None):
    """A Package.swift like the port's. `requirements` maps a URL to the requirement text to use
    instead of its `exact:` one, such as 'from: "5.4.0"'."""
    reqs = {url: f'exact: "{version}"' for url, version, _ in SWIFT_PACKAGES}
    reqs.update(requirements or {})
    deps = "".join(f'        .package(url: "{url}", {reqs[url]}),\n' for url, _, _ in SWIFT_PACKAGES)
    return (
        "// swift-tools-version:5.9\n"
        "// NOT COMPILED in this environment: a header comment, as in the port.\n"
        "import PackageDescription\n"
        "\n"
        "let package = Package(\n"
        '    name: "TwoFactorAuthenticator",\n'
        "    platforms: [.iOS(.v16), .macOS(.v13)],\n"
        "    dependencies: [\n"
        f"{deps}"
        "    ],\n"
        "    targets: [\n"
        "        .target(\n"
        '            name: "TwoFactorAuthenticator",\n'
        "            dependencies: [\n"
        '                .product(name: "BigInt", package: "BigInt"),\n'
        '                .product(name: "P256K", package: "secp256k1.swift"),\n'
        "            ]\n"
        "        ),\n"
        "    ]\n"
        ")\n"
    )


def resolved_pin(url, version, identity, revision=REVISION):
    """One entry of Package.resolved's `pins`, as SwiftPM writes it for a URL package."""
    return {"identity": identity, "kind": "remoteSourceControl", "location": url,
            "state": {"revision": revision, "version": version}}


def package_resolved():
    """A Package.resolved (format 3) that pins exactly `SWIFT_PACKAGES`."""
    return {"originHash": "ab" * 32,
            "pins": [resolved_pin(url, version, identity) for url, version, identity in SWIFT_PACKAGES],
            "version": 3}


def good_tree():
    """A clean repository tree: relative POSIX path -> text."""
    return {
        "package.json": json.dumps(root_package()),
        WORKSPACE_DIR + "/package.json": json.dumps(workspace_package()),
        "package-lock.json": json.dumps(good_lock()),
        "contracts/foundry.toml": foundry_toml(".."),
        KOTLIN_APT: apt_packages_text(),
        KOTLIN_MAVEN: maven_jars_text(),
        SWIFT_MANIFEST: package_swift(),
        SWIFT_RESOLVED: json.dumps(package_resolved(), indent=2),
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
