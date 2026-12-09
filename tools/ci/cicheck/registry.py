"""The baseline registry, tools/ci/baselines.json (spec #22): `load(path) -> Registry`.

    {"version": 1, "jobs": {<job-id>: <job>}, "known_gaps": {<job-id>: <gap>}}

- A job has `parser` (a known parser), `expect` (exactly the keys of its parser's `compared`,
  with an int `exit` where the parser compares it, as every parser but `echidna` does; `failing`,
  where the parser has it, must be `[]`), `stated` (the claim, quoted), `source` (the file that
  states it) and an optional `note`.
- A gap has `issue` (an int above 0: an open `type:bug`, which audit_gaps.py checks), `observed`
  (exactly what `compared` must equal) and `reason`. Its id is a job id. Its `observed` differs
  from that job's `expect`, and has the same keys or is the unparsed form
  `{"exit": <int>, "unparsed": true}`. An unparsed gap on a contract job is rejected.

Unknown keys, duplicate keys, and values that no parser could produce raise RegistryError.

Policy rule 2, as amended by decision 3 on #37 (#41): `item_changes(job, observed)` lists each
test, property or mutant whose list of names differs between `job.expect` and `observed`, and a
gap is coarse (`is_coarse(job, observed)`) when there is none. A parser's lists of names are the
fields of its schema marked `names`. Precision only labels a gap; the verdict never reads it.
"""
import json
import re
from dataclasses import dataclass
from itertools import zip_longest
from types import MappingProxyType
from typing import List, Mapping, Optional, Tuple

from cicheck import parsers

# Jobs whose gaps must be at least parsed (policy rule 2): the contract jobs (#22, #23).
CONTRACT_PARSERS = frozenset({"forge", "echidna", "mutants"})

_JOB_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
_TOP_KEYS = {"version", "jobs", "known_gaps"}
_JOB_KEYS = {"parser", "expect", "stated", "source"}
_JOB_OPTIONAL = {"note"}
_GAP_KEYS = {"issue", "observed", "reason"}


class RegistryError(ValueError):
    """The registry cannot be read, or breaks the schema."""


@dataclass(frozen=True)
class Job:
    parser: str
    expect: dict
    stated: str
    source: str
    note: Optional[str] = None


@dataclass(frozen=True)
class Gap:
    issue: int
    observed: dict
    reason: str


@dataclass(frozen=True)
class Registry:
    jobs: Mapping[str, Job]
    known_gaps: Mapping[str, Gap]


def load(path) -> Registry:
    """Read and check the registry at `path`."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise RegistryError(f"cannot read {path}: {exc}") from None
    return loads(text, str(path))


def loads(text: str, name: str = "registry") -> Registry:
    """Check the registry JSON in `text`; `name` labels errors."""
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except RegistryError as exc:
        raise RegistryError(f"{name}: {exc}") from None
    except ValueError as exc:
        raise RegistryError(f"{name}: not valid JSON: {exc}") from None
    try:
        return _registry(data)
    except RegistryError as exc:
        raise RegistryError(f"{name}: {exc}") from None


def is_unparsed(observed: dict) -> bool:
    """Whether `observed` is the unparsed form `{"exit": <int>, "unparsed": true}`."""
    return (isinstance(observed, dict) and set(observed) == {"exit", "unparsed"}
            and observed["unparsed"] is True and type(observed["exit"]) is int)


def item_changes(job: Job, observed: dict) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """`(name, expected_list, observed_list)` for each name whose list of names differs.

    The lists of names are the fields of the job's parser marked `names`: `failing`, `echidna`'s
    `passing` and `failed`, and `mutants`' `killed`, `survived` and `skipped`. None means that the
    name is in none of them on that side. The changes are sorted by name, and an unparsed
    `observed` has none.

    No parser prints a name in two lists of one side, but a hand-written entry may. The lists that
    such a name left are paired, in schema order, with the lists it joined, one change per pair,
    so that a change in any list of names is listed. A list with no partner gets None, even when
    the name is in another list on that side.
    """
    if is_unparsed(observed):
        return []
    lists = [key for key, field in parsers.schema(job.parser).items() if field.names]
    names = {name for side in (job.expect, observed) for key in lists for name in side[key]}
    changes = []
    for name in sorted(names):
        before = [key for key in lists if name in job.expect[key]]
        after = [key for key in lists if name in observed[key]]
        left = [key for key in before if key not in after]
        joined = [key for key in after if key not in before]
        changes.extend((name, old, new) for old, new in zip_longest(left, joined))
    return changes


def is_coarse(job: Job, observed: dict) -> bool:
    """Policy rule 2 (#41): true unless `observed` names what differs from `job.expect`.

    A gap is precise when its `observed` is parsed and a list of names differs from the job's
    `expect`. It is coarse when it is unparsed, or its parser names nothing, or only a count or the
    exit code is off.
    """
    return not item_changes(job, observed)


def _no_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise RegistryError(f"duplicate key {key!r}")
        seen[key] = value
    return seen


def _no_constant(name):
    raise RegistryError(f"{name} is not allowed")


def _registry(data) -> Registry:
    _object(data, "the registry", _TOP_KEYS)
    if data["version"] != 1 or type(data["version"]) is not int:
        raise RegistryError(f"version must be 1, not {data['version']!r}")
    jobs_data = _mapping(data["jobs"], "jobs")
    gaps_data = _mapping(data["known_gaps"], "known_gaps")
    jobs = {job_id: _job(job_id, entry) for job_id, entry in jobs_data.items()}
    gaps = {job_id: _gap(job_id, entry, jobs) for job_id, entry in gaps_data.items()}
    return Registry(MappingProxyType(jobs), MappingProxyType(gaps))


def _job(job_id, entry) -> Job:
    where = f"jobs.{job_id}"
    if not _JOB_ID.fullmatch(job_id):
        raise RegistryError(f"{where}: a job id is lower-case letters, digits and hyphens")
    _object(entry, where, _JOB_KEYS, _JOB_OPTIONAL)
    parser = entry["parser"]
    if not isinstance(parser, str) or parser not in parsers.NAMES:
        raise RegistryError(f"{where}.parser: unknown parser {parser!r}; known: "
                            f"{', '.join(sorted(parsers.NAMES))}")
    expect = entry["expect"]
    _compared(expect, parser, f"{where}.expect")
    if expect.get("failing"):
        raise RegistryError(f"{where}.expect.failing must be []: an expected failure is only "
                            "ever a known gap with a type:bug")
    for key in ("stated", "source"):
        _text(entry[key], f"{where}.{key}")
    note = entry.get("note")
    if "note" in entry:
        _text(note, f"{where}.note")
    return Job(parser, expect, entry["stated"], entry["source"], note)


def _gap(job_id, entry, jobs) -> Gap:
    where = f"known_gaps.{job_id}"
    if job_id not in jobs:
        raise RegistryError(f"{where}: {job_id!r} is not a job")
    _object(entry, where, _GAP_KEYS)
    issue = entry["issue"]
    if type(issue) is not int or issue <= 0:
        raise RegistryError(f"{where}.issue must be an int above 0 (an open type:bug), "
                            f"not {issue!r}")
    _text(entry["reason"], f"{where}.reason")
    job = jobs[job_id]
    observed = entry["observed"]
    if is_unparsed(observed):
        if job.parser in CONTRACT_PARSERS:
            raise RegistryError(f"{where}.observed: an unparsed gap on a contract job "
                                f"({job.parser}) is rejected; fix the wiring or the parser "
                                "(policy rule 2)")
    else:
        if isinstance(observed, dict) and "unparsed" in observed:
            raise RegistryError(f"{where}.observed: the unparsed form is exactly "
                                '{"exit": <int>, "unparsed": true}')
        _compared(observed, job.parser, f"{where}.observed")
    # Both passed the parser's schema, so equal values also have equal types.
    if observed == job.expect:
        raise RegistryError(f"{where}.observed equals the job's expect: remove the gap")
    return Gap(issue, observed, entry["reason"])


def _compared(value, parser, where):
    """Check that `value` has exactly the keys of `parser`'s `compared`, with valid values."""
    fields = parsers.schema(parser)
    if not isinstance(value, dict):
        raise RegistryError(f"{where} must be an object with the keys {', '.join(fields)}")
    missing = [k for k in fields if k not in value]
    extra = sorted(k for k in value if k not in fields)
    if missing or extra:
        raise RegistryError(f"{where} must have exactly the keys of the {parser} parser "
                            f"({', '.join(fields)}): missing {missing}, unknown {extra}")
    for key, field in fields.items():
        if not field.accepts(value[key]):
            raise RegistryError(f"{where}.{key} must be {field.description}, "
                                f"not {value[key]!r}")


def _object(value, where, required, optional=frozenset()):
    if not isinstance(value, dict):
        raise RegistryError(f"{where} must be an object")
    missing = sorted(required - set(value))
    if missing:
        raise RegistryError(f"{where}: missing key {', '.join(repr(k) for k in missing)}")
    unknown = sorted(set(value) - required - set(optional))
    if unknown:
        raise RegistryError(f"{where}: unknown key {', '.join(repr(k) for k in unknown)}")


def _mapping(value, where):
    if not isinstance(value, dict):
        raise RegistryError(f"{where} must be an object")
    return value


def _text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{where} must be a non-empty string")
