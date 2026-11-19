"""packages/e2e-js/compile.js.

Reads `errors: E warnings: W` and `bytecode bytes: B`. `compared` holds `errors`; `info` holds
`warnings` and `bytecode_bytes` (the creation bytecode size, for the EIP-170 risk). compile.js
exits 0 even when the token does not compile, so `errors` is what matters.

Unparsed unless there is exactly one `errors:` line.
"""
import re

from ._common import COUNT, EXIT, Result, unparsed

SCHEMA = {"exit": EXIT, "errors": COUNT}

_COUNTS = re.compile(r"^errors: (\d+) warnings: (\d+)\s*$")
_BYTECODE = re.compile(r"^bytecode bytes: (\d+)\s*$")


def parse(lines, exit_code):
    counts = [m for m in (_COUNTS.match(line) for line in lines) if m]
    sizes = [m for m in (_BYTECODE.match(line) for line in lines) if m]
    if len(counts) != 1:
        return unparsed(exit_code)
    errors, warnings = (int(g) for g in counts[0].groups())
    info = {"warnings": warnings}
    if len(sizes) == 1:
        info["bytecode_bytes"] = int(sizes[0].group(1))
    return Result({"exit": exit_code, "errors": errors}, info)
