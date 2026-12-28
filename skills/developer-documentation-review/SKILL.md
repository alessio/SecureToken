---
name: developer-documentation-review
description: "Developer Documentation Review - how to review a setup, build, run or test guide by following it as a newcomer would, against the code and the real software. Use when reviewing a pull request that adds or changes a guide, runbook, quick start or README instructions."
---

# Developer documentation: review

Read `tasks.md` in this folder first. The `reviewer` skill still governs independence (RV-022), the verdict and merging; this adds what a guide needs.

## Method

1. **Follow it, do not just read it.** Start with a fresh clone, a new browser profile and a new wallet. Run the blocks as printed, in the printed order, keeping only the state the guide creates. Give the most attention to what the pull request lists as not run.
2. **Use the real software** the reader will use. Where it cannot run, or a step is owner-only or needs a real key or `.env`, use the closest stand-in, such as a local chain with a public network's chain ID, and say so.
3. **Check every claim against the code:** commands, paths, addresses, keys, numbers, menu names, expected text and troubleshooting symptoms. Bring each failure symptom about and see that it looks as described.
4. **Try the reader's mistakes and leftovers:** already connected, wrong account selected, wrong network, a second run, a cached page, a rejected prompt, a reload.
5. **Check safety:** keys, hosting, clean-up, and whether an account with a public key can be used on a public network. Compare with the issue that defines the test.

## Findings

- Order them: **must fix** (the reader is stuck, gets a wrong result or is at risk), then smaller ones.
- Say what you saw, not what you think would happen. Give the versions used.
- Attach tested replacement text as a `suggestion` on the line.
- A failure caused by the product is a `type:bug`, not a wording fix. Test the proposed fix in the states a real user can be in before calling it enough.
- List what you did **not** test.

## Re-review

Read the whole file again, not only the changes, and run the changed blocks. A head you have not reviewed has no verdict.

## Keeping tasks.md current

When the owner gives a new rule, lesson, decision or question for this skill, add an entry to `tasks.md` in the same turn. Never delete an entry: move it to Closed and set its status.
