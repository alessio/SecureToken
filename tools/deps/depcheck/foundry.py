"""Foundry pin checks: solc 0.8.24, and OpenZeppelin only from the repository-root node_modules."""

SOLC_VERSION = "0.8.24"


def root_from(project_dir: str) -> str:
    """The relative path from `project_dir` back to the repository root: `..` once per component.

    Raises `ValueError` unless `project_dir` is a normalised relative POSIX path below the root.
    """
    parts = project_dir.split("/")
    if project_dir.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"project directory {project_dir!r} is not a normalised relative path")
    return "/".join([".."] * len(parts))


def config_problems(config: dict, project_dir: str) -> list:
    """Why `config` (a foundry.toml parsed by `tomllib`) breaks the pins for `project_dir`.

    `[profile.default]` must set `solc_version = "0.8.24"`, `remappings` to exactly
    `["@openzeppelin/=<up>/node_modules/@openzeppelin/"]` and `allow_paths` to exactly
    `["<up>/node_modules"]`, where `<up>` is `root_from(project_dir)`.
    """
    up = root_from(project_dir)
    default = _table(_table(config, "profile"), "default")
    problems = []
    solc = default.get("solc_version")
    if solc != SOLC_VERSION:
        found = "is missing" if solc is None else f"is {solc!r}"
        problems.append(f"[profile.default] solc_version {found}; expected {SOLC_VERSION!r}")
    expected = {
        "remappings": [f"@openzeppelin/={up}/node_modules/@openzeppelin/"],
        "allow_paths": [f"{up}/node_modules"],
    }
    for key, value in expected.items():
        if default.get(key) != value:
            problems.append(f"[profile.default] {key} is {default.get(key)!r}; expected {value!r}, "
                            "the repository-root node_modules")
    return problems


def _table(obj, key):
    value = obj.get(key) if isinstance(obj, dict) else None
    return value if isinstance(value, dict) else {}
