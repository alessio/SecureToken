# Tasks: best practice

Structured log of rules, gaps, decisions, questions and lessons for this skill.

## How to use this file

- Add new items at the top of Open, using the next free ID (P-001, P-002, ...).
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
### P-000 [kind] Short title
- Source: file, README section, or prompt (with date)
- Detail: what is true, and what to do
- Status: open
```

## Open

### P-016 [rule] An error never quotes input that can hold a key
- Source: #193, #194 (PRs #195, #198, 2027-01-02)
- Detail: Parsers and libraries often quote the value they could not read. `twofa` passed on such a message, and it could hold all or part of the device key. Where the input can hold a key, print a fixed text, or only the kind and place of the error. Test it with a key in the wrong place, in damaged input, and in stdout and stderr. One limit is accepted: once the input can be read, the cores' errors can still quote the request and the policy, such as `primaryType` or `chainId` (`ports/rust/README.md`).
- Status: open

### P-015 [rule] Read untrusted text with an ASCII allowlist, and check its length first
- Source: #191, #203, #207 (PRs #204, #208, 2027-01-02)
- Detail: Library parsers accept more than they seem to. In Kotlin, `Character.digit` took full-width and other non-ASCII digits in a key and an address, and Swift's `UInt8(_, radix: 16)` takes a sign. Check every character against the allowed ASCII set yourself. Check the length before a costly conversion: a number of a million digits took Kotlin 16 s.
- Status: open

### P-014 [decision] The project is CC0-1.0
- Source: #69 (owner decision, 2026-12), #87
- Detail: The project's own code and documentation are dedicated to the public domain under CC0 1.0 Universal (`LICENSE`, pinned by size and SHA-256 in `tools/deploy/deploytool/licence.py`). Third-party code and media keep their own licences: OpenZeppelin (MIT) and its copies under `tools/deploy/tests/fixtures/sources/openzeppelin/`, every package dependency, and the Unsplash cover photo. The frozen token snapshot under `tools/deploy/tests/fixtures/sources/project/` is the project's own code and is covered by `LICENSE`; its MIT header is historical and stays because the export tests pin its hash. New project files carry the CC0 1.0 identifier on an SPDX line, and `tools/deploy/tests/test_repo_licence.py` enforces it for every tracked file outside `tools/deploy/tests/fixtures/sources/`. Do not add a `license` field to a `package.json` without running the Lockfiles workflow, since it changes `package-lock.json`.
- Status: open

### P-012 [decision] Compiler and library review result
- Source: Attack vector analysis 2026-12-04
- Detail: OpenZeppelin 5.0.2 is the release that fixed CVE-2024-27094 (Base64, unused here). Eight known solc 0.8.24 bugs exist; none is triggered by this code. Moving to a current 0.8.x release is still recommended.
- Status: open

### P-011 [rule] Alert on recovery and role events
- Source: Attack vector analysis 2026-12-04, M-4
- Detail: Owners must see RecoveryProposed, GuardianSet, BackupSet and AuthenticatorSet within the recovery delay. Ship alerting or clear guidance with any deployment.
- Status: open

### P-010 [rule] Deployment values have safe bounds
- Source: Attack vector analysis 2026-12-04, M-1
- Detail: Never deploy with a recoveryDelay above 90 days. v5 accepts any value and a large one breaks recovery for every account. Recommended range: 7 to 30 days.
- Status: open

### P-009 [lesson] Signature phishing and EIP-7702 sweepers target exactly these keys
- Source: Attack vector analysis 2026-12-04, H-2 and M-5
- Detail: Relayable EIP-712 signatures are the main drainer technique, and EIP-7702 sweeper contracts automate leaked-key theft. Assume device signatures will be phished and wallet keys will leak; design so that one key alone cannot move significant value.
- Status: open

### P-008 [gap] "Two-factor" claim does not hold after enrollment
- Source: Attack vector analysis 2026-12-04, H-1
- Detail: The README and name promise two factors, but v5 spends and changes roles with the device alone. Until v6 ships, state this in the README Limits.
- Status: open

### P-007 [rule] Security reviews end with runnable proofs
- Source: Attack vector analysis 2026-12-04
- Detail: Every confirmed finding gets a scenario in poc_attacks.js and a tasks.md entry in the matching skill.
- Status: open

### P-001 [gap] The contract has not been audited
- Source: README header and "Limits"
- Detail: The project is research code. Do not deploy it with real value until an independent audit is complete and its findings are closed.
- Status: open

### P-005 [decision] Deployment values are not set in the repo
- Source: README "Limits" and `constructor`
- Detail: `recoveryDelay` is chosen at deployment and must be at least 2 days. The initial supply holder must enroll before distributing tokens. Record these values for each environment.
- Status: open

### P-006 [rule] SVG is the source for diagrams
- Source: `diagrams/`
- Detail: Edit the SVG, then regenerate the PNG from it. Do not hand-edit a PNG.
- Status: open

## Closed

### P-002 [gap] Two copies of the contract
- Source: `contracts/TwoFactorToken.sol`, `foundry/src/TwoFactorToken.sol`
- Detail: The two files were identical at packaging, but nothing keeps them in step. Choose one source and make the other a copy step or a symlink.
- Resolution: Phase 1 kept one canonical token at `contracts/src/TwoFactorToken.sol` (PR #18). The remaining copies in `enterprise/` and `migration/` are removed by #14.
- Status: done

### P-003 [gap] Dependencies use caret ranges
- Source: `js/package.json`
- Detail: `ethers` is `^6.13.0` and `ganache` is `^7.9.2`. Pin the exact versions, or commit a lockfile and record it. Also record the Foundry and solc versions used for the last green run.
- Resolution: PR #25 pinned every JS dependency exactly with one root lockfile, and PR #27 pinned the ports. Foundry v1.9.0, solc 0.8.24 and Node 22.23.4 are recorded and checked by `tools/deps/check_pins.py`.
- Status: done

### P-004 [gap] The results table is a snapshot
- Source: README "Results (at packaging)"
- Detail: The counts (33 Node checks, 42 Foundry tests, 19 invariants, and so on) will go stale when tests change. Re-run and update, or label the table as stale.
- Resolution: Every stated count is pinned in `tools/ci/baselines.json` and checked in CI (PRs #29, #31, #36). The README table stays a historical snapshot; S1.4 (#6) reports stated against actual.
- Status: done

### P-013 [decision] Dependabot alerts are triaged on #42
- Source: #42 (2026-11-20), skills update 2026-12-09
- Detail: 16 alerts, all in test and dev tooling (14 through ganache 7.9.2, 2 through solc's tmp). None reaches a production or browser path. The response (accept with a reason, replace ganache with anvil, or pin tmp with an override) is the Adviser's decision on #42. Do not merge Dependabot PRs directly.
- Resolution: Every alert is fixed (2026-12-30). Overrides pin solc's tmp and ethers' ws (`tools/deps/README.md`, "Overrides"), and anvil replaced ganache, which #168 removed (#51). Still do not merge Dependabot PRs directly: only the Lockfiles workflow regenerates `package-lock.json`.
- Status: done
