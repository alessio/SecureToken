---
name: best-practice
description: Security and engineering best practice for the TwoFactorToken repo: EIP-712 signature handling, access control, dependency pinning, repo hygiene, documentation accuracy and release readiness. Use when reviewing security-sensitive changes, changing dependencies or build setup, preparing a release or deployment, or deciding whether the project is ready beyond research use.
---

# Best practice

This repo is research code and has not been audited. Keep that status visible until an independent audit is complete.

Read `tasks.md` in this folder before starting. Its open items belong to the release checklist.

## Signatures (EIP-712)

- Every signed message includes the account, the role or amount, a nonce and a deadline. A signature missing one of these can be replayed or used out of context.
- Consume the nonce on success only. Make the check exact (equal to the stored value, not at least it).
- Let the EIP-712 domain (chain ID and contract address) do its job. Do not reuse a signature across contracts or chains.
- Changing the domain name or version invalidates every outstanding signature. Treat that as a breaking change.
- Rely on the library's revert on an invalid signature. Never compare an unchecked recovered address against an expected one.
- Test each signed type twice: once with a tampered payload, and once with a replayed signature.

## Access control

- Check the caller (`_msgSender()`) against the stored role. When a role is optional, test for the zero address before comparing, so an unset role never matches a caller.
- Keep the wallet key's veto path separate from the backup key's, as `cancelRecovery` does. The unlimited path must not be reachable with the wallet key.
- Do not add loops over user-supplied lists. The contract has none, and it should stay that way.

## Effects and ordering

- Update state before moving tokens. `_authorize` consumes the nonce before `_transfer` runs.
- Check a counter's cap before incrementing it. `vetoCount` is a `uint8` with a cap of 3, and the code checks the cap first.
- Keep casts safe. `executeAfter` is cast to `uint64`. Confirm the value fits for any delay you configure.

## Dependencies and build

- Pin exact versions. `@openzeppelin/contracts` is pinned at 5.0.2. `ethers` (`^6.13.0`) and `ganache` (`^7.9.2`) use caret ranges. Pin them, or commit a lockfile and record it.
- Record the versions used for each green run: solc 0.8.24, Foundry, and Node.
- Do not commit `node_modules`, `out/`, `cache/` or `echidna-corpus/`.
- The Foundry remapping reads OpenZeppelin from `js/node_modules`, so run `npm install` in `js/` first. Keep that step explicit in any setup change.

## Repo hygiene and documentation

- One source for the contract. `contracts/` and `foundry/src/` must match. Prefer a sync step or a symlink over two copies edited by hand.
- The README results table is a snapshot "at packaging". Re-run the suites and update it, or mark it stale.
- Diagrams: the SVG is the source and the PNG is derived. Regenerate each PNG after its SVG changes.
- Keep the README "Limits" section accurate. When a new limit is found, add it there and in `tasks.md`.
- Keep the image credit for `assets/` with the image.

## Release checklist

1. Node tests, the full Foundry suite and Echidna at the documented call count all pass.
2. Each mutant is either killed, or has a recorded reason for surviving.
3. The `echidna_reach_*` results are reviewed as reachability evidence, not as safety failures.
4. The contract copies match, and dependencies are pinned.
5. The README rules and limits match the code.
6. An independent audit is complete and its findings are closed. Otherwise the release is labelled research only.
7. Deployment values are chosen on purpose: `recoveryDelay` (at least 2 days), the initial supply holder, and that holder's enrollment step.
8. After deployment, verify the source on the block explorer, and record the address and constructor arguments.

## Review checklist for a change

- Does it change a signed type, the domain, or a nonce rule? If so, the release is breaking.
- Does every new revert have a test that checks it?
- Was any check removed, even one that looks redundant? Check the mutant list.
- Did the README and the diagrams change with the code?

## Keeping tasks.md current

- When the user gives a new practice, prompt, lesson or decision, add an entry to `tasks.md` in the same turn.
- Never delete an entry. Move it to Closed and set its status.
