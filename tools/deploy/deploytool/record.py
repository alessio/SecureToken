"""Deployment records: built from forge's run-latest.json, validated field by field."""
import os
import re

from deploytool.eip55 import is_checksummed, to_checksum
from deploytool.networks import NETWORKS

CONTRACT = "TwoFactorToken"
SOLC = "0.8.24"
MIN_DELAY = 172800
MAX_DELAY = 2592000
KEYS = ["contract", "network", "chainId", "address", "txHash", "blockNumber", "deployer", "constructorArgs",
        "compiler", "commit", "release", "verified", "walkthrough", "revertChecks"]
ARG_KEYS = ["name", "symbol", "supply", "recoveryDelay"]
COMPILER_KEYS = ["solc", "optimizer", "runs", "evmVersion"]
WALK_KEYS = ["step", "txHash", "blockNumber"]
REVERT_KEYS = ["check", "error", "block"]
ZERO = "0x" + "0" * 40
_TX = re.compile(r"^0x[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_SUPPLY = re.compile(r"^[1-9][0-9]*$")
_STEP = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_ERROR = re.compile(r"^[A-Z][A-Za-z0-9]*$")
_RELEASE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# The name of a release folder (releases/README.md) and of the release in a new record. Every part is short, so that
# a key cannot pass as one.
_VERSION_TAG = re.compile(r"v[0-9]{1,4}(\.[0-9]{1,4}){2}(-[a-z]{1,16}(\.?[0-9]{1,4})?)?")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_version_tag(value) -> bool:
    return isinstance(value, str) and _VERSION_TAG.fullmatch(value) is not None


def _hex_int(value, what: str) -> int:
    try:
        return int(value, 16)
    except (TypeError, ValueError):
        raise ValueError(f"{what} is not a hex number: {value!r}") from None


def build_record(run: dict, artifact: dict, *, network: str, release: str, commit: str) -> dict:
    """The deployment record of the single TwoFactorToken CREATE in forge's `run-latest.json`.

    The run must hold exactly one CREATE transaction of any contract, and it must be TwoFactorToken
    (stricter than "one TwoFactorToken CREATE": a run that creates anything else is refused).

    ValueError (naming the cause) for anything the spec refuses.
    """
    if network not in NETWORKS:
        # not echoed: a mistyped value may be a key
        raise ValueError(f"this network may not have a record (allowed: {', '.join(sorted(NETWORKS))})")
    if not is_version_tag(release):  # not echoed either
        raise ValueError("release must be a version tag, for example v0.1.0-testnet")
    if run.get("chain") != NETWORKS[network]["chainId"]:
        raise ValueError(f"run chain {run.get('chain')!r} is not the chain of {network} "
                         f"({NETWORKS[network]['chainId']})")
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise ValueError("commit must be 40 lower-case hex digits (a full commit SHA)")
    short = run.get("commit")
    if not isinstance(short, str) or not short or not commit.startswith(short):
        raise ValueError(f"commit {commit} does not start with the run's commit {short!r}")
    creates = [t for t in run.get("transactions", []) if t.get("transactionType") == "CREATE"]
    if len(creates) != 1 or creates[0].get("contractName") != CONTRACT:
        raise ValueError(f"want exactly one CREATE in the run, and it of {CONTRACT}; found {len(creates)}")
    tx = creates[0]
    receipts = [r for r in run.get("receipts", []) if r.get("transactionHash") == tx.get("hash")]
    if len(receipts) != 1:
        raise ValueError(f"want exactly one receipt for {tx.get('hash')}, found {len(receipts)}")
    receipt = receipts[0]
    if receipt.get("status") != "0x1":
        raise ValueError(f"receipt status is {receipt.get('status')!r}, not 0x1")
    address = tx.get("contractAddress")
    if receipt.get("contractAddress") != address:
        raise ValueError("receipt and transaction name different contract addresses")
    creation = artifact["bytecode"]["object"].removeprefix("0x").lower()
    sent = tx["transaction"]["input"].removeprefix("0x").lower()
    if not creation or not sent.startswith(creation):
        raise ValueError("the transaction input does not start with the artifact's creation code "
                         "(wrong or stale artifact)")
    try:
        name, symbol, supply, delay = tx["arguments"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("the CREATE has no four constructor arguments") from None
    meta = artifact["metadata"]
    settings = meta["settings"]
    return {
        "contract": CONTRACT,
        "network": network,
        "chainId": NETWORKS[network]["chainId"],
        "address": to_checksum(address),
        "txHash": receipt["transactionHash"].lower(),
        "blockNumber": _hex_int(receipt.get("blockNumber"), "receipt blockNumber"),
        "deployer": to_checksum(tx["transaction"]["from"]),
        "constructorArgs": {"name": name, "symbol": symbol, "supply": str(supply), "recoveryDelay": int(delay)},
        "compiler": {"solc": meta["compiler"]["version"].split("+", 1)[0],
                     "optimizer": settings["optimizer"]["enabled"],
                     "runs": settings["optimizer"]["runs"],
                     "evmVersion": settings["evmVersion"]},
        "commit": commit,
        "release": release,
        "verified": "",
        "walkthrough": [],
        "revertChecks": [],
    }


def _release_notes_exist(repo_root, release):
    folder = os.path.join(repo_root, "releases", release)
    notes = os.path.join(folder, "RELEASE.md")
    return (os.path.isdir(folder) and not os.path.islink(folder)
            and os.path.isfile(notes) and not os.path.islink(notes))


def _keys_problems(obj, want, where):
    """Problems for a dict that must have exactly the keys `want`; the second item is True if it does."""
    if not isinstance(obj, dict):
        return [f"{where}: must be an object"], False
    out = [f"{where}: unknown key {k!r}" for k in obj if k not in want]
    out += [f"{where}: missing key {k!r}" for k in want if k not in obj]
    return out, not out


def _check_args(a, where):
    out, ok = _keys_problems(a, ARG_KEYS, where)
    if not ok:
        return out
    for key in ("name", "symbol"):
        if not isinstance(a[key], str) or not a[key]:
            out.append(f"{where}.{key}: must be a non-empty string")
    if not isinstance(a["supply"], str) or not _SUPPLY.fullmatch(a["supply"]):
        out.append(f"{where}.supply: must be a positive decimal string without sign or leading zero")
    d = a["recoveryDelay"]
    if not _is_int(d) or not MIN_DELAY <= d <= MAX_DELAY:
        out.append(f"{where}.recoveryDelay: must be an integer from {MIN_DELAY} to {MAX_DELAY}")
    return out


def _check_compiler(c, where):
    out, ok = _keys_problems(c, COMPILER_KEYS, where)
    if not ok:
        return out
    if c["solc"] != SOLC:
        out.append(f"{where}.solc: must be {SOLC!r} (the pin in tools/deps)")
    if not isinstance(c["optimizer"], bool):
        out.append(f"{where}.optimizer: must be a boolean")
    if not _is_int(c["runs"]) or c["runs"] < 0:
        out.append(f"{where}.runs: must be a non-negative integer")
    if not isinstance(c["evmVersion"], str) or not c["evmVersion"]:
        out.append(f"{where}.evmVersion: must be a non-empty string")
    return out


def _check_list(items, keys, where, floor, block_key, checks):
    """Shared walk over walkthrough / revertChecks entries; `checks(entry, where)` returns problems."""
    if not isinstance(items, list):
        return [f"{where}: must be a list"]
    out = []
    for i, entry in enumerate(items):
        w = f"{where}[{i}]"
        bad, ok = _keys_problems(entry, keys, w)
        out += bad
        if not ok:
            continue
        out += checks(entry, w)
        b = entry[block_key]
        if not _is_int(b) or b < 0:
            out.append(f"{w}.{block_key}: must be a non-negative integer")
        elif b < floor:
            out.append(f"{w}.{block_key}: {b} is before the deployment block {floor}")
    return out


def _walk_checks(entry, w):
    out = []
    if not isinstance(entry["step"], str) or not _STEP.fullmatch(entry["step"]):
        out.append(f"{w}.step: must match {_STEP.pattern}")
    if not isinstance(entry["txHash"], str) or not _TX.fullmatch(entry["txHash"]):
        out.append(f"{w}.txHash: must be 0x plus 64 lower-case hex digits")
    return out


def _revert_checks(entry, w):
    out = []
    if not isinstance(entry["check"], str) or not _STEP.fullmatch(entry["check"]):
        out.append(f"{w}.check: must match {_STEP.pattern}")
    if not isinstance(entry["error"], str) or not _ERROR.fullmatch(entry["error"]):
        out.append(f"{w}.error: must match {_ERROR.pattern}")
    return out


def record_problems(record: dict, *, path: str, repo_root: str, networks: dict = NETWORKS) -> list:
    """Every problem of a deployment record at `path` (relative to the repository); [] when valid.

    Each problem names the file and the field.
    """
    parts = path.replace(os.sep, "/").split("/")
    if len(parts) < 3 or parts[-3] != "deployments":
        return [f"{path}: a record lives at deployments/<network>/<contract>.json"]
    folder, filename = parts[-2], parts[-1]
    if folder not in networks:
        return [f"{path}: network folder {folder!r} may not hold records (allowed: {', '.join(sorted(networks))})"]
    if not isinstance(record, dict):
        return [f"{path}: record must be a JSON object"]
    problems = [f"{path}: {p}" for p in _keys_problems(record, KEYS, "record")[0]]

    def bad(field, text):
        problems.append(f"{path}: {field}: {text}")

    def has(k):
        return k in record

    if has("contract"):
        c = record["contract"]
        if not isinstance(c, str) or filename != f"{c}.json":
            bad("contract", f"the file name must be <contract>.json, got {filename} for contract {c!r}")
    if has("network") and record["network"] != folder:
        bad("network", f"{record['network']!r} is not the folder {folder!r}")
    if has("chainId") and (not _is_int(record["chainId"]) or record["chainId"] != networks[folder]["chainId"]):
        bad("chainId", f"must be {networks[folder]['chainId']} for {folder}")
    for field in ("address", "deployer"):
        if has(field):
            v = record[field]
            if not is_checksummed(v):
                bad(field, "must be an EIP-55 checksummed address")
            elif v == ZERO:
                bad(field, "must not be the zero address")
    if has("txHash") and (not isinstance(record["txHash"], str) or not _TX.fullmatch(record["txHash"])):
        bad("txHash", "must be 0x plus 64 lower-case hex digits")
    block = 0
    if has("blockNumber"):
        b = record["blockNumber"]
        if not _is_int(b) or b < 0:
            bad("blockNumber", "must be a non-negative integer")
        else:
            block = b
    if has("commit") and (not isinstance(record["commit"], str) or not _COMMIT.fullmatch(record["commit"])):
        bad("commit", "must be 40 lower-case hex digits")
    if has("constructorArgs"):
        problems += [f"{path}: {p}" for p in _check_args(record["constructorArgs"], "constructorArgs")]
    if has("compiler"):
        problems += [f"{path}: {p}" for p in _check_compiler(record["compiler"], "compiler")]
    if has("release"):
        r = record["release"]
        if not isinstance(r, str) or not _RELEASE.fullmatch(r) or not _release_notes_exist(repo_root, r):
            bad("release", f"releases/{r}/RELEASE.md must exist as a regular file in a real folder (no symlinks)")
    if has("verified"):
        v = record["verified"]
        want = f"{networks[folder]['explorer']}/address/{record.get('address')}#code"
        if v != "" and v != want:
            bad("verified", f"must be empty or exactly {want}")
    if has("walkthrough"):
        found = _check_list(record["walkthrough"], WALK_KEYS, "walkthrough", block, "blockNumber", _walk_checks)
        problems += [f"{path}: {p}" for p in found]
        w = record["walkthrough"]
        if isinstance(w, list):
            hashes = [e.get("txHash") for e in w if isinstance(e, dict)]
            if len(set(map(str, hashes))) != len(hashes):
                bad("walkthrough", "a txHash is repeated")
    if has("revertChecks"):
        found = _check_list(record["revertChecks"], REVERT_KEYS, "revertChecks", block, "block", _revert_checks)
        problems += [f"{path}: {p}" for p in found]
    return problems
