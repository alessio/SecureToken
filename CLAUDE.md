# SecureToken: working rules for Claude

These rules apply to every Claude thread (session or subagent) working in this repo.

## 1. GitHub Issues are the source of truth
All plans, work, research, proposals and decisions live in GitHub issues on `alessio/SecureToken`. Chat is not a record.
If it matters, put it on an issue.

| Label | Meaning |
|---|---|
| `type:proposal` | Adviser suggestion that needs a decision |
| `type:plan` | Approved goal, broken into specs as sub-issues |
| `type:research` | Open question to investigate |
| `type:spec` | One PR-sized, implementable unit with tests defined |
| `type:bug` | Defect |
| `status:triage` → `status:ready` → `status:in-progress` → `status:in-review` → `status:done` | Lifecycle (`status:blocked` when stuck) |
| `role:adviser` / `role:researcher` / `role:implementer` / `role:reviewer` | Which role owns the next step |

Flow: **proposal → plan → research/specs → implementation PR → review → merge**.
Each PR closes exactly one `type:spec` issue (`Closes #N`).

## 2. Roles (threads)
Each role runs as its own Claude Code session ("thread"). Its instructions are the skill `skills/<role>/SKILL.md`, and its log of rules and decisions is `skills/<role>/tasks.md`. The table below is the authority for each role's model and effort.

| Role | Skill | Model / effort | Does |
|---|---|---|---|
| **Adviser** | `adviser` | Opus, default effort | Solves hard problems for any thread, posts proposals, plans and suggestions to issues, delegates to other roles |
| ↳ Helper | `helper` | Sonnet, default effort | Simpler tasks the Adviser delegates (triage, summaries, lookups) |
| **Researcher** | `researcher` | Opus, default effort | Solves specific problems and turns plans into `type:spec` issues |
| **Implementer** | `implementer` | Sonnet, default effort | Writes code, tests and docs from specs, opens PRs |
| **Reviewer** | `reviewer` | Opus, max | Reviews PRs critically and merges them (separate thread from the implementer) |

### Skills (`skills/`)
`skills/` is the single source for every skill. `.claude/skills`, `.agents/skills` and `.gemini/skills` are symlinks to it, and `AGENTS.md` and `GEMINI.md` symlink to `CLAUDE.md`, so Claude Code, Antigravity and Gemini CLI share one configuration. Each skill has a `SKILL.md` (instructions) and a `tasks.md` (an append-only log: new entries go at the top of Open, nothing is deleted).

- **Role skills:** `adviser`, `helper`, `researcher`, `implementer`, `reviewer`. A thread loads its role skill first.
- **Domain skills:** `business-logic` (the product rules), `coding-standards-and-testing`, `best-practice`. Load the ones a task touches.
- **Documentation skills:** `developer-documentation-write` when writing a guide or instructions for developers, `developer-documentation-review` when reviewing one.
- **Stage skills** (the development flow, `docs/guide/twofactortoken-flow.md`): `development-flow` (the stages, gates and owner-only actions), `testnet-deployment` (Stage 1), `mobile-authenticator` (Stage 2), `community-feedback` (Stage 3), `eip-proposal` (Stage 4). Load the one for the stage a task belongs to.
- **Plan 0003 (PoC bundle) skills** (`docs/plans/0003-poc-bundle.md`): `poc-bundle` (parallel waves, disjoint ownership, `releases/v0.2.0-poc/`), `metamask-integration` (Track A), `mobile-poc` (Track B), `scenario-fuzzing` (Track C). Load `poc-bundle` plus your track skill.

Any thread that hits a hard problem consults the Adviser by commenting on the issue with `` `@adviser` `` written inside backticks (a bare `@adviser` is a real GitHub mention), adding the `role:adviser` label, and, where possible, messaging the Adviser session.

## 3. Engineering rules (non-negotiable)
- **Modular**: small single-purpose modules with explicit public interfaces and no hidden global state.
- **Unit tested**: every public behaviour has unit tests, including edge and failure cases. CI must be green to merge. A suite that misses its stated baseline counts as green only as a registered known gap (`tools/ci/README.md`): its exact result is recorded with an open `type:bug`, it warns on every run, and any change to it fails. Never add or widen a gap for a failure your own PR causes.
- **Test-driven**: red → green → refactor. Tests are written from the spec and committed before the implementation.
- **Security**: never log secrets. Use constant-time comparison for tokens. Never deserialise untrusted data with pickle.

## 4. Shared memoization cache (`tools/memo`)
Use `@memoize` for pure, deterministic, expensive functions so threads reuse each other's results:

```python
from memo import memoize

@memoize(namespace="vectors.enroll_digest", version="1", maxsize=1024)
def enroll_digest(chain_id: int, contract: str, fields: dict) -> str: ...
```

- **Never memoize a function whose inputs or outputs contain secrets** (private keys, seeds or mnemonics, passwords, device keys, KDF outputs). Entries are stored in plaintext. Their filenames are unsalted hashes of the inputs, so a low-entropy secret input can be brute-forced from the filename. CI also uploads entries to the Actions cache. Reviewers block any PR that breaks this rule.
- Inputs are hashed with SHA-256 over a canonical encoding tagged with each value's exact type (subclasses are rejected).
- Results must be **plain JSON**: lists, str-keyed dicts, str, int, finite floats, bool and None. Anything that does not round-trip exactly (tuples, int keys, NaN, bytes, objects) raises `TypeError` on every call, with or without disk. Every call returns a fresh copy, so callers cannot corrupt the cache, and both tiers return identical values.
- If a write to the shared cache fails, the call warns and still returns its result.
- There are two layers: an in-process LRU (`maxsize`) in front of a shared on-disk LRU (default 10,000 entries).
- **Bump `version` whenever the function's behaviour changes.** Each `namespace` must be globally unique.
- **Never commit cache data.** It lives in `$MEMO_CACHE_DIR` (default `~/.cache/securetoken/memo`, outside the repo). `.memo-cache/` is gitignored in case it is pointed inside the repo.
- Every thread that shares a machine or mount sees the same entries. To share across machines, point `MEMO_CACHE_DIR` at a shared mount.
- **Clearing is only done manually or by the daily CI job.** Code must never clear the cache: the decorator exposes no `cache_clear`, and clearing lives only in `memo.admin` and the CLI. The daily job clears the GitHub Actions copies; local and shared-mount caches are cleared by hand. Gating test jobs never restore the cache, so stale entries cannot hide a regression. Only expensive, non-gating jobs, such as vector generation or fuzzing, may restore it. To clear manually: `PYTHONPATH=tools/memo python3 -m memo clear --yes`.

## 5. Commands
- Run the memo tests: `PYTHONPATH=tools/memo python3 -m unittest discover -s tools/memo/tests`
- Show cache stats: `PYTHONPATH=tools/memo python3 -m memo stats`
- Run the import tool tests: `PYTHONPATH=tools/import python3 -m unittest discover -s tools/import/tests`
- Verify imported files against the manifest: `python3 tools/import/verify_import.py`
- Run the CI tool tests, which include the workflow lint: `PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests`
- Run a suite and check it against its stated baseline: `python3 tools/ci/run_suite.py <job-id> [--cwd DIR] -- <command> [args...]`
- Check that every known gap names an open `type:bug` (reads `GITHUB_REPOSITORY` and `GITHUB_TOKEN` when there are gaps): `python3 tools/ci/audit_gaps.py`
- Run the test-chain (local anvil launcher) tests, from `tools/test-chain` (the anvil tests are skipped when `anvil` is not on `PATH`): `node --test test/launcher.test.cjs test/anvil.integration.test.cjs`
- Run the deploy script's Foundry tests, from `contracts` (plain `forge test` does not run them): `FOUNDRY_TEST=script/test forge test`
- Run the script dry-run tests (the Deploy, Walkthrough and Checks scripts on a local anvil chain), from `tools/script-dry-run`: `node --test --test-concurrency=1 --test-force-exit test/deploy.dryrun.test.cjs test/walkthrough.dryrun.test.cjs test/checks.dryrun.test.cjs test/signer.dryrun.test.cjs`
- Run the dependency pin tool tests: `PYTHONPATH=tools/deps python3 -m unittest discover -s tools/deps/tests`
- Check the dependency pins: `python3 tools/deps/check_pins.py`
- Run the deploy tool tests: `PYTHONPATH=tools/deploy python3 -m unittest discover -s tools/deploy/tests`
- Check the deployment records and release artefacts: `python3 tools/deploy/deploy_tool.py check`
- Run the agent hook guard tests: `PYTHONPATH=.agents/hooks python3 -m unittest discover -s .agents/hooks`

## 6. Development flow and where outputs live
The product moves through four stages: testnet contract, mobile app, community feedback, EIP (plan 0002, `docs/plans/0002-development-flow.md`). Each stage's work still follows §1.

| Path | Holds | Committed |
|---|---|---|
| `contracts/script/` | Foundry deploy and walkthrough scripts | yes |
| `deployments/<network>/` | One JSON record per public deployment, except for the testnet-only fast token (`deployments/README.md`) | yes |
| `releases/<version>/` | Release notes and the release's verified artefacts with checksums (`releases/README.md`) | yes |
| `artefacts/` | Generated build output | no |
| `docs/feedback/`, `docs/eip/` | Stage 3 feedback rounds, Stage 4 EIP draft | yes |

- **Owner-only actions:** funding the deployer, broadcasting to a public network, explorer verification, store submissions, forum posts, contacting other teams and the ethereum/ERCs pull request. Prepare them, then stop and ask.
- **Deployment secrets** (keys, RPC URLs, explorer keys) stay in `.env` or a Foundry keystore on the owner's machine. `.env` is gitignored and file-read tools are denied `.env` files (`.claude/settings.json`, `.agents/hooks.json`, `.gemini/settings.json`). That deny rule is a guard, not a sandbox: never open, print or source `.env` by any other route either. The committed template is `deploy.env.example`.

## graphify

This project uses [graphify](https://pypi.org/project/graphifyy/) for a knowledge graph of the code at graphify-out/ (god nodes, communities, cross-file relationships). The graph is generated, never committed (graphify-out/ is gitignored). Set up with `pip install "graphifyy[solidity]"`, then build it with `graphify update .` (AST only, a few seconds, no API key). The hooks in `.claude/settings.json`, `.agents/hooks.json` and `.gemini/settings.json` do nothing where graphify is not installed.

Rules:
- When graphify-out/graph.json exists, use the graph before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. For a precise structural lookup, run a terse `file:line` command — `graphify def NAME`, `graphify callers NAME` / `graphify callees NAME` (add `--depth 3` for callers of callers), `graphify chain FROM TO`, `graphify importers FILE`, `graphify tests NAME`, or `graphify outline FILE`; `callers` already cross-checks with rg, so do not grep again to confirm. Use `graphify query "<question>"` for a broad question about how a feature spans files. Read raw files only for the lines these commands point to. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- Never commit graphify-out/. If graphify-out/graph.json is missing or stale, run `graphify update .` first.
- The graph only locates code. The spec, the tests and the source lines remain the authority, and reviewers still read the diff itself.
