"""Port pin checks (S1.2b, #21): the Kotlin port's Ubuntu packages and Maven Central jar, and the
Swift port's packages.

- `ports/kotlin/apt-packages.txt` holds one `name=version` line per Ubuntu package, sorted by
  name, and nothing else: `apt_pin_problems(text)`. `apt_names(text)` lists the names, so the
  caller can compare them with `KOTLIN_APT_PACKAGES`.
- `ports/kotlin/maven-jars.txt` holds one `<sha256>  <path>` line per jar, in `sha256sum` check
  format, with the jar's path in the Maven repository layout, sorted by path, and nothing else:
  `maven_pin_problems(text)`. `maven_paths(text)` lists the paths, so the caller can compare them
  with `KOTLIN_MAVEN_JARS`. CI checks the hashes with `sha256sum --check --strict`.
- `ports/swift/Package.swift` requires each package with `exact:`, and `Package.resolved` pins
  exactly those packages, at those versions, each at a full git revision: `swift_problems`, which
  is `swift_requirement_problems` (the manifest) plus `swift_pin_problems` (the resolved file).

The Rust port needs no check here: the import manifest pins `ports/rust/Cargo.lock` byte for byte.
Every check returns a list of problems; an empty list means it passed.
"""
import re
from dataclasses import dataclass
from typing import Optional

from depcheck.errors import InputError
from depcheck.npm import is_exact_version

# The packages that provide run-tests.sh's default paths, except json-lib's, plus the
# distribution's JRE (spec #21).
KOTLIN_APT_PACKAGES = frozenset({
    "kotlin", "libbcprov-java", "libezmorph-java", "libcommons-beanutils-java",
    "libcommons-logging-java", "libcommons-collections3-java", "libcommons-lang-java",
    "default-jre-headless",
})

# Ubuntu 24.04 does not package json-lib, so json-lib 2.4 comes from Maven Central: the Java 5+
# build (classifier jdk15). run-tests.sh reads it through JSON_JAR (spec #21).
KOTLIN_MAVEN_JARS = frozenset({"net/sf/json-lib/json-lib/2.4/json-lib-2.4-jdk15.jar"})

# The Package.resolved formats that keep their pins in a top-level "pins" list.
RESOLVED_FORMATS = (2, 3)

# Debian policy: a package name is lower-case letters, digits, "+", "-" and ".", at least two
# characters, starting with a letter or digit. A version is [epoch:]upstream[-revision], whose
# upstream part starts with a digit. "*", "?", "<", ">", "/" and whitespace never match, so
# wildcards, ranges and release pins (name/release) are reported.
_APT_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]+", re.ASCII)
_APT_VERSION = re.compile(r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~-]*", re.ASCII)
_REVISION = re.compile(r"[0-9a-f]{40}", re.ASCII)
_SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)
# A segment of a Maven repository path: a group, artifact or version directory, or a file name.
_MAVEN_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*", re.ASCII)
_MAVEN_CLASSIFIER = re.compile(r"-[A-Za-z0-9][A-Za-z0-9._-]*", re.ASCII)
_FLOATING_MAVEN_VERSIONS = frozenset({"LATEST", "RELEASE"})
_PACKAGE_CALL = re.compile(r"\.package\s*\(")
_URL_ARGUMENTS = re.compile(r'\s*url\s*:\s*"([^"\\]*)"\s*,\s*(.*?)\s*', re.DOTALL)
_EXACT = re.compile(r'exact\s*:\s*"([^"\\]*)"')


@dataclass(frozen=True)
class SwiftDependency:
    """One `.package(url: …, <requirement>)` declaration of a Package.swift."""
    url: str
    identity: str           # SwiftPM's identity for the URL (`package_identity`)
    requirement: str        # as written, such as 'exact: "5.4.0"' or 'from: "5.4.0"'
    version: Optional[str]  # the version of an `exact:` requirement, otherwise None


# Kotlin: apt pins

def apt_pin_problems(text: str) -> list:
    """Why `text` is not a list of exact apt pins, one `name=version` line per package, sorted by name.

    Each line is a Debian package name, "=", and one exact Debian version: no range, wildcard,
    release or whitespace. Blank lines, comment lines, a repeated name and a line out of order are
    reported, each naming its line. The final newline is optional. Raises `InputError` unless
    `text` is a str.
    """
    if not isinstance(text, str):
        raise InputError("apt pins must be text")
    lines = _lines(text)
    if not lines:
        return ["no packages: the file holds one name=version line per package"]
    problems, order = [], _SortedUnique("name")
    for n, line in enumerate(lines, 1):
        if not line.strip():
            problems.append(f"line {n}: a blank line; the file holds only name=version lines")
            continue
        if line.lstrip().startswith("#"):
            problems.append(f"line {n}: a comment line; the file holds only name=version lines")
            continue
        name, equals, version = line.partition("=")
        if not _APT_NAME.fullmatch(name):
            problems.append(f"line {n}: {line!r} is not name=version for one Debian package")
            continue
        if not equals:
            problems.append(f"line {n}: {name} has no version; pin it as {name}=<version>")
        elif not _APT_VERSION.fullmatch(version):
            problems.append(f"line {n}: {line!r} does not pin one exact version "
                            "(no range, wildcard or whitespace)")
        problems += order.problems(n, name)
    return problems


def apt_names(text: str) -> list:
    """The package name that starts each line that is neither blank nor a comment, in file order.

    A malformed line still names its package, so `kotlin>=1.3` gives `kotlin`.
    """
    names = []
    for line in _lines(text):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _APT_NAME.match(line)
        if m:
            names.append(m.group(0))
    return names


# Kotlin: Maven Central jars

def maven_pin_problems(text: str) -> list:
    """Why `text` is not a list of jars pinned by SHA-256, one `<sha256>  <path>` line per jar, sorted by path.

    Each line is the jar's SHA-256 in 64 lower-case hex digits, two spaces (`sha256sum`'s check
    format), and the jar's relative path in the Maven repository layout:
    `<group path>/<artifactId>/<version>/<artifactId>-<version>[-<classifier>].jar`. Reported: a
    placeholder hash (one hex digit 64 times, such as 64 zeros), an absolute path, a `.`, `..` or
    empty segment, a `-SNAPSHOT`, range or floating version, a file name that does not match its
    artifact and version directories, a path that does not end in `.jar`, blank and comment lines,
    a repeated path and a line out of order, each naming its line. The final newline is optional.
    Raises `InputError` unless `text` is a str.
    """
    if not isinstance(text, str):
        raise InputError("Maven jar pins must be text")
    lines = _lines(text)
    if not lines:
        return ["no jars: the file holds one '<sha256>  <path>' line per jar"]
    problems, order = [], _SortedUnique("path")
    for n, line in enumerate(lines, 1):
        if not line.strip():
            problems.append(f"line {n}: a blank line; the file holds only '<sha256>  <path>' lines")
            continue
        if line.lstrip().startswith("#"):
            problems.append(f"line {n}: a comment line; the file holds only '<sha256>  <path>' lines")
            continue
        sha256, separator, path = line.partition("  ")
        if not separator:
            problems.append(f"line {n}: {line!r} is not a SHA-256, two spaces, then a path "
                            "(sha256sum's check format)")
            continue
        if not _SHA256.fullmatch(sha256):
            problems.append(f"line {n}: {sha256!r} is not a SHA-256 (64 lower-case hex digits)")
        elif len(set(sha256)) == 1:
            problems.append(f"line {n}: {sha256!r} is a placeholder, not a SHA-256; pin the hash that "
                            "the ports-deps job prints (tools/deps/README.md)")
        path_problem = _maven_path_problem(path)
        if path_problem:
            problems.append(f"line {n}: {path!r} {path_problem}")
        problems += order.problems(n, path)
    return problems


def maven_paths(text: str) -> list:
    """The jar path of each line that is neither blank nor a comment, in file order.

    The path is the line's second whitespace-separated field, so a malformed line still names its jar.
    """
    paths = []
    for line in _lines(text):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split(None, 1)
        if len(fields) == 2:
            paths.append(fields[1].strip())
    return paths


def _maven_path_problem(path):
    """Why `path` is not a jar's relative path in the Maven repository layout, or None."""
    if path.startswith("/"):
        return "is an absolute path; use the path below https://repo1.maven.org/maven2/"
    segments = path.split("/")
    if any(s in ("", ".", "..") for s in segments):
        return "has an empty, '.' or '..' segment"
    if len(segments) < 4:
        return "is not <group path>/<artifactId>/<version>/<artifactId>-<version>[-<classifier>].jar"
    artifact, version, file_name = segments[-3:]
    if not path.endswith(".jar"):
        return "does not end in .jar"
    if version.upper().endswith("-SNAPSHOT"):
        return f"has the SNAPSHOT version {version!r}, which can change; pin a release"
    if version in _FLOATING_MAVEN_VERSIONS or any(c in version for c in "[](),"):
        return f"has the version {version!r}, which is a range or floating version; pin one release"
    if not all(_MAVEN_SEGMENT.fullmatch(s) for s in segments):
        return "has a segment that is not letters, digits, '.', '_' and '-'"
    stem = f"{artifact}-{version}"
    matches = file_name.startswith(stem) and len(file_name) >= len(stem) + len(".jar")
    classifier = file_name[len(stem):-len(".jar")] if matches else None
    if classifier is None or (classifier and not _MAVEN_CLASSIFIER.fullmatch(classifier)):
        return (f"has the file name {file_name!r}, which does not match its directories: "
                f"expected {stem}.jar or {stem}-<classifier>.jar")
    return None


# Swift: Package.swift and Package.resolved

def package_identity(url: str) -> str:
    """SwiftPM's identity for a package URL: its last path component, without `.git`, in lower case."""
    last = url.rstrip("/").rsplit("/", 1)[-1].lower()
    return last[:-len(".git")] if last.endswith(".git") else last


def swift_dependencies(package_swift: str) -> list:
    """The `.package(url: …, <requirement>)` declarations of `package_swift`, in file order.

    Comments are skipped. Other `.package(…)` forms, such as `path:`, are not listed here;
    `swift_requirement_problems` reports them. Raises `InputError` for an unterminated comment
    or string, or a `.package(` without its closing parenthesis.
    """
    deps = []
    for arguments in _package_calls(package_swift):
        dep = _url_dependency(arguments)
        if dep is not None:
            deps.append(dep)
    return deps


def swift_requirement_problems(package_swift: str) -> list:
    """Why `package_swift` does not require every package with `exact: "<version>"`.

    Reported: any other requirement (`from:`, `.upToNextMajor`, `.upToNextMinor`, `branch:`,
    `revision:`, a range, `.exact(…)`), an `exact:` that is not one full version, a `.package(…)`
    that is not a `url:` package, and a package declared twice.
    """
    problems, seen = [], set()
    for arguments in _package_calls(package_swift):
        dep = _url_dependency(arguments)
        if dep is None:
            problems.append(f".package({_flat(arguments)}) is not a url: package with an exact: version")
            continue
        if dep.version is None:
            problems.append(f"{dep.url} requires {_flat(dep.requirement)}, not exact: \"<version>\"")
        elif not is_exact_version(dep.version):
            problems.append(f"{dep.url} requires exact: {dep.version!r}, which is not one full version "
                            "(MAJOR.MINOR.PATCH)")
        if dep.identity in seen:
            problems.append(f"{dep.identity} is declared twice")
        seen.add(dep.identity)
    return problems


def swift_pin_problems(package_swift: str, resolved: dict) -> list:
    """Why `resolved` (a Package.resolved, parsed) does not pin exactly the packages of `package_swift`.

    The format is one of `RESOLVED_FORMATS`. Each package has one pin, whose `location` is its URL,
    whose `state.version` is its `exact:` version, and whose `state.revision` is a full git commit
    (40 lower-case hex digits). No other package is pinned. Raises `InputError` if `resolved` is
    not a JSON object, or as `swift_dependencies` does.
    """
    if not isinstance(resolved, dict):
        raise InputError("a Package.resolved must be a JSON object")
    found = resolved.get("version")
    if type(found) is not int or found not in RESOLVED_FORMATS:
        formats = " or ".join(str(f) for f in RESOLVED_FORMATS)
        return [f"version is {found!r}; expected {formats}, the formats with a top-level pins list"]
    pins = resolved.get("pins")
    if not isinstance(pins, list):
        return ['there is no "pins" list']

    problems, by_identity = [], {}
    for i, pin in enumerate(pins):
        if not isinstance(pin, dict) or not isinstance(pin.get("identity"), str):
            problems.append(f"pins[{i}] is not an object with an identity")
        elif pin["identity"] in by_identity:
            problems.append(f"{pin['identity']} is pinned twice")
        else:
            by_identity[pin["identity"]] = pin

    deps = swift_dependencies(package_swift)
    for dep in deps:
        pin = by_identity.get(dep.identity)
        if pin is None:
            problems.append(f"{dep.identity} has no pin; Package.swift requires {dep.url}")
            continue
        problems += [f"{dep.identity}: {p}" for p in _pin_state_problems(pin, dep)]
    for identity in sorted(set(by_identity) - {dep.identity for dep in deps}):
        problems.append(f"{identity} is pinned, but Package.swift does not require it")
    return problems


def swift_problems(package_swift: str, resolved: dict) -> list:
    """`swift_requirement_problems`, then `swift_pin_problems`, prefixed with the file they are in."""
    return ([f"Package.swift: {p}" for p in swift_requirement_problems(package_swift)]
            + [f"Package.resolved: {p}" for p in swift_pin_problems(package_swift, resolved)])


def _pin_state_problems(pin, dep):
    problems = []
    if pin.get("location") != dep.url:
        problems.append(f"location {pin.get('location')!r} is not {dep.url!r}, the URL in Package.swift")
    state = pin.get("state") if isinstance(pin.get("state"), dict) else {}
    if dep.version is not None and state.get("version") != dep.version:
        problems.append(f"version {state.get('version')!r} is not {dep.version!r}, "
                        "the exact version in Package.swift")
    revision = state.get("revision")
    if not (isinstance(revision, str) and _REVISION.fullmatch(revision)):
        problems.append(f"revision {revision!r} is not a full git commit (40 lower-case hex digits)")
    return problems


class _SortedUnique:
    """Tracks the keys of a file's lines, which must be unique and sorted by `kind` (name or path)."""

    def __init__(self, kind):
        self._kind, self._first_line, self._previous = kind, {}, None

    def problems(self, n, key):
        """Why line `n`'s `key` repeats an earlier line's or is out of order, as a list."""
        problems = []
        if key in self._first_line:
            problems.append(f"line {n}: {key} is listed again (first on line {self._first_line[key]})")
        else:
            self._first_line[key] = n
        if self._previous is not None and key < self._previous:
            problems.append(f"line {n}: {key} is out of order; the lines are sorted by {self._kind}, "
                            f"so it comes before {self._previous}")
        self._previous = key
        return problems


def _lines(text):
    """The lines of `text`, split on "\\n" only (so a "\\r" stays visible), without the final newline."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def _flat(text):
    return " ".join(text.split())


def _url_dependency(arguments):
    m = _URL_ARGUMENTS.fullmatch(arguments)
    if m is None:
        return None
    url, requirement = m.group(1), m.group(2)
    exact = _EXACT.fullmatch(requirement)
    return SwiftDependency(url, package_identity(url), requirement, exact.group(1) if exact else None)


def _package_calls(source):
    """The argument text of each `.package(…)` call outside comments, in file order."""
    code, skeleton = _mask(source)
    calls = []
    for m in _PACKAGE_CALL.finditer(skeleton):
        open_at = m.end() - 1
        close_at = _closing_parenthesis(skeleton, open_at)
        calls.append(code[open_at + 1:close_at])
    return calls


def _closing_parenthesis(skeleton, open_at):
    depth = 0
    for i in range(open_at, len(skeleton)):
        if skeleton[i] == "(":
            depth += 1
        elif skeleton[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    line = skeleton.count("\n", 0, open_at) + 1
    raise InputError(f"line {line}: .package( has no closing parenthesis")


def _mask(source):
    """Two copies of Swift `source`, each the same length, with every newline kept.

    `code` has its comments blanked. `skeleton` also has the contents of its string literals
    blanked, so that searching it finds only code. Handles `//` comments, nested `/* */`
    comments, and `"…"` and `\"\"\"…\"\"\"` strings with backslash escapes (not interpolations
    that contain quotes, which a Package.swift does not need).
    """
    code, skeleton = [], []
    i, n = 0, len(source)
    while i < n:
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
            code.append(_blank(source[i:end]))
            skeleton.append(code[-1])
        elif source.startswith("/*", i):
            end = _block_comment_end(source, i)
            code.append(_blank(source[i:end]))
            skeleton.append(code[-1])
        elif source[i] == '"':
            quote = '"""' if source.startswith('"""', i) else '"'
            end = _string_end(source, i, quote)
            code.append(source[i:end])
            skeleton.append(quote + _blank(source[i + len(quote):end - len(quote)]) + quote)
        else:
            end = i + 1
            code.append(source[i])
            skeleton.append(source[i])
        i = end
    return "".join(code), "".join(skeleton)


def _blank(text):
    return re.sub(r"[^\n]", " ", text)


def _block_comment_end(source, start):
    depth, i = 0, start
    while i < len(source):
        if source.startswith("/*", i):
            depth, i = depth + 1, i + 2
        elif source.startswith("*/", i):
            depth, i = depth - 1, i + 2
            if depth == 0:
                return i
        else:
            i += 1
    raise InputError(f"line {source.count(chr(10), 0, start) + 1}: a /* comment is not closed")


def _string_end(source, start, quote):
    i = start + len(quote)
    while i < len(source):
        if source[i] == "\\":
            i += 2
        elif source.startswith(quote, i):
            return i + len(quote)
        elif source[i] == "\n" and quote == '"':
            break
        else:
            i += 1
    raise InputError(f"line {source.count(chr(10), 0, start) + 1}: a string literal is not closed")
