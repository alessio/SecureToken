---
name: developer-documentation-write
description: "Developer Documentation Write - how to write setup, build, run and test guides that a developer who has never seen this repo can follow literally. Use when writing or changing a guide, runbook, quick start or README instructions under docs/, apps/, tools/ or contracts/."
---

# Developer documentation: writing

Read `tasks.md` in this folder first. Load the skills for what the guide describes. The independent check is `developer-documentation-review`.

## Before writing

1. **Name the reader and the finish line.** For example: a new developer on a new machine, ending with a completed smoke test and a report.
2. **Read the code for every behaviour you will describe.** READMEs and issues are leads, not proof. Look for what a reader cannot guess: clocks, timeouts, caches, stored state, per-origin storage, the order of calls.
3. **Split by what the reader needs.** Offer the path that needs no accounts, money or other people first. Say what each path cannot test.

## Shape

Setup (tools with versions, and where to get them), build, run, test steps, clean-up, how to report, troubleshooting.

- One command block per step, tagged with its language, with no prompts or output mixed in.
- For each block, the reader must know the terminal, the directory and the variables it needs. A variable set in one terminal is not set in another, and a terminal running a server is busy.
- Test steps are a table of *do* and *expect*. Give the exact on-screen text, and the wait if the screen lags.
- Cover macOS and Linux where they differ, and say which steps do not work on one of them.
- Two tests on one machine must not share an address: a browser keeps storage, wallet permissions and cached files per origin.

## Safety

- Only public test keys may appear, each labelled as public. Warn where an account holding one can still be selected on a public network.
- Never tell a developer or tester to import a deployer key, a recovery phrase or a key with real value, or to open or source a `.env` file. The one exception is the owner's deployment runbook in `contracts/script/README.md` (CLAUDE.md §6).
- Give the risk with each hosting option: who can change the page, what else on the same origin can read its stored keys, and what happens to them at a new address.

## Verify before opening the pull request

1. On a **fresh clone**, run every command block as printed, in order. Never run a step that is owner-only or needs a real key or `.env`: rehearse it on a local chain and say so.
2. Follow **every step** with the **software the reader will use**. A test double is not the real thing: the steps tried with a built-in test wallet passed, but real MetaMask failed on the first transaction (#147). Take menu names from the real software and name its version.
3. Bring about each symptom in the troubleshooting table, and copy its text from the screen.
4. In the pull request, list what ran and what did not (platforms, devices, networks, installers). Never describe an unrun step as working.

## When the guide meets a product bug

File a `type:bug`. A docs pull request does not fix code. If the guide merges first, give the workaround, name the reason, and remove it in the pull request that fixes the bug.

## After a review

Fetch all review comments from the API before answering: notifications can arrive late or in parts. Re-run what you changed, and say which new text the reviewer has not seen.

## Keeping tasks.md current

When the owner gives a new rule, lesson, decision or question for this skill, add an entry to `tasks.md` in the same turn. Never delete an entry: move it to Closed and set its status.
