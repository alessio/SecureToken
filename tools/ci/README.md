# tools/ci: CI checks

Checks that keep the GitHub Actions workflows safe (#17). Python standard library only.

## Usage

```bash
# What CI runs: the unit tests, which include the workflow lint over every .github/workflows/*.yml
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests

# The workflow lint alone, over the repository's workflows
PYTHONPATH=tools/ci python3 -m unittest discover -s tools/ci/tests -k RepositoryWorkflowsTest
```

## Workflow lint (`cicheck.workflow_lint`)

Every `*.yml` and `*.yaml` file in `.github/workflows` must follow three rules. The lint reads
lines, not YAML. Comment lines are ignored, except for the `MEMO_CACHE_DIR` rule. Each problem
names its line.

| Rule | Passes | Fails |
|---|---|---|
| Every `uses:` is pinned to a full commit SHA (40 lower-case hex digits), with the version as a comment. Local actions (`uses: ./…`) are exempt. | `uses: actions/checkout@<sha> # v5`, `# v5.0.0` | `@v5`, `@main`, a short or upper-case SHA, a SHA without `# vN` |
| The workflow declares `permissions:` at the top level (column 0). | `permissions: {contents: read}` | no `permissions:`, or only job-level ones |
| Only `nightly.yml` may restore the shared memo cache (CLAUDE.md §4: gating jobs never restore it). | a `gh cache delete` of `memo-*` caches, as in `memo-cache-reset.yml` | `MEMO_CACHE_DIR` on any line; an `actions/cache` step (or `actions/cache/restore`, `/save`) whose `key` or `restore-keys` contains `memo-` |

Public interface: `lint(name, text)` applies every rule to the workflow file `name` (a base name
such as `ci.yml`). `uses_problems`, `permissions_problems` and `memo_cache_problems` are the
single rules, `workflow_files(root)` lists the files, and `PINNED_USES` and
`MEMO_CACHE_WORKFLOWS` are the pin pattern and the workflows allowed to restore the memo cache.

## Pinning an action

The Claude sessions on this repository can only reach `alessio/SecureToken` on GitHub, so they
cannot look up a tag's commit. Take the SHA from a CI run instead, and never invent one:

1. Push the change with the action pinned by tag, for example `uses: actions/checkout@v5`. The
   lint fails on that run, which is expected.
2. In the run's "Set up job" log, find the line
   `Download action repository 'actions/checkout@v5' (SHA:<sha>)`.
3. Pin it as `uses: actions/checkout@<sha> # v5`, and push again.

A reviewer checks a pin the same way, against the log of a run that used the tag.
