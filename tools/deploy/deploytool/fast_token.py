"""The testnet-only fast token (FT.A, #160): the real contract with a recovery delay of minutes.

The copy is made from the real contract, never edited by hand, so that a test on the fast token is a test of the real
code. It must never reach mainnet: its constructor refuses every chain but Sepolia and local anvil.
"""
import os

from deploytool.links import is_link

SOURCE = "contracts/src/TwoFactorToken.sol"
TARGET = "contracts/script/fast/FastRecoveryToken.sol"
WRITE = "python3 tools/deploy/deploy_tool.py fast-token write"

_PRAGMA = "pragma solidity ^0.8.24;\n"
_ERROR = "    error DelayTooShort();\n"
_GUARD = "        if (recoveryDelay_ < MIN_RECOVERY_DELAY) revert DelayTooShort();\n"
# (a line of the real contract, what replaces it). Each line must be there exactly once.
_CHANGES = (
    (_PRAGMA, "// TESTNET ONLY, never for mainnet or for value: the recovery delay is minutes, not days.\n"
              f"// Made from {SOURCE} by `{WRITE}`. Do not edit.\n" + _PRAGMA),
    ("contract TwoFactorToken is ERC20, EIP712 {\n", "contract FastRecoveryToken is ERC20, EIP712 {\n"),
    ("    uint256 public constant MIN_RECOVERY_DELAY = 2 days;\n",
     "    uint256 public constant MIN_RECOVERY_DELAY = 5 minutes;\n"),
    (_ERROR, _ERROR + "    error TestChainOnly();\n"),
    (_GUARD, "        if (block.chainid != 11155111 && block.chainid != 31337) revert TestChainOnly();\n" + _GUARD),
)


def derive(source: str) -> str:
    """The fast token's source. ValueError if a line it changes is not in `source` exactly once."""
    for old, new in _CHANGES:
        found = source.count(old)
        if found != 1:
            raise ValueError(f"{SOURCE}: want this line exactly once, found {found}: {old.strip()}")
        source = source.replace(old, new)
    return source


def _path(repo_root, name):
    """The path of `name`. ValueError if it, or a folder on the way to it from the root, is a symlink."""
    path = repo_root
    for part in name.split("/"):
        path = os.path.join(path, part)
        if is_link(path):
            raise ValueError(f"{path} is a symlink; symlinks are not followed")
    return path


def _read(repo_root, name):
    with open(_path(repo_root, name), encoding="utf-8", newline="") as f:
        return f.read()


def fast_token_problems(repo_root: str) -> list:
    """Empty if the committed copy is exactly what `derive` makes. ValueError or OSError if a file is unusable."""
    want = derive(_read(repo_root, SOURCE))
    try:
        found = _read(repo_root, TARGET)
    except FileNotFoundError:
        return [f"{TARGET}: is missing: run {WRITE}"]
    return [] if found == want else [f"{TARGET}: is not the copy of {SOURCE}: run {WRITE}"]


def write_fast_token(repo_root: str) -> None:
    text = derive(_read(repo_root, SOURCE))
    path = _path(repo_root, TARGET)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
