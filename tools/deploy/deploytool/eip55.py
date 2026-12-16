"""EIP-55 mixed-case checksum addresses."""
import re

from deploytool.keccak import keccak256

_HEX40 = re.compile(r"^0x[0-9a-fA-F]{40}$")


def to_checksum(addr: str) -> str:
    """The EIP-55 form of `addr` (`0x` plus 40 hex digits in any case); ValueError otherwise."""
    if not isinstance(addr, str) or not _HEX40.fullmatch(addr):
        raise ValueError(f"not an address: {addr!r}")
    digits = addr[2:].lower()
    h = keccak256(digits.encode("ascii")).hex()
    return "0x" + "".join(c.upper() if c.isalpha() and int(h[i], 16) >= 8 else c for i, c in enumerate(digits))


def is_checksummed(addr: str) -> bool:
    """True only for the exact EIP-55 form (all-lower and all-upper are not accepted)."""
    try:
        return to_checksum(addr) == addr
    except ValueError:
        return False
