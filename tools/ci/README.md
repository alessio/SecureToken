# tools/ci: CI checks

Checks that keep the GitHub Actions workflows safe (#17), the baseline checker that decides
whether each CI suite reaches its stated baseline, with a strict registry of known gaps (#22), and
a static check of the mutation runner's patterns (#40). Python standard library only.

## Usage

```bash
# What CI runs: the unit tests, which include the workflow lint over every .github/workflows/*.yml
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests

# The workflow lint alone, over the repository's workflows
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests -k RepositoryWorkflowsTest

# The mutant pattern check alone, with no Foundry: run it before pushing a change to the token
# or to contracts/run_mutants.py ("Mutant patterns", below)
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests -k test_mutant_patterns

# Run a suite and check its result against its stated baseline in baselines.json
python3 tools/ci/run_suite.py <job-id> [--cwd DIR] [--registry PATH] [--log PATH] -- <command> [args...]

# Check that every known gap names an open type:bug (reads GITHUB_REPOSITORY and GITHUB_TOKEN
# only when there are gaps)
python3 tools/ci/audit_gaps.py [--registry PATH] [--api-url URL]
```

## Workflow lint (`cicheck.workflow_lint`)

Every `*.yml` and `*.yaml` file in `.github/workflows` must follow four rules. The lint reads
lines, not YAML. Comment lines are ignored, except for the `MEMO_CACHE_DIR` rule. Each problem
names its line.

| Rule | Passes | Fails |
|---|---|---|
| Every `uses:` is pinned to a full commit SHA (40 lower-case hex digits), with the version as a comment. Local actions (`uses: ./…`) are exempt. | `uses: actions/checkout@<sha> # v5`, `# v5.0.0` | `@v5`, `@main`, a short or upper-case SHA, a SHA without `# vN` |
| The workflow declares `permissions:` at the top level (column 0). | `permissions: {contents: read}` | no `permissions:`, or only job-level ones |
| Only `nightly.yml` may restore the shared memo cache (CLAUDE.md §4: gating jobs never restore it). | a `gh cache delete` of `memo-*` caches, as in `memo-cache-reset.yml` | `MEMO_CACHE_DIR` on any line; an `actions/cache` step (or `actions/cache/restore`, `/save`) whose `key` or `restore-keys` contains `memo-` |
| Each action has one pin across all the workflows: the same SHA and the same version comment. `actions/cache` and `actions/cache/restore` count as one action. | every `actions/checkout` line is the same | an update that misses one line |

Public interface: `lint(name, text)` applies every single-file rule to the workflow file `name` (a
base name such as `ci.yml`). `pin_consistency_problems(texts)` compares the pins of all the files:
`texts` maps each file name to its text. `uses_problems`, `permissions_problems` and `memo_cache_problems` are the
single rules, `workflow_files(root)` lists the files, and `PINNED_USES` and
`MEMO_CACHE_WORKFLOWS` are the pin pattern and the workflows allowed to restore the memo cache.

## Pinning an action

Never invent a SHA. Look up the release's tag in the action's own repository:

```bash
git ls-remote --tags https://github.com/actions/checkout 'refs/tags/v7.0.1' 'refs/tags/v7.0.1^{}'
```

If a line ends in `^{}`, the tag is annotated: use that line's SHA. Pin the action as
`uses: actions/checkout@<sha> # v7.0.1`, and change every workflow that uses it in the same pull
request. A reviewer checks a pin by running the same command.

`dtolnay/rust-toolchain` publishes no full version tags, so its comment is `# v1`, the tag that
the SHA was read from. That tag moves, so later it can point to a newer commit.

## Baseline checker (S1.3a, #22)

Every CI suite has a stated baseline: a claim in the repository, such as "42 of 42 pass". A
suite's job runs it through `run_suite.py`, which parses the output into a small result and
compares it **exactly** with the baseline in `baselines.json`: the counts, failures, skips and
exit code, and which tests fail. A suite that "passes" by running fewer tests misses its
baseline. A miss keeps the job red, unless the exact result is registered as a **known gap** tied
to an open `type:bug` (see "Known-gap policy"). "The PR gate" below wires each suite into a
CI job (#5), and "The nightly workflow" wires the slow ones (#23).

### `run_suite.py`

```bash
python3 tools/ci/run_suite.py <job-id> [--cwd DIR] [--registry PATH] [--log PATH] -- <command> [args...]
# for example, in a CI step:
python3 tools/ci/run_suite.py e2e-js --cwd packages/e2e-js -- node test_v5.js
```

- It runs the command **without a shell**, in `--cwd` if given, streams its combined stdout and
  stderr live, and captures them. Then it parses them with the job's parser, judges the result,
  and reports.
- A command that cannot start is a result, `{"exit": 127, "unparsed": true}`, not a crash.
- `--registry` defaults to `tools/ci/baselines.json`.
- `--log PATH` also writes the command's output to `PATH`, byte for byte, as it arrives, so a job
  can upload it without a pipe after `run_suite.py` (the nightly `mutants` job does). The file
  holds only the suite's output, not the `BASELINE` line or the annotation. A file that cannot be
  opened is exit code 2, and the command does not run.

It prints one line, then an annotation for every verdict but `MEETS`:

```
BASELINE <job>: <VERDICT> | expected <json> | observed <json> | info <json>
::error title=Baseline missed (<job>)::...
::warning title=Known gap #<n> (<job>)::...
```

`observed` is printed in the registry's JSON form, so a gap's `observed` is copied from it as
it is. When `$GITHUB_STEP_SUMMARY` is set, it also appends one line with the job id and the
verdict, and for `KNOWN_GAP` the gap's precision ("A known gap's warning", below).

| Verdict | When | Annotation | Exit code |
|---|---|---|---|
| `MEETS` | no gap, and the result equals `expect` | none | 0 |
| `MISSED` | no gap, and the result differs from `expect` | `::error` | 1 |
| `KNOWN_GAP` | the result equals the gap's `observed` | `::warning` naming the issue, with what differs, or `coarse` | 0 |
| `GAP_FIXED` | there is a gap, but the result equals `expect` | `::error`: remove the gap, and close or update the issue | 1 |
| `GAP_CHANGED` | there is a gap, and the result equals neither, including the same counts with other failing tests | `::error` | 1 |

Exit code 2: an unknown job, an unusable registry, a `--cwd` that is not a directory, a `--log`
that cannot be written, or no command after `--`. Comparison is type-exact (`true` never equals `1`).

**A known gap's warning** says what differs from the baseline, by policy rule 2 ("Known-gap
policy", below), from `cicheck.registry.item_changes`:
- names that went from no list into `failing`: `Failing: a; b.`;
- any other change: `Differs from the baseline: E1 (expected killed, observed skipped).`, with
  several changes separated by `; `, and `not listed` where `item_changes` gives `None`
  ("Precision", below);
- a coarse gap: `This is a coarse gap: it cannot tell one failure from another with the same
  exit code and counts.`

The summary line says `precise, <n> failing` when only `failing` changed, `precise, <n>
differing` for any other precise gap, and `coarse` otherwise, where `<n>` counts each name once.
Precision only labels a gap: the verdict and the exit code never depend on it.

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
  - `expect`: exactly the keys of its parser's `compared`, with an int `exit` wherever the parser
    compares one. Every parser does, except `echidna`, whose `expect` therefore has no `exit`.
    Where the parser has `failing`, it must be `[]`, because an expected failure is only ever a
    gap with a bug;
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
  `{"exit": <int>, "unparsed": true}`, which keeps its `exit` even for `echidna`. An unparsed gap
  on a contract job (`forge`, `echidna` or `mutants`: `CONTRACT_PARSERS`) is rejected. Several
  gaps may name the same issue when they share a cause.

**Precision** (policy rule 2, #41). The lists of names are the fields of a parser's `SCHEMA`
marked `names` ("Parsers", below): `failing`, `echidna`'s `passing` and `failed`, and `mutants`'
`killed`, `survived` and `skipped`.
- `item_changes(job, observed) -> list[tuple[str, str | None, str | None]]` gives
  `(name, expected_list, observed_list)` for each name whose list differs between `job.expect`
  and `observed`, sorted by name. `None` means that the name is in none of those lists on that
  side, except in the last case below. An unparsed `observed` gives `[]`. For example, the #37
  gap's `observed` gives `[("E1", "killed", "skipped")]`.
- `is_coarse(job, observed)` is true when `item_changes` is empty.
- No parser puts a name in two lists of one side, but the schema allows it in a hand-written
  entry. The lists that such a name left are paired, in schema order, with the lists it joined,
  one change per pair, so a gap is precise whenever one of its lists of names differs from
  `expect`. A list with no partner gets `None`, even when the name is in another list on that
  side. For example, an `expect` with E1 in `killed` and `skipped`, against E1 `survived`, gives
  `[("E1", "killed", "survived"), ("E1", "skipped", None)]`.

The initial jobs are the stated baselines of #22's table, which the Researcher checked
statically against the test sources (see #5). #5's first CI run registered two gaps, each
observed twice on the same commit, both coarse: `console-e2e` (#32) and `ports-swift` (#33).
The `console-e2e` gap was a miscount in #22's table, not a suite defect. Once `e2e.mjs` reaches
a `PASSED` or `FAILED` verdict, it always prints 7 `PASS` or `FAIL` lines (6 results, then the
flow line), but the table counted 6. (`E2E ERROR` comes with none.) By the Adviser's decision on
#32 (https://github.com/alessio/SecureToken/issues/32#issuecomment-7003785454), #34 raised its
`expect` to 7 and removed the gap.

S1.3b (#23) added the seven nightly jobs. Their first run registered one gap, observed twice on
the same commit: `mutants` (#37). The imported `run_mutants.py`'s E1 pattern was the ECDSA-only
token's device check, which the canonical token does not contain, so the runner skipped E1. The
gap was labelled coarse then, because the `mutants` parser has no `failing` key. Decision 3 on #37
amended rule 2, so a gap like it is now precise, and its warning names E1 (#41). By the Adviser's
decision on #37
(https://github.com/alessio/SecureToken/issues/37#issuecomment-7020607516), S1.3c (#40) retargeted
E1 to the canonical token's device check in `enroll` ("Mutant patterns", below). Its PR's
`mutants` run killed E1, with E2 to E5, and E6 survived: `GAP_FIXED`
(https://github.com/alessio/SecureToken/actions/runs/44708444934/job/136193766266). So #40 removed the gap,
and `main`'s only known gap is `ports-swift` (#33).

### Parsers (`cicheck.parsers`)

`parse(parser_name, text, exit_code) -> Result` strips ANSI escape sequences, then reads the
output. `Result.compared` is compared exactly; `Result.info` is printed but never compared. When
the summary is missing or ambiguous, `compared` is `{"exit": <code>, "unparsed": true}`: a
parser never guesses.

| Parser | Reads | `compared` (`info`) |
|---|---|---|
| `forge` | the last `Ran N test suite(s) in …: P tests passed, F failed, S skipped (T total tests)`, every `[PASS]` line of an `invariant…()` test with `(runs: R, calls: C, reverts: V)`, every invariant campaign (below), and every `[FAIL…]` result | `exit`, `passed` (P, plus each campaign's invariants less one), `failed`, `skipped`, `invariant_runs` (sorted distinct R of passing invariants only), `failing` (`suites`, `total`: forge's T) |
| `node-test` | the last summary of `node --test`: `# tests N` … `# todo N` (TAP) or `ℹ tests N` … (spec reporter), and every failed test | `exit`, `tests`, `pass`, `fail`, `cancelled`, `skipped`, `todo`, `failing` (`suites`) |
| `e2e-result` | the last `Result: P passed, F failed` (`test_v5.js`), and every `FAIL` line | `exit`, `passed`, `failed`, `failing` |
| `fuzz-json` | the JSON object that `fuzz.js run` prints | `exit`, `ok`, `seed` (`error`, `stats`) |
| `solc-compile` | `errors: E warnings: W` and `bytecode bytes: B` (`compile.js`) | `exit`, `errors` (`warnings`, `bytecode_bytes`) |
| `cargo` | every `test result: ok.` or `test result: FAILED.` line, summed, and every `test … FAILED` line | `exit`, `passed`, `failed`, `ignored`, `failing` (`targets`, `measured`, `filtered_out`) |
| `kotlin` | the last `passed=P failed=F`, and every `FAIL` line | `exit`, `passed`, `failed`, `failing` |
| `xctest` | the last `Executed N tests, with F failures (U unexpected)`, and every `Test Case '…' failed` line | `exit`, `executed`, `failures`, `unexpected`, `failing` |
| `console-e2e` | the lines that start `PASS ` or `FAIL `, and the verdict `E2E PASSED`, `E2E FAILED` or `E2E ERROR` | `exit`, `pass_lines`, `fail_lines`, `verdict`, `failing` |
| `exit-only` | nothing | `exit` |
| `echidna` | the final report's `echidna_<name>: passing` and `echidna_<name>: failed…` lines (Echidna's `--format text`), `Seed: N` and `Total calls: N` | `passing`, `failed`: the sorted property names (`exit`, `seed`, `calls`) |
| `mutants` | `run_mutants.py`'s `KILLED  <id> … by <tests>`, `SURVIVED <id> …` and `<id> …: pattern count N, skipped` lines | `exit`, `killed`, `survived`, `skipped`: the sorted mutant ids (`killed_by`, `pattern_counts`) |

**The nightly parsers (#23).** `echidna` keeps `exit` in `info`, because Echidna exits non-zero by
design here: the three `echidna_reach_*` properties fail to show that their states were reached.
Its unparsed form still holds `exit`. Neither parser has `failing`: each names every property or
mutant in its own lists of names, so a gap on either pins which ones differ, and any change is
`GAP_CHANGED`. By policy rule 2, such a gap is precise when one of those lists differs from
`expect`, and its warning lists each difference. A gap on `mutants` that differs only in `exit`
is coarse. A call sequence, a seed or the tests that killed a mutant never enter `compared`.
`run_mutants.py` calls a mutant killed when `FAIL` or `TIMEOUT` appears in forge's output, so a
mutant that does not compile is reported as `SURVIVED` (#8). The parser reports what the runner
prints. The uploaded log holds only the runner's lines, not forge's output, so it cannot show
whether a `SURVIVED` mutant compiled. Until S2.4 (#8) makes a compile failure distinguishable
from a survival, a survival rests on a static argument that the mutant compiles. For E6, the
Adviser's decision on #37 gives one
(https://github.com/alessio/SecureToken/issues/37#issuecomment-7020607516), and S1.4 (#6) cites
it.

**Invariant campaigns (`forge`).** forge 1.9.0, the pinned version, runs all of a contract's
invariants together, as one campaign, and its summary counts the campaign as one test. #5's first
CI run showed this; the fixtures written from documentation had one result line per invariant.
The campaign prints:

```
[PASS]
TwoFactorInvariantsTest invariants:
[PASS] invariant_delayBounded
[PASS] invariant_noEarlyExecution
...
 TwoFactorInvariantsTest invariants (runs: 256, calls: 38400, reverts: 501)
```

then a table of calls per handler. The parser counts each listed invariant as one passed test,
as when forge ran them apart: `contracts` reads 42 (forge's T is 24), `migration` 18 (15) and
`pending-enroll` 23 (15). Counting forge's summary instead would let 18 of the 19 invariants be
deleted with no change to `passed`. The campaign's R goes into `invariant_runs`. Only a passing
campaign has been seen in a real log, so a campaign in any other form is unparsed. A failing
campaign therefore stays red, and the registry rejects an unparsed `forge` gap, so the first real
failing log must refine the parser, test-first, before such a failure can become a gap.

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
  result before any suite header, or one that never names its test; a bare `[PASS]` that does not
  start a passing invariant campaign (a title, at least one `[PASS] invariant_x`, then the same
  contract's statistics line).
- `cargo`: a summed F that differs from the number of `FAILED` lines.
- `e2e-result` and `kotlin`: an F that differs from the number of `FAIL` lines.
- `fuzz-json`: no JSON object, or more than one, with a boolean `ok` and an int `seed`.
- `solc-compile`: no `errors:` line, or more than one.
- `xctest`: a last `Executed` line in another form, such as
  `with 1 test skipped and 0 failures`. `compared` has no skip count, so a skip must not look
  like a pass.
- `console-e2e`: no verdict line, or more than one.
- `echidna`: no property line (the run stopped before its report), a property listed twice, or a
  status other than `passing` or `failed…`, such as `could not evaluate`.
- `mutants`: no result line, a mutant with more than one result, or a `KILLED` or `SURVIVED` line
  that names no mutant id (`E1`, `E2`, …).

**How to run each suite.** Run `cargo test --no-fail-fast`: without it, cargo stops at the first
failing target and the counts come up short. `compile.js` exits 0 even when the token fails to
compile, which is why `errors` is compared.

Adding a parser: add a module to `cicheck/parsers/` with `SCHEMA` (its `compared` keys) and
`parse(lines, exit_code)`, register it in `parsers/__init__.py`, and add a passing and a failing
fixture, test-first. If it names failing tests, give it `failing`, and add it to
`CONTRACT_PARSERS` in `registry.py` if it runs the contracts.

**Lists of names.** A `Field` (`cicheck.parsers._common`) has `names`, false by default. It is
true for a list of names of tests, properties or mutants: `FAILING` and every `sorted_names(...)`
field set it, and `SORTED_COUNTS` (forge's `invariant_runs`), which lists run counts, does not.
Policy rule 2 reads only these lists, so a new parser's lists of names come from its `SCHEMA`,
with no other table to keep in step.

### Fixtures

`tests/fixtures/` holds at least one passing and one failing sample per parser.

| Fixtures | Where the format comes from |
|---|---|
| `node_test_*` | Real `node --test` output (Node 22.23.4, TAP and spec reporter), from test files with authenticator-core's test names (the passing pair is the real 46-test run of #193, on Node 22.23.5; the failing pair is from 36-test replicas) |
| `cargo_pass.txt` | Real `cargo test --locked --no-fail-fast` output of the Rust port (cargo 1.101.0, #202), with the checkout path replaced by a CI runner's |
| `cargo_fail.txt`, `cargo_build_failure.txt` | Real `cargo test` output (cargo 1.97.0), from a dependency-free replica crate with the Rust port's layout and nine test names of the time (the sandbox could not fetch crates) |
| `e2e_result_*`, `fuzz_json_*`, `solc_compile_*`, `console_e2e_fail.txt`, `console_e2e_error.txt` | Node running the harnesses' own print statements (`test_v5.js`, `fuzz.js`, `compile.js`, `apps/console/scripts/e2e.mjs`) with the real check names |
| `console_e2e_pass.txt` | Real `npm run e2e` output (Node 22.23.4, `@sparticuz/chromium` 153.0.0, `puppeteer-core` 25.16.0, ganache 7.9.2) from #5's CI run (https://github.com/alessio/SecureToken/actions/runs/44485254316/job/135426991502), with ganache's µWS warning. It meets its job's baseline. |
| `kotlin_*` | `VectorCheck.kt`'s `println` formats, written by hand |
| `forge_pass.txt`, `forge_pass_migration.txt`, `forge_pass_pending_enroll.txt` | Real `forge test` output (forge 1.9.0) of `contracts`, `migration` and `research/pending-enroll`, from #5's first CI run (https://github.com/alessio/SecureToken/actions/runs/44484002847). Each meets its job's baseline. |
| `forge_fail*.txt`, `forge_compile_error.txt`, `xctest_*` | The tools' documented output (forge 1.x, XCTest on macOS), written by hand: neither tool runs here, and no real failing log exists yet |
| `echidna_pass.txt` | Real `echidna . --format text` output (Echidna 2.4.0, crytic-compile 0.4.2, forge 1.9.0) from #23's first nightly run (https://github.com/alessio/SecureToken/actions/runs/44543025374/job/135626126003). It meets its job's baseline. |
| `echidna_fail.txt` | Written by hand in that real format: one safety property falsified, one reach property never reached. No real failing log exists yet. |
| `mutants_fail.txt` | Real output of the imported `run_mutants.py` on the canonical token from the same run (https://github.com/alessio/SecureToken/actions/runs/44543025374/job/135626126585): E1 skipped (#37) |
| `mutants_pass.txt` | Real `run_mutants.py` output on the canonical token, with E1 retargeted, from S1.3c's PR run (https://github.com/alessio/SecureToken/actions/runs/44708444934/job/136193766266): the runner's lines from the job log, without their timestamps (#40). It meets its job's baseline. |

Paths are rewritten to `/home/runner/work/SecureToken/SecureToken/...`. If a pinned tool prints
something else, #5 updates the parser and its fixture from the real log, test-first.

## The PR gate (S1.3, #5)

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`. Besides the `test`,
`deps` and `ports-deps` jobs, it runs every suite in `baselines.json` except `ports-swift`, one
job per suite, each named after its job id. `.github/workflows/swift.yml` runs `ports-swift`.

| Job | Suites | Toolchain | Command, in the suite's directory |
|---|---|---|---|
| `forge` (matrix) | `contracts`, `enterprise`, `migration`, `pending-enroll` | Foundry v1.9.0 (`cache: false`), Node from `.nvmrc` and `npm ci` for the remappings | `forge test` |
| `js` (matrix) | `e2e-js-compile`, `e2e-js`, `fuzz-31`, `fuzz-32`, `fuzz-33`, `authenticator-core`, `console`, `console-abi`, `console-e2e`, `test-chain`, `script-dry-run`, `console-contract`, `mobile-poc-vault`, `mobile-poc-qr`, `fuzz-scenarios-core`, `fuzz-scenarios-flows`, `poc-e2e`, `poc-bundle` | Node from `.nvmrc`, `npm ci`, Foundry v1.9.0 for anvil and forge | `node compile.js`, `npm test`, `node fuzz.js run <seed> 300`, `bash -c 'npm run abi && git diff --exit-code -- src/abi.mjs src/core.mjs src/transport.mjs src/device-app.mjs'`, `npm run e2e` (after `npm run web:build`), `node --test` on the suite's `test/*.test.cjs` files (`test-chain`, `script-dry-run`), `node --test test/<name>.test.mjs` (the six before `poc-bundle`), `node --test scripts/test/build-poc-bundle.test.mjs` from the root |
| `rust` (matrix) | `ports-rust`, `ports-rust-msrv` | Rust 1.101.0, and the README's minimum 1.89.0 | `cargo test --locked --no-fail-fast` |
| `ports-kotlin` | `ports-kotlin` | `ports-deps`' pinned setup, copied step for step | `bash ports/kotlin/run-tests.sh`, from the repository root |
| `ports-swift` (`swift.yml`) | `ports-swift` | `macos-15`, Xcode 16.4 (`DEVELOPER_DIR`, as in `lockfiles.yml`) | `swift test --force-resolved-versions` |

- **One job per suite**, from matrices with `fail-fast: false`, so one failure never hides
  another. Each job prints its toolchain versions and the token's SHA-256, for S1.4 (#6), then
  runs its suite through `run_suite.py`, so its log ends with the `BASELINE` line and its verdict.
- **`swift.yml` is path-filtered** (the owner's decision 2 on #1): it runs on a pull request or a
  push to `main` that changes `ports/swift/**`, `packages/authenticator-core/vectors/**` or the
  workflow itself, and on demand (`workflow_dispatch`). GitHub is short of macOS runners, so a
  change to `tools/ci/**` alone does not start it (#155): the parser's unit tests cover it on Linux.
  Run it by hand after a change to how `run_suite.py` reads XCTest output. A newer commit on a pull
  request cancels the older run.
- **A matrix value reaches a command only through `env`.** A `js` command is a JSON list in the
  matrix, split with `jq`, so `run_suite.py` still runs it without a shell.
- **Hardening** (the review of PR #29, #30): every job has `timeout-minutes`, so a suite whose
  background process holds its output open cannot hold the runner for six hours, and every
  checkout sets `persist-credentials: false`. No gating job restores the memo cache.

`tests/test_wiring.py` checks the gate as text, as the lint does. The gate is `ci.yml`,
`swift.yml` and `nightly.yml` (below):
- the suites that the gate names (`suite:` matrix keys and literal `run_suite.py <id>` arguments)
  are exactly the registry's job ids, each once;
- no `-latest` runner; one exact Foundry version; exact Rust toolchains; `setup-node` reads
  `.nvmrc`; the Swift job uses `lockfiles.yml`'s Xcode;
- `fail-fast: false`, `timeout-minutes`, `persist-credentials: false`, no `${{ }}` in a `run:`
  block, `cargo test --no-fail-fast`, and `ports-kotlin`'s setup identical to `ports-deps`';
- nothing skips or silences a gate job: no `continue-on-error`, no job-level `if:`, no condition
  on a suite step, and `run_suite.py` is the suite step's last command, with no pipe or list, so
  its exit code is the step's;
- the token is read-only (`contents: read`) except in the `test` job, which adds `issues: read`.

One job is exempt, by name and with its exact values, from the last two rules: `nightly.yml`'s
`report`. It runs no suite and no code from the repository, waits for every other nightly job,
runs only when a scheduled or manual run fails, and may write issues (below). The suite jobs get
no exemption.

**Adding a suite.** Add its job to `baselines.json` (with `stated` and `source`, as rule 5 of the
known-gap policy requires), then a matrix entry or a job that runs it through `run_suite.py`.
`test_wiring.py` fails until both exist. Its first run follows #5's first-run procedure, below.

## The nightly workflow (S1.3b, #23)

`.github/workflows/nightly.yml` runs the stated results that are too slow for the PR gate, one job
per suite through `run_suite.py`, with the PR gate's hardening and `test_wiring.py`'s checks. It
runs on Linux only (`ubuntu-24.04`), because macOS minutes cost ten times as much.

| Job | Suites | Toolchain | Command, in the suite's directory |
|---|---|---|---|
| `echidna` | `echidna` | Echidna 2.4.0 (the release archive, checked by SHA-256), crytic-compile 0.4.2 from PyPI, Foundry v1.9.0, `npm ci` for the remappings | `echidna . --contract EchidnaTwoFactor --config echidna.yaml --test-limit 50000 --format text --crytic-args=--foundry-compile-all`, in `contracts` |
| `fuzz-long` (matrix) | `fuzz-long-1` to `fuzz-long-5` | Node from `.nvmrc`, `npm ci`, Foundry v1.9.0 for anvil | `node fuzz.js run <seed> 500`, in `packages/e2e-js` (`npm run fuzz:long`, one job per seed) |
| `mutants` | `mutants` | Foundry v1.9.0, `npm ci`, Python 3.12 | `python3 run_mutants.py`, as imported except E1's pattern (#40), in `contracts`, after a `forge build` |
| `report` | none | `gh` and `jq`, preinstalled | opens or updates the issue `[Bug] Nightly baseline failed` |

- **Triggers.** Daily at 02:43 UTC (`schedule`, before the 03:17 memo-cache reset); by hand
  (`workflow_dispatch`, with a boolean `force_failure`); and on a pull request that changes the
  workflow, `tools/ci/**` or `contracts/**`. So a change to a nightly baseline or gap, or to the
  Solidity, is checked before it merges. A schedule fires only on the default branch.
- **Echidna.** With the target `.`, crytic-compile builds through Foundry, so the remappings and
  the solc pin come from `contracts/foundry.toml`. `--foundry-compile-all` keeps `test/`, where the
  harness lives, and `--test-limit 50000` overrides `echidna.yaml`'s `testLimit: 200000` to match
  the stated run. The archive is checked by `sha256sum --check` before it is unpacked. The pins
  were recorded from the job's first run, where the download also matched GitHub's SHA-256 digest
  of the release asset. Slither is not installed; Echidna warns and runs without it.
- **The mutation runner** runs as imported, except E1's pattern (S1.3c, #40), as a report (S2.4,
  #8, hardens it). `forge build`
  first compiles everything once, so a broken build fails there, not as six survivals, and
  solc's download does not count against the first mutant's 200-second limit. After the suite,
  even when it misses its baseline: `git diff --exit-code -- contracts/src/TwoFactorToken.sol`
  fails if the runner left the token mutated, and the runner's log (`run_suite.py --log`) is
  uploaded as the `mutants-log` artifact, for S1.4 (#6). The runner prints only each mutant's
  verdict and the names of the tests that failed, not forge's output.
- **`force_failure`** fails a last step of each `fuzz-long` job, after its suite step, to exercise
  `report` once after merge.
- **`report`** runs when a job it `needs` failed, on a `schedule` or `workflow_dispatch` run only:
  a pull request's checks already show the failure. With `permissions: {issues: write}` and no
  checkout, it lists the open issues, and comments with the run link on the oldest open issue
  titled exactly `[Bug] Nightly baseline failed` (pull requests aside), or opens that issue with
  the labels `type:bug`, `status:triage` and `role:researcher`. `tests/test_nightly.py` runs its
  script with bash against a stub `gh`.
- **No memo cache.** The lint allows `nightly.yml` to restore it (CLAUDE.md §4: expensive,
  non-gating jobs only), but nothing is memoized yet. S3.4 (#12) may add per-seed fuzz results.

## Mutant patterns (S1.3c, #40)

`contracts/run_mutants.py` applies a mutant by replacing its pattern in the token, and skips a
mutant whose pattern does not occur exactly once. The nightly job sees a skip only once it runs,
and it cannot tell a mutant that moved to another function from the intended one: a mutant of the
shared helper `_checkAuthenticatorSignature` is killed too. `cicheck.mutant_patterns` checks the
runner's table statically, with no Foundry, and `tests/test_mutant_patterns.py` applies it to the
committed runner and token in the `test` job, on every pull request and push.

- `load_mutants(runner_source) -> tuple[Mutant, ...]` reads the single top-level
  `MUTANTS = [...]` with `ast.parse` and `ast.literal_eval`. It never imports or runs the runner,
  which starts forge as soon as it is loaded. A `Mutant` has `id` (`E1`), `name` (the whole first
  string), `pattern` and `replacement`. It raises `ValueError` when there is no such assignment
  or more than one, when the value is not a literal list of 3-tuples of strings, when a name does
  not start with an id `E<n>` and a space, or when an id repeats.
- `function_body(source, name) -> (start, end)`: `source[start:end]` is the body of the Solidity
  function `name`, from its `{` to the matching `}`. Braces, and the declaration itself, count
  only outside `//` and `/* */` comments and string literals. It raises `ValueError` when `name`
  is not a Solidity identifier, when `function <name>(` occurs 0 times or more than once, when it
  has no body, or when the braces do not balance.
- `pattern_problems(mutants, token_source, scopes) -> list[str]` returns one line per problem,
  each starting with the mutant's id, or `[]`. `scopes` maps each id to the function it changes.
  The problems are: a pattern that does not occur exactly once (the runner's
  `pattern count N, skipped`), a replacement equal to its pattern, a mutant with no entry in
  `scopes`, a function that the token does not define exactly once, and, when the pattern occurs
  once, a pattern that does not lie entirely inside that function's body, strictly between its
  braces (deleting a brace breaks the build, which the runner reports as `SURVIVED`). Every
  mutant is checked.

The test's table (`SCOPES`):

| Mutant | Function |
|---|---|
| E1, E2, E3, E4 | `enroll` |
| E5 | `setGuardian` |
| E6 | `secureTransfer` |

- **A new mutant** fails the test until its function is added to the table.
- **E1 stays in `enroll`.** It deletes `enroll`'s call
  `_checkAuthenticatorSignature(authenticator_, _hashTypedDataV4(structHash), deviceSig);`, never
  the shared helper, which `_authorize` also calls (the decision on #37). The test also checks
  that applying E1 removes the only such call from `enroll`'s body and leaves the rest of the
  token byte for byte. If S2.2 (#7) changes that call, the same PR retargets E1 and keeps this
  test green, with an `S2.2 (#7): …` reason in the manifest.

## Known-gap policy

A known gap keeps CI green while a job misses its stated baseline. That is acceptable only while
the gap records the job's exact result, is tied to an open `type:bug`, warns on every run, and
fails CI on any change. The Adviser decided this policy on #22
(https://github.com/alessio/SecureToken/issues/22#issuecomment-6974737988). These rules keep it
so:

1. **A gap pins which tests fail, not only how many.** For each parser that names failing tests,
   `compared` holds `failing`. If another test fails with the same counts, the verdict is
   `GAP_CHANGED`.
2. **Precise and coarse gaps.** A gap is *precise* when it names the tests, properties or
   mutants whose outcome differs from the baseline: its `observed` is parsed, and at least one of
   its lists of names differs from the job's `expect`. The lists of names are `failing` (every
   parser that has it), `passing` and `failed` (`echidna`), and `killed`, `survived` and
   `skipped` (`mutants`). Any other gap is *coarse*: it is `unparsed`, or its parser names nothing
   (`fuzz-json`, `solc-compile`, `exit-only`), or only a count or the exit code is off. A coarse
   gap cannot tell one failure from another with the same exit code and counts, so its warning
   says `coarse`. A precise gap's warning lists what differs. The registry rejects an `unparsed`
   gap on a contract job: `forge`, `echidna` and `mutants`. (Amended by the Adviser's decision 3
   on #37, https://github.com/alessio/SecureToken/issues/37#issuecomment-7020607516, in #41.)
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
