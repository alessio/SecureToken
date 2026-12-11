"""Check that the JS, Solidity and port dependencies are pinned (S1.2, #4; S1.2b, #21; S1.2c, #52).
Standard library only.

Public interface:
- `depcheck.npm`: `floating_specs(package_json)`, `version_conflicts(packages)`,
  `lockfile_problems(lock, root, workspaces)`, the overrides (S1.2c, #52)
  `override_entries(package_json)`, `override_problems(root, workspaces)` and
  `unapplied_overrides(lock, root)`, and the helpers `is_exact_version`, `dependency_specs` and
  `declarations`
- `depcheck.foundry`: `config_problems(config, project_dir)`, `root_from(project_dir)`, `SOLC_VERSION`
- `depcheck.ports`: `apt_pin_problems(text)`, `apt_names(text)`, `KOTLIN_APT_PACKAGES`,
  `maven_pin_problems(text)`, `maven_paths(text)`, `KOTLIN_MAVEN_JARS`,
  `swift_problems(package_swift, resolved)` (= `swift_requirement_problems` + `swift_pin_problems`),
  `swift_dependencies(package_swift)` and `package_identity(url)`
- `depcheck.tree`: `check_tree(root, lockfile=None, swift_resolved=None)` -> `TreeReport`, the
  committed-tree check that `check_pins.py` runs
- `depcheck.unapplied`: `main(argv=None)`, the command line of `unapplied_overrides.py` (S1.2c, #52)
- `InputError`: input that cannot be checked (the command line exits 2)

Every check returns a list of problems; an empty list means it passed.
"""
from depcheck.errors import InputError

__all__ = ["InputError"]
