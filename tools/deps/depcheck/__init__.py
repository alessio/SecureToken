"""Check that the JS and Solidity dependencies are pinned (S1.2, #4). Standard library only.

Public interface:
- `depcheck.npm`: `floating_specs(package_json)`, `version_conflicts(packages)`,
  `lockfile_problems(lock, root, workspaces)`, and the helpers `is_exact_version`,
  `dependency_specs` and `declarations`
- `depcheck.foundry`: `config_problems(config, project_dir)`, `root_from(project_dir)`, `SOLC_VERSION`
- `depcheck.tree`: `check_tree(root, lockfile=None)` -> `TreeReport`, the committed-tree check
  that `check_pins.py` runs
- `InputError`: input that cannot be checked (the command line exits 2)

Every check returns a list of problems; an empty list means it passed.
"""
from depcheck.errors import InputError

__all__ = ["InputError"]
