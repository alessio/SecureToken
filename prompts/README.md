<!-- SPDX-License-Identifier: CC0-1.0 -->

# Prompts

Reusable prompts for starting and running agent/LLM sessions (**Antigravity**, **Codex**, **Claude Code**, and **Gemini CLI**) against this repository.

| File | Purpose |
|---|---|
| [session-init.md](session-init.md) | Bootstrap a new session: load repository rules, all `skills/*/tasks.md` memory files, role/domain skills, hooks, `graphify`, dependencies, and GitHub issue/PR state. |

## Usage

- **Copy/paste**: Copy the fenced prompt block from [session-init.md](session-init.md) into the first message of a new Antigravity, Codex, Claude Code, or Gemini CLI session. Replace `<role>` (or omit it if you have not picked a role yet) and optionally append your task (e.g. `Pick up #90` or `/reviewer pr #101`).
- **File reference**: In agents that support file mentions, pass `@prompts/session-init.md` (or ask the agent to "Follow `prompts/session-init.md` as `implementer`").
