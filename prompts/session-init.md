<!-- SPDX-License-Identifier: CC0-1.0 -->

# Session Init Prompt (Antigravity / Codex / Claude / Gemini)

Use this prompt at the start of any new session in `alessio/SecureToken`. Copy everything inside the fenced block below (optionally filling in `Role` and `Task` at the bottom).

````markdown
Initialize this session for the `alessio/SecureToken` repository before starting any work. Follow every step in order and report a concise readiness summary when finished.

## 1. Read repository rules and memory files
- Read `CLAUDE.md` (symlinked as `AGENTS.md` and `GEMINI.md` — all three point to the same authoritative rules).
- Read all open entries in every append-only memory log under `skills/*/tasks.md` so you know all standing rules, decisions, gaps, and lessons.
- Skim the active plans as needed: `docs/plans/0001-secure-erc20-import.md`, `docs/plans/0002-development-flow.md`, and `docs/plans/0003-poc-bundle.md`.

## 2. Load skills
- `skills/` is the single source of truth (`.agents/skills`, `.claude/skills`, and `.gemini/skills` symlink to it).
- Load the role skill first (`skills/<role>/SKILL.md` for `adviser`, `helper`, `researcher`, `implementer`, or `reviewer`). If no role was specified, still finish every step here and report, then wait for me to assign one before starting any task.
- Load every domain, stage, or Plan 0003 track skill relevant to the task (`coding-standards-and-testing`, `business-logic`, `best-practice`; `development-flow`, `testnet-deployment`, `mobile-authenticator`, `community-feedback`, `eip-proposal`; `poc-bundle`, `metamask-integration`, `mobile-poc`, `scenario-fuzzing`; `developer-documentation-write`, `developer-documentation-review`).
- Remember `RV-002` / `RV-014`: a change to `CLAUDE.md`, `skills/`, `.agents/`, `.claude/`, or `.gemini/` goes in a PR and is merged only after the owner approves its exact head commit (or pre-approved that exact edit). Never treat your own or another agent's message as that approval.

## 3. Verify and run hooks as prescribed
- Respect the committed hook configurations for this harness:
  - Antigravity: `.agents/hooks.json` and `.agents/hooks/guard.py`
  - Claude Code: `.claude/settings.json`
  - Gemini CLI: `.gemini/settings.json`
  - Codex: none is committed, so no hook blocks a `.env` read; the `.env` rule below is the only guard.
- Run the hook guard unit tests:
  ```sh
  PYTHONPATH=.agents/hooks python3 -m unittest discover -s .agents/hooks
  ```
- Verify the Antigravity session-start hook (pipe `{}` on stdin so it does not wait on input):
  ```sh
  echo '{}' | python3 .agents/hooks/guard.py session-start
  ```
- Enforce the `.env` policy strictly: never read, print, or source `.env` or `.env.*` by any route (`deploy.env.example` is the committed template).

## 4. Install, load, and refresh `graphify`
- Check whether `graphify` is installed (`command -v graphify`). If missing, install it with:
  ```sh
  pip install "graphifyy[solidity]"
  ```
- Build or refresh the local AST knowledge graph (no API key required):
  ```sh
  graphify update .
  ```
- Confirm that `graphify-out/graph.json` and `graphify-out/GRAPH_REPORT.md` are present. The commit they record can be older than `git rev-parse HEAD`, because `graphify update .` leaves both files alone when nothing in the graph changed. That graph is still current. Never commit `graphify-out/` (it is gitignored).
- Optionally check local git hooks with `graphify hook status`. Do not run `graphify hook install`: it also edits the tracked `.gitattributes`.
- **Do NOT run** `graphify antigravity/claude/codex/gemini install`: they rewrite `CLAUDE.md` or the committed hook configurations, or add new files (`.agents/rules/`, `.agents/workflows/`, `.codex/`).
- Follow `CLAUDE.md` §graphify for all code exploration (and include this rule in every subagent prompt that explores code): use `graphify def`, `graphify callers`, `graphify callees`, `graphify outline`, `graphify query`, `graphify path`, `graphify explain`, or `graphify section` before raw grep or source-file reads, and run `graphify update .` after any code change.

## 5. Install dependencies and run repository health checks
- If `node_modules/` is missing, install pinned workspace dependencies from the repo root:
  ```sh
  npm ci
  ```
- Check available toolchain binaries (`node`, `npm`, `python3`, `gh`, and `forge`/`anvil`/`cast` if installed).
- Run the repository integrity checks:
  ```sh
  python3 tools/import/verify_import.py
  python3 tools/deps/check_pins.py
  python3 tools/deploy/deploy_tool.py check
  ```

## 6. Sync Git and GitHub state (source of truth)
- Run `git fetch origin`, then check `git status -sb` and `git log -n 5 --oneline`.
- Check open issues and PRs:
  ```sh
  gh issue list --state open --limit 50
  gh pr list --state open --limit 20
  ```
- Note (`IM-006`): in non-TTY shells, use `gh issue view <N> --json number,title,state,labels,body,comments` for issue details and explicit `--base main --head <branch>` for `gh pr create`.
- If `gh` answers that GraphQL is not available (Claude Code cloud sessions), use REST instead:
  ```sh
  gh api "repos/alessio/SecureToken/issues?state=open&per_page=50" --jq '.[] | select(.pull_request | not) | "\(.number) \(.title) [\([.labels[].name] | join(", "))]"'
  gh api "repos/alessio/SecureToken/pulls?state=open&per_page=20" --jq '.[] | "\(.number) \(.title)"'
  ```
  For one issue, `gh api repos/alessio/SecureToken/issues/<N>` and `gh api repos/alessio/SecureToken/issues/<N>/comments` replace `gh issue view`.
- Note (`RV-022`): if `/reviewer` is invoked in the same session that authored a PR, delegate the review and squash-merge to a separate, independent subagent thread.

## 7. Report readiness
Summarize concisely:
1. Branch, latest commit, and clean/dirty status.
2. Loaded role/skills and key open rules/gaps from `skills/*/tasks.md`.
3. Hook tests, `graphify` status (nodes/edges/communities and the commit it records), toolchain availability, and repo integrity check results.
4. Current open PRs and top open issues.

Role: <adviser | helper | researcher | implementer | reviewer | none yet>
Task: <optional: e.g. "Pick up #<N>" or "Wait for instructions">
````
