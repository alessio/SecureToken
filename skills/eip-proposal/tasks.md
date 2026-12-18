# Tasks: EIP proposal

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (EP-001, EP-002, ...).
- Never delete an item. When it is finished or replaced, move it to Closed and set its status.
- `kind` is one of:
  - `rule`: a standing practice to follow on every task
  - `gap`: a known weakness in the code, tooling or docs
  - `decision`: a choice that was made, with the reason
  - `question`: something that needs an answer before work can finish
  - `lesson`: something learned from a prompt, a failure or a review
- `status` is one of: open, in progress, done, superseded.

Entry format:

```
### EP-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### EP-002 [decision] The reference implementation is already CC0-1.0
- Source: #69 (owner decision, 2026-12), #87
- Detail: The project's own files, including the reference implementation and test cases that Stage 4 copies into the proposal's assets folder, are licensed CC0 1.0 Universal from D1.4b (#87), so no relicensing step is left. The ERC text still needs its own CC0 copyright section. Third-party code in the assets, if any, keeps its licence. Check EIP-1's current wording before drafting.
- Status: open

### EP-001 [decision] ERCs go to ethereum/ERCs, not ethereum/EIPs
- Source: flow guide Stage 4 step 3, 2026-12-15
- Detail: The guide says ethereum/EIPs. Standards Track ERC proposals are submitted to the ethereum/ERCs repository. Check the current EIP-1 process before submitting.
- Status: open


## Closed
