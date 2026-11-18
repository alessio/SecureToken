"""`cargo test`.

Sums every `test result: ok.` or `test result: FAILED.` line (`P passed; F failed; I ignored;
M measured; X filtered out`): the library, each binary, each integration test and the doc-tests
print one each. `failing` holds the path on every `test <path> ... FAILED` line; cargo's closing
`failures:` list repeats those paths without the `test` prefix. Run it with `--no-fail-fast`, or
cargo stops at the first failing target and the counts are short.

Unparsed when there is no `test result:` line (for example a build failure), or when the summed F
is not the number of FAILED lines.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, unparsed

SCHEMA = {"exit": EXIT, "passed": COUNT, "failed": COUNT, "ignored": COUNT, "failing": FAILING}

_RESULT = re.compile(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; "
                     r"(\d+) measured; (\d+) filtered out\b")
_FAILED = re.compile(r"^test (.+) \.\.\. FAILED\s*$")


def parse(lines, exit_code):
    totals = [0, 0, 0, 0, 0]
    targets = 0
    failed_lines = []
    for line in lines:
        m = _RESULT.match(line)
        if m:
            targets += 1
            totals = [t + int(g) for t, g in zip(totals, m.groups())]
            continue
        m = _FAILED.match(line)
        if m:
            failed_lines.append(m.group(1))
    if targets == 0:
        return unparsed(exit_code)
    passed, failed, ignored, measured, filtered_out = totals
    if failed != len(failed_lines):
        return unparsed(exit_code)
    return Result({"exit": exit_code, "passed": passed, "failed": failed, "ignored": ignored,
                   "failing": ids(failed_lines)},
                  {"targets": targets, "measured": measured, "filtered_out": filtered_out})
