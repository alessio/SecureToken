# tools/ci: CI checks

Checks that keep the GitHub Actions workflows safe (#17), and the baseline checker that decides
whether each CI suite reaches its stated baseline, with a strict registry of known gaps (#22).
Python standard library only.

## Usage

```bash
# What CI runs: the unit tests, which include the workflow lint over every .github/workflows/*.yml
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests

# The workflow lint alone, over the repository's workflows
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests -k RepositoryWorkflowsTest

# Run a suite and check its result against its stated baseline in baselines.json
python3 tools/ci/run_suite.py <job-id> [--cwd DIR] [--registry PATH] -- <command> [args...]

# Check that every known gap names an open type:bug (reads GITHUB_REPOSITORY and GITHUB_TOKEN
# only when there are gaps)
python3 tools/ci/audit_gaps.py [--registry PATH] [--api-url URL]
```

## Workflow lint (`cicheck.workflow_lint`)

Every `*.yml` and `*.yaml` file in `.github/workflows` must follow three rules. The lint reads
lines, not YAML. Comment lines are ignored, except for the `MEMO_CACHE_DIR` rule. Each problem
names its line.

| Rule | Passes | Fails |
|---|---|---|
| Every `uses:` is pinned to a full commit SHA (40 lower-case hex digits), with the version as a comment. Local actions (`uses: ./…`) are exempt. | `uses: actions/checkout@<sha> # v5`, `# v5.0.0` | `@v5`, `@main`, a short or upper-case SHA, a SHA without `# vN` |
| The workflow declares `permissions:` at the top level (column 0). | `permissions: {contents: read}` | no `permissions:`, or only job-level ones |
| Only `nightly.yml` may restore the shared memo cache (CLAUDE.md §4: gating jobs never restore it). | a `gh cache delete` of `memo-*` caches, as in `memo-cache-reset.yml` | `MEMO_CACHE_DIR` on any line; an `actions/cache` step (or `actions/cache/restore`, `/save`) whose `key` or `restore-keys` contains `memo-` |

Public interface: `lint(name, text)` applies every rule to the workflow file `name` (a base name
such as `ci.yml`). `uses_problems`, `permissions_problems` and `memo_cache_problems` are the
single rules, `workflow_files(root)` lists the files, and `PINNED_USES` and
`MEMO_CACHE_WORKFLOWS` are the pin pattern and the workflows allowed to restore the memo cache.

## Pinning an action

The Claude sessions on this repository can only reach `alessio/SecureToken` on GitHub, so they
cannot look up a tag's commit. Take the SHA from a CI run instead, and never invent one:

1. Push the change with the action pinned by tag, for example `uses: actions/checkout@v5`. The
   lint fails on that run, which is expected.
2. In the run's "Set up job" log, find the line
   `Download action repository 'actions/checkout@v5' (SHA:<sha>)`.
3. Pin it as `uses: actions/checkout@<sha> # v5`, and push again.

A reviewer checks a pin the same way, against the log of a run that used the tag.

## Baseline checker (S1.3a, #22)

Every CI suite has a stated baseline: a claim in the repository, such as "42 of 42 pass". A
suite's job runs it through `run_suite.py`, which parses the output into a small result and
compares it **exactly** with the baseline in `baselines.json`: the counts, failures, skips and
exit code, and which tests fail. A suite that "passes" by running fewer tests misses its
baseline. A miss keeps the job red, unless the exact result is registered as a **known gap** tied
to an open `type:bug` (see "Known-gap policy"). Wiring each suite into a CI job is #5 (the PR
gate) and S1.3b (#23, the nightly jobs).

### `run_suite.py`

```bash
python3 tools/ci/run_suite.py <job-id> [--cwd DIR] [--registry PATH] -- <command> [args...]
# for example, in a CI step:
python3 tools/ci/run_suite.py e2e-js --cwd packages/e2e-js -- node test_v5.js
```

- It runs the command **without a shell**, in `--cwd` if given, streams its combined stdout and
  stderr live, and captures them. Then it parses them with the job's parser, judges the result,
  and reports.
- A command that cannot start is a result, `{"exit": 127, "unparsed": true}`, not a crash.
- `--registry` defaults to `tools/ci/baselines.json`.

It prints one line, then an annotation for every verdict but `MEETS`:

```
BASELINE <job>: <VERDICT> | expected <json> | observed <json> | info <json>
::error title=Baseline missed (<job>)::...
::warning title=Known gap #<n> (<job>)::...
```

`observed` is printed in the registry's JSON form, so a gap's `observed` is copied from it as
it is. When `$GITHUB_STEP_SUMMARY` is set, it also appends one line with the job id and the
verdict.

| Verdict | When | Annotation | Exit code |
|---|---|---|---|
| `MEETS` | no gap, and the result equals `expect` | none | 0 |
| `MISSED` | no gap, and the result differs from `expect` | `::error` | 1 |
| `KNOWN_GAP` | the result equals the gap's `observed` | `::warning` naming the issue, with the failing ids or `coarse` | 0 |
| `GAP_FIXED` | there is a gap, but the result equals `expect` | `::error`: remove the gap, and close or update the issue | 1 |
| `GAP_CHANGED` | there is a gap, and the result equals neither, including the same counts with other failing tests | `::error` | 1 |

Exit code 2: an unknown job, an unusable registry, a `--cwd` that is not a directory, or no
command after `--`. Comparison is type-exact (`true` never equals `1`).

### `audit_gaps.py`

```bash
GITHUB_REPOSITORY=owner/repo GITHUB_TOKEN=... python3 tools/ci/audit_gaps.py [--registry PATH] [--api-url URL]
```

- For each known gap, it fetches the gap's issue: `GET {api}/repos/{repo}/issues/{n}`, once per
  issue number. The API defaults to `https://api.github.com`.
- It reports a problem for each gap whose issue does not exist, is a pull request, is not open,
  or lacks the `type:bug` label.
- With no gaps, it sends no request and needs no variable.
- Exit codes:
  - 0: every gap's issue is an open `type:bug`;
  - 1: it prints problems, one per line;
  - 2: an unusable registry, a missing or malformed `GITHUB_REPOSITORY` or `GITHUB_TOKEN` while
    gaps exist, or any API failure other than a 404. It fails closed: an unreachable API,
    another HTTP status, a redirect, a malformed response, or a body that is not JSON.
- The token must be one line of visible ASCII, with no spaces or line breaks. It goes only into
  the `Authorization` header and never appears in the output. It is not sent over plain HTTP
  except to this machine (for the tests), and then never through a proxy. Redirects are not
  followed.

CI runs the audit in the `test` job on every pull request and push. The job declares
`permissions: {contents: read, issues: read}` and passes `GITHUB_TOKEN: ${{ github.token }}`.

### The registry: `baselines.json`

```json
{"version": 1, "jobs": {"<job-id>": {...}}, "known_gaps": {"<job-id>": {...}}}
```

`cicheck.registry.load` rejects unknown keys, duplicate keys and any value that no parser could
produce, with a `RegistryError` (exit code 2 in both CLIs).

- **A job** has these keys:
  - `parser`: a known parser;
  - `expect`: exactly the keys of its parser's `compared`, with an int `exit`. Where the parser
    has `failing`, it must be `[]`, because an expected failure is only ever a gap with a bug;
  - `stated`: the claim, quoted;
  - `source`: the file that states it;
  - `note` (optional).

  A job id is lower-case letters, digits and hyphens.
- **A gap** has these keys:
  - `issue`: an int above 0, naming an open `type:bug`, which `audit_gaps.py` checks;
  - `observed`: exactly what `compared` must equal;
  - `reason`.

  Its id must be a job id, and its `observed` must differ from that job's `expect`. The
  `observed` has the same keys as `expect`, or is the unparsed form
  `{"exit": <int>, "unparsed": true}`. An unparsed gap on a contract job (`forge`; S1.3b adds
  `echidna` and `mutants`) is rejected. Several gaps may name the same issue when they share a
  cause.

The initial jobs are the stated baselines of #22's table, which the Researcher checked
statically against the test sources (see #5). `known_gaps` starts empty.

### Parsers (`cicheck.parsers`)

`parse(parser_name, text, exit_code) -> Result` strips ANSI escape sequences, then reads the
output. `Result.compared` is compared exactly; `Result.info` is printed but never compared. When
the summary is missing or ambiguous, `compared` is `{"exit": <code>, "unparsed": true}`: a
parser never guesses.

| Parser | Reads | `compared` (`info`) |
|---|---|---|
| `forge` | the last `Ran N test suite(s) in …: P tests passed, F failed, S skipped (T total tests)`, every `[PASS]` line of an `invariant…()` test with `(runs: R, calls: C, reverts: V)`, and every `[FAIL…]` result | `exit`, `passed`, `failed`, `skipped`, `invariant_runs` (sorted distinct R of passing invariants only), `failing` (`suites`, `total`) |
| `node-test` | the last summary of `node --test`: `# tests N` … `# todo N` (TAP) or `ℹ tests N` … (spec reporter), and every failed test | `exit`, `tests`, `pass`, `fail`, `cancelled`, `skipped`, `todo`, `failing` (`suites`) |
| `e2e-result` | the last `Result: P passed, F failed` (`test_v5.js`), and every `FAIL` line | `exit`, `passed`, `failed`, `failing` |
| `fuzz-json` | the JSON object that `fuzz.js run` prints | `exit`, `ok`, `seed` (`error`, `stats`) |
| `solc-compile` | `errors: E warnings: W` and `bytecode bytes: B` (`compile.js`) | `exit`, `errors` (`warnings`, `bytecode_bytes`) |
| `cargo` | every `test result: ok.` or `test result: FAILED.` line, summed, and every `test … FAILED` line | `exit`, `passed`, `failed`, `ignored`, `failing` (`targets`, `measured`, `filtered_out`) |
| `kotlin` | the last `passed=P failed=F`, and every `FAIL` line | `exit`, `passed`, `failed`, `failing` |
| `xctest` | the last `Executed N tests, with F failures (U unexpected)`, and every `Test Case '…' failed` line | `exit`, `executed`, `failures`, `unexpected`, `failing` |
| `console-e2e` | the lines that start `PASS ` or `FAIL `, and the verdict `E2E PASSED`, `E2E FAILED` or `E2E ERROR` | `exit`, `pass_lines`, `fail_lines`, `verdict`, `failing` |
| `exit-only` | nothing | `exit` |

**`failing`** is the sorted list of ids of the failed tests, `[]` when none failed. A failure
that the tool lists twice counts once: forge's `Failing tests:` section, cargo's `failures:` list
and the spec reporter's closing list repeat earlier lines. An id leaves out everything that
changes between runs: gas, timings, run statistics, counterexamples and call sequences.

- `forge`: `<file>:<Contract>::<signature>`, for example
  `test/EnrollmentTest.t.sol:EnrollmentTest::test_enrollRejectsWrongDeviceKey()`. The suite comes
  from the latest `Ran N tests for <file>:<Contract>` or `Encountered … in <file>:<Contract>`
  line. A failing invariant prints its call sequence over several lines; its id comes from the
  line that ends with the signature and the run statistics.
- `node-test`: the name on a `not ok N - <name>` line (TAP, nested subtests included), with TAP's
  `\#` and `\\` escapes undone and any `# TODO` or `# SKIP` directive dropped. With the spec
  reporter, the name on a `✖ <name> (<duration>)` line. Both reporters list the same tests,
  including cancelled tests, parents of failed subtests and failing `todo` tests.
- `cargo`: the path on a `test <path> ... FAILED` line. `xctest`: the quoted name on a
  `Test Case '<name>' failed` line, `-[Module.Class testMethod]` on macOS.
- `e2e-result`, `kotlin` and `console-e2e`: the rest of the `FAIL` line, trimmed. These harnesses
  print a free-text name and detail on one line, so the two cannot be split, and the detail is
  the same for the same failure. The one exception is `test_v5.js`'s `(harness error) <message>`,
  which is cut after `(harness error)`.

**When a result is unparsed.** Besides a missing summary, these make a result ambiguous, so it
is unparsed rather than guessed:
- `forge`: P + F + S ≠ T; a failure count that differs from the failing tests found; a `[FAIL`
  result before any suite header, or one that never names its test.
- `cargo`: a summed F that differs from the number of `FAILED` lines.
- `e2e-result` and `kotlin`: an F that differs from the number of `FAIL` lines.
- `fuzz-json`: no JSON object, or more than one, with a boolean `ok` and an int `seed`.
- `solc-compile`: no `errors:` line, or more than one.
- `xctest`: a last `Executed` line in another form, such as
  `with 1 test skipped and 0 failures`. `compared` has no skip count, so a skip must not look
  like a pass.
- `console-e2e`: no verdict line, or more than one.

**How to run each suite.** Run `cargo test --no-fail-fast`: without it, cargo stops at the first
failing target and the counts come up short. `compile.js` exits 0 even when the token fails to
compile, which is why `errors` is compared.

Adding a parser: add a module to `cicheck/parsers/` with `SCHEMA` (its `compared` keys) and
`parse(lines, exit_code)`, register it in `parsers/__init__.py`, and add a passing and a failing
fixture, test-first. If it names failing tests, give it `failing`, and add it to
`CONTRACT_PARSERS` in `registry.py` if it runs the contracts.

### Fixtures

`tests/fixtures/` holds one passing and one failing sample per parser.

| Fixtures | Where the format comes from |
|---|---|
| `node_test_*` | Real `node --test` output (Node 22.23.4, TAP and spec reporter), from replica test files with authenticator-core's 36 test names |
| `cargo_*` | Real `cargo test` output (cargo 1.97.0), from a dependency-free replica crate with the Rust port's layout and test names (the sandbox cannot fetch crates) |
| `e2e_result_*`, `fuzz_json_*`, `solc_compile_*`, `console_e2e_*` | Node running the harnesses' own print statements (`test_v5.js`, `fuzz.js`, `compile.js`, `apps/console/scripts/e2e.mjs`) with the real check names |
| `kotlin_*` | `VectorCheck.kt`'s `println` formats, written by hand |
| `forge_*`, `xctest_*` | The tools' documented output (forge 1.x, XCTest on macOS), written by hand: neither tool runs here |

Paths are rewritten to `/home/runner/work/SecureToken/SecureToken/...`. If a pinned tool prints
something else, #5 updates the parser and its fixture from the real log, test-first.

## Known-gap policy

A known gap keeps CI green while a job misses its stated baseline. That is acceptable only while
the gap records the job's exact result, is tied to an open `type:bug`, warns on every run, and
fails CI on any change. The Adviser decided this policy on #22
(https://github.com/alessio/SecureToken/issues/22#issuecomment-6974737988). These rules keep it
so:

1. **A gap pins which tests fail, not only how many.** For each parser that names failing tests,
   `compared` holds `failing`. If another test fails with the same counts, the verdict is
   `GAP_CHANGED`.
2. **Precise and coarse gaps.** A gap is *precise* when its `observed` has a non-empty
   `failing`. Any other gap is *coarse*: it is `unparsed`, or its parser names no tests
   (`fuzz-json`, `solc-compile`, `exit-only`), or nothing failed but a count is off. A coarse gap
   cannot tell one failure from another with the same exit code and counts, so its warning says
   `coarse`. The registry rejects an `unparsed` gap on a contract job: `forge`, and in S1.3b also
   `echidna` and `mutants`.
3. **The bug stays open while its gap exists.** `audit_gaps.py` runs in the `test` job on every
   pull request and push. It fails when a gap's issue does not exist, is a pull request, is
   closed, or lacks the `type:bug` label. Close a bug only after the PR that removes its gap has
   merged.
4. **Only a failure that already exists becomes a gap.**
   - A job's first run in CI registers its gaps by #5's first-run procedure (#5 itself, and
     S1.3b for the nightly jobs).
   - After that, a gap may be added only for a failure that `main` already shows, for example
     after a runner-image change. It needs an Adviser decision on the bug, and a PR that changes
     only `tools/ci/baselines.json`, so that the PR's CI shows the failure without new code.
   - **A PR never adds or widens a gap for a failure it causes.** Such a failure is a regression:
     the job stays red until the PR fixes it.
   - Before registering a gap, re-run the job on the same commit. If `observed` differs between
     the two runs, the result is flaky: file it as a `type:bug`, and never register it.
5. **Every registry change is listed and decided.** A PR lists its registry changes in its
   Summary, each with its bug and the decision the table requires. The Reviewer blocks any
   change that is not listed or lacks its decision.

   | Change | When | Decided by |
   |---|---|---|
   | Add a gap | as rule 4 allows | on a first run, #5's procedure; otherwise the Adviser, on the bug |
   | Narrow a gap: fewer failing tests, or a parsed result in place of `unparsed` | in the PR that partly fixes its bug | the Reviewer |
   | Remove a gap | when its job meets the baseline again (`GAP_FIXED` forces it), normally in the PR that fixes its bug | the Reviewer |
   | Widen a gap, or change its `observed` in any other way | only as a new gap, as rule 4 allows | the Adviser |
   | Raise an `expect` (a spec adds tests) | in that spec's PR, with `stated` and `source` updated to the new doc | the Reviewer |
   | Lower an `expect` (fewer tests or runs), or remove a job | after its cause is diagnosed | the Adviser, on the bug; for a `forge` or `echidna` job, also the owner |

6. **No calendar expiry.** An expiry date would turn CI red on a set day, whatever the change
   under test, and would invite renewals without review. Gaps are reviewed at set points
   instead. S1.4 (#6) reports every gap with its cause. The Adviser then records on each bug
   whether to fix it (and in which spec), re-baseline it, or keep it, and why. Rule 3 ends any
   gap whose bug is closed.
7. **Contract gate.** While `main` has a gap on a `forge` or `echidna` job, no PR that changes
   Solidity sources or Foundry tests merges, and no such spec moves to `status:ready`. The only
   exception is the fix for that gap.
   - The gate covers Phase 2 (#7, #8), S4.2 (#13) and S5.1 (#14).
   - #7 also waits for S1.4 (#6), and for an Adviser decision on every gap on a JS job (all of
     them compile or run the canonical token) and on `mutants`.
   - Port gaps are fixed or decided before S3.2 (#10).

### Procedure: register a gap, then remove it

1. **File the `type:bug` first**, one per job or one per shared cause, with the job's log. Keep
   the `type:bug` label: the audit checks it.
2. **Confirm `observed` on a re-run.** Re-run the failed job on the same commit, and copy
   `observed` exactly from the `BASELINE` line. Register the gap only if both runs print the
   same `observed`. If they differ, the result is flaky: keep the bug, register nothing, and ask
   the Adviser on it.
3. **Register the gap** in `known_gaps`, under the job id, with `issue`, `observed` and a short
   `reason`. In the PR Summary, list the change with its bug, the decision that rule 5 requires,
   and whether the gap is precise or coarse.
4. **Remove the gap in the PR that fixes it.** That PR's CI shows `GAP_FIXED` until the gap is
   removed. Close the bug only after that PR has merged.
