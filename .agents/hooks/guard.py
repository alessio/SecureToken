#!/usr/bin/env python3
"""Workspace hooks for Antigravity and Gemini CLI.

Subcommands:
- ``env``: PreToolUse / BeforeTool guard denying reads of ``.env`` and ``.env.*`` files.
- ``session-start``: Antigravity SessionStart hook injecting Graphify context when
  ``graphify`` is installed and ``graphify-out/graph.json`` exists.
"""
from __future__ import annotations

import json
import posixpath
import shutil
import sys
from pathlib import Path

_DENY_REASON = (
    "Reading .env files is denied by repository policy (CLAUDE.md §6). "
    "Use deploy.env.example as the template."
)
_MALFORMED_DENY_REASON = "Malformed hook payload in .env read guard."


def is_env_file(raw_path: str) -> bool:
    """Return True when ``raw_path`` targets a ``.env`` or ``.env.*`` path."""
    if not raw_path or not isinstance(raw_path, str):
        return False
    cleaned = raw_path.strip().replace("\\", "/")
    if not cleaned:
        return False
    normalized = posixpath.normpath(cleaned)
    for segment in normalized.lower().split("/"):
        if segment == ".env" or segment.startswith(".env."):
            return True
    return False


def _collect_paths(mapping: object, keys: tuple[str, ...]) -> list[str]:
    if not isinstance(mapping, dict):
        return []
    found: list[str] = []
    for key in keys:
        val = mapping.get(key)
        if isinstance(val, str) and val:
            found.append(val)
    paths_list = mapping.get("paths")
    if isinstance(paths_list, list):
        for item in paths_list:
            if isinstance(item, str) and item:
                found.append(item)
    return found


def extract_read_paths(payload: dict) -> list[str]:
    """Extract candidate file paths from Antigravity PreToolUse or Gemini BeforeTool JSON."""
    candidates: list[str] = []
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        candidates.extend(
            _collect_paths(tool_call.get("args"), ("Path", "AbsolutePath", "path", "file_path"))
        )
    candidates.extend(
        _collect_paths(payload.get("tool_input"), ("file_path", "path", "Path", "AbsolutePath"))
    )
    return candidates


def handle_env(payload: dict) -> dict:
    """Evaluate an env-read guard request and return a hook decision object."""
    for path in extract_read_paths(payload):
        if is_env_file(path):
            return {"decision": "deny", "reason": _DENY_REASON}
    return {"decision": "allow"}


def resolve_workspace_root(payload: dict, default_root: Path) -> Path:
    """Resolve the workspace root from SessionStart metadata or fallback to repo root."""
    workspace_paths = payload.get("workspacePaths")
    if isinstance(workspace_paths, list) and workspace_paths:
        first = workspace_paths[0]
        if isinstance(first, str) and first:
            candidate = Path(first)
            if candidate.is_dir():
                return candidate
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        candidate = Path(cwd)
        if candidate.is_dir():
            return candidate
    return default_root


def handle_session_start(
    payload: dict,
    *,
    default_root: Path | None = None,
    which_fn=shutil.which,
) -> dict:
    """Return a SessionStart injectSteps payload when Graphify is available and built."""
    if not which_fn("graphify"):
        return {}
    repo_root = default_root or Path(__file__).resolve().parents[2]
    root = resolve_workspace_root(payload, repo_root)
    graph_file = root / "graphify-out" / "graph.json"
    if not graph_file.is_file():
        return {}
    if (root / "graphify-out" / "needs_update").exists():
        msg = (
            "graphify-out/graph.json exists but is marked needs_update; run "
            "`graphify update .` before querying. Follow CLAUDE.md §graphify: "
            "query the graph before raw grep or source-file reads, and run "
            "`graphify update .` after modifying code."
        )
    else:
        msg = (
            "graphify-out/graph.json is present. Follow CLAUDE.md §graphify: "
            "use `graphify query`, `graphify def`, `graphify callers`, `graphify path`, "
            "or `graphify explain` before raw grep or source-file reads, and run "
            "`graphify update .` after modifying code."
        )
    return {"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    mode = args[0] if args else ""
    raw = sys.stdin.read()
    malformed = False
    payload: dict = {}
    if raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                payload = parsed
            else:
                malformed = True
        except Exception:
            malformed = True

    if mode == "env":
        if malformed:
            result = {"decision": "deny", "reason": _MALFORMED_DENY_REASON}
        else:
            try:
                result = handle_env(payload)
            except Exception:
                result = {"decision": "deny", "reason": _MALFORMED_DENY_REASON}
    elif mode == "session-start":
        if malformed:
            result = {}
        else:
            try:
                result = handle_session_start(payload)
            except Exception:
                result = {}
    else:
        result = {}

    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
