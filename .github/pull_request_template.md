## Spec
Closes #

## Summary
<!-- What changed and why, mapped to the spec's acceptance criteria. -->

## TDD checklist
- [ ] Failing tests were committed before the implementation
- [ ] Every acceptance criterion and test case from the spec is covered
- [ ] Edge and failure cases are tested
- [ ] Code is modular, with a clear public interface and no hidden global state
- [ ] Memoized functions are pure, have a unique namespace, and bump the version if behaviour changed
- [ ] No memoized function takes or returns secrets (keys, seeds, mnemonics, passwords)
- [ ] No secrets in logs. Token comparisons are constant-time.
- [ ] Docs updated
- [ ] `tools/ci/baselines.json` is unchanged, or the Summary lists each change with its `type:bug` and the decision that `tools/ci/README.md` requires.
