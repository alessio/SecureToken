"""The verdict (spec #22): `judge(job, compared, registry) -> Verdict`, by exact comparison.

Without a gap, a result MEETS its job's `expect` or MISSES it. With a gap, a result equal to the
gap's `observed` is a KNOWN_GAP, one equal to `expect` is GAP_FIXED (remove the gap), and any
other is GAP_CHANGED, worse or not: a gap cannot go stale or hide a regression. Comparison is
type-exact, so `true` never equals `1`.
"""
from enum import Enum

from cicheck.registry import Registry


class Verdict(Enum):
    MEETS = "MEETS"
    KNOWN_GAP = "KNOWN_GAP"
    MISSED = "MISSED"
    GAP_CHANGED = "GAP_CHANGED"
    GAP_FIXED = "GAP_FIXED"

    @property
    def passes(self) -> bool:
        """Whether the job is green: only MEETS and KNOWN_GAP are."""
        return self in (Verdict.MEETS, Verdict.KNOWN_GAP)


class UnknownJobError(LookupError):
    """The job is not in the registry."""


def same(a, b) -> bool:
    """Exact JSON equality: equal values of the same type at every level."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def judge(job: str, compared: dict, registry: Registry) -> Verdict:
    """The verdict for `compared`, the parsed result of `job`."""
    if job not in registry.jobs:
        raise UnknownJobError(job)
    expect = registry.jobs[job].expect
    gap = registry.known_gaps.get(job)
    if gap is None:
        return Verdict.MEETS if same(compared, expect) else Verdict.MISSED
    if same(compared, gap.observed):
        return Verdict.KNOWN_GAP
    if same(compared, expect):
        return Verdict.GAP_FIXED
    return Verdict.GAP_CHANGED
