"""Release artefacts: the standard-JSON input, the export, and the recompile check."""
import json
import os
import re
import subprocess

from deploytool.keccak import keccak256
from deploytool.links import is_link
from deploytool.sums import write_sums

CONTRACT = "TwoFactorToken"
SOLC_VERSION = "0.8.24+commit.e11b9ed9"
SOURCE_UNIT = "src/TwoFactorToken.sol"
ABI = "TwoFactorToken.abi.json"
STANDARD_INPUT = "TwoFactorToken.standard-input.json"
CREATION = "TwoFactorToken.bytecode.hex"
RUNTIME = "TwoFactorToken.deployed-bytecode.hex"
ARTEFACT_FILES = (ABI, STANDARD_INPUT, CREATION, RUNTIME)
OUTPUT_SELECTION = {"*": {"*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object", "metadata"]}}
_HEX = re.compile(r"^[0-9a-f]*$")


def dumps(obj) -> str:
    """The byte-stable JSON of every exported file."""
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def _inside(path: str, root: str) -> bool:
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return path == root or path.startswith(root + os.sep)


def standard_input(artifact: dict, project_root: str, repo_root: str) -> dict:
    """The standard-JSON input of `artifact`'s metadata, with the sources read from disk.

    Each source name is resolved against `project_root`, must stay inside `repo_root`, and its
    Keccak-256 must equal the metadata's (else the build is stale). ValueError otherwise.
    """
    try:
        meta = artifact["metadata"]
        names = meta["sources"]
        settings = meta["settings"]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"artifact has no metadata.{exc.args[0]}") from None
    sources = {}
    for name in sorted(names):
        if os.path.isabs(name):
            raise ValueError(f"source name {name} is absolute, outside the repository")
        path = os.path.normpath(os.path.join(project_root, name))
        if not _inside(path, repo_root):
            raise ValueError(f"source {name} resolves outside the repository")
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as exc:
            raise ValueError(f"cannot read source {name}: {exc.strerror}") from None
        if keccak256(data).hex() != names[name]["keccak256"].removeprefix("0x"):
            raise ValueError(f"source {name} differs from the build's metadata (stale build?)")
        try:
            sources[name] = {"content": data.decode("utf-8")}
        except UnicodeDecodeError:
            raise ValueError(f"source {name} is not UTF-8") from None
    return {
        "language": "Solidity",
        "sources": sources,
        "settings": {
            "remappings": list(settings.get("remappings", [])),
            "optimizer": settings["optimizer"],
            "metadata": settings.get("metadata", {}),
            "evmVersion": settings["evmVersion"],
            "libraries": settings.get("libraries", {}),
            "outputSelection": OUTPUT_SELECTION,
        },
    }


def hex_line(obj, what: str) -> str:
    """`0x` plus lower-case hex plus a newline, from a forge bytecode string."""
    if not isinstance(obj, str):
        raise ValueError(f"{what} is missing")
    body = obj.removeprefix("0x").lower()
    if not body or len(body) % 2 or not _HEX.fullmatch(body):
        raise ValueError(f"{what} is not complete hex (an unlinked library?)")
    return "0x" + body + "\n"


def export_artefacts(artifact: dict, project_root: str, repo_root: str, out_dir: str) -> list:
    """Write the four artefacts and SHA256SUMS into `out_dir`; return the five file names.

    `out_dir` is created if missing and must be empty (ValueError). Nothing is written if any
    input is bad.
    """
    # forge builds other contracts into the same folder, the testnet-only fast token (#160) among them.
    try:
        target = artifact["metadata"]["settings"]["compilationTarget"]
    except (KeyError, TypeError):
        target = None
    if target != {SOURCE_UNIT: CONTRACT}:
        raise ValueError(f"the artifact is not of {SOURCE_UNIT}:{CONTRACT}")
    if is_link(out_dir):
        raise ValueError(f"{out_dir} is a symlink")
    if os.path.exists(out_dir) and (not os.path.isdir(out_dir) or os.listdir(out_dir)):
        raise ValueError(f"{out_dir} is not an empty directory")
    try:
        abi = artifact["abi"]
        creation = hex_line(artifact["bytecode"]["object"], "bytecode.object")
        runtime = hex_line(artifact["deployedBytecode"]["object"], "deployedBytecode.object")
    except (KeyError, TypeError) as exc:
        raise ValueError(f"artifact has no {exc.args[0]}") from None
    files = {
        ABI: dumps(abi),
        STANDARD_INPUT: dumps(standard_input(artifact, project_root, repo_root)),
        CREATION: creation,
        RUNTIME: runtime,
    }
    os.makedirs(out_dir, exist_ok=True)
    for name, text in files.items():
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    write_sums(out_dir)
    return sorted([*files, "SHA256SUMS"])


def _run(cmd, stdin=None, timeout=300):
    """Run a command without a shell, in `/`, with no inherited variables."""
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd="/", env={}, timeout=timeout,
                          check=False)


def compile_problems(artefacts_dir: str, solc: str, timeout: int = 300) -> list:
    """Compile the release's standard-JSON input with `solc` and compare with the hex files.

    Returns the problems found. An OSError (solc cannot run) propagates.
    """
    if is_link(artefacts_dir):
        return [f"{artefacts_dir}: is a symlink, not read"]
    solc = os.path.abspath(solc)
    version = _run([solc, "--version"], timeout=timeout)
    if SOLC_VERSION not in version.stdout:
        return [f"{solc}: not solc {SOLC_VERSION} (reports {version.stdout.strip().splitlines()[-1:] or 'nothing'})"]
    problems, texts = [], {}
    for name in (STANDARD_INPUT, CREATION, RUNTIME):
        if os.path.islink(os.path.join(artefacts_dir, name)):
            problems.append(f"{artefacts_dir}/{name}: is a symlink, not read")
            continue
        try:
            with open(os.path.join(artefacts_dir, name), encoding="utf-8") as f:
                texts[name] = f.read()
        except OSError:
            problems.append(f"{artefacts_dir}/{name}: missing, cannot recompile")
    if problems:
        return problems
    # --no-import-callback: solc would otherwise read any file named in `urls` or imported, and its parse
    # errors quote the lines it read. Everything the compile needs is inline in the standard input.
    run = _run([solc, "--standard-json", "--no-import-callback"], stdin=texts[STANDARD_INPUT], timeout=timeout)
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return [f"solc --standard-json printed no JSON (exit {run.returncode})"]
    errors = [e.get("formattedMessage", e.get("message", "?")) for e in out.get("errors", [])
              if e.get("severity") == "error"]
    if errors:
        return [f"solc reported an error: {errors[0].strip()}"]
    try:
        built = out["contracts"][SOURCE_UNIT][CONTRACT]["evm"]
        got = {CREATION: built["bytecode"]["object"], RUNTIME: built["deployedBytecode"]["object"]}
    except (KeyError, TypeError):
        return [f"solc did not produce {SOURCE_UNIT}:{CONTRACT}"]
    for name, code in got.items():
        if "0x" + code.lower() + "\n" != texts[name]:
            problems.append(f"{artefacts_dir}/{name}: differs from what solc compiles from {STANDARD_INPUT}")
    return problems
