"""Unit tests for .agents/hooks/guard.py."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard  # noqa: E402


class EnvGuardTests(unittest.TestCase):
    def test_denies_root_env_for_antigravity(self) -> None:
        payload = {"toolCall": {"name": "read_file", "args": {"Path": "/repo/.env"}}}
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_denies_legacy_absolute_path_key(self) -> None:
        payload = {"toolCall": {"name": "view_file", "args": {"AbsolutePath": "/repo/.env.staging"}}}
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_denies_dot_env_variant_and_windows_separators(self) -> None:
        payload = {"toolCall": {"name": "read_file", "args": {"Path": "contracts\\.env.sepolia"}}}
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_denies_normalized_dot_slash_env_path(self) -> None:
        payload = {"toolCall": {"name": "read_file", "args": {"Path": "/repo/sub/../.env/."}}}
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_denies_env_for_gemini_before_tool(self) -> None:
        payload = {"tool_name": "read_file", "tool_input": {"file_path": "./.env.local"}}
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_denies_env_in_gemini_read_many_files_list(self) -> None:
        payload = {
            "tool_name": "read_many_files",
            "tool_input": {"paths": ["README.md", "contracts/.env.production"]},
        }
        res = guard.handle_env(payload)
        self.assertEqual(res["decision"], "deny")

    def test_allows_deploy_env_example(self) -> None:
        payload = {"toolCall": {"name": "read_file", "args": {"Path": "/repo/deploy.env.example"}}}
        self.assertEqual(guard.handle_env(payload), {"decision": "allow"})

    def test_allows_normal_source_file(self) -> None:
        payload = {"toolCall": {"name": "read_file", "args": {"Path": "contracts/src/TwoFactorToken.sol"}}}
        self.assertEqual(guard.handle_env(payload), {"decision": "allow"})

    def test_handles_empty_payload(self) -> None:
        self.assertEqual(guard.handle_env({}), {"decision": "allow"})

    def test_main_env_fails_closed_on_malformed_stdin(self) -> None:
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("{not-json")), mock.patch.object(sys, "stdout", out):
            rc = guard.main(["env"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())["decision"], "deny")


class SessionStartTests(unittest.TestCase):
    def test_noop_when_graphify_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "graphify-out").mkdir()
            (root / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
            res = guard.handle_session_start(
                {"workspacePaths": [str(root)]},
                default_root=root,
                which_fn=lambda _: None,
            )
            self.assertEqual(res, {})

    def test_noop_when_graph_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = guard.handle_session_start(
                {"workspacePaths": [str(root)]},
                default_root=root,
                which_fn=lambda _: "/usr/bin/graphify",
            )
            self.assertEqual(res, {})

    def test_injects_context_when_graph_fresh_and_falls_back_to_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "graphify-out").mkdir()
            (root / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
            res = guard.handle_session_start(
                {"cwd": str(root)},
                default_root=Path("/nonexistent"),
                which_fn=lambda _: "/usr/bin/graphify",
            )
            msg = res["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("graphify-out/graph.json is present", msg)
            self.assertNotIn("needs_update", msg)

    def test_notes_stale_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "graphify-out").mkdir()
            (root / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
            (root / "graphify-out" / "needs_update").write_text("", encoding="utf-8")
            res = guard.handle_session_start(
                {"workspacePaths": [str(root)]},
                default_root=root,
                which_fn=lambda _: "/usr/bin/graphify",
            )
            msg = res["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("needs_update", msg)

    def test_main_session_start_fails_open_on_malformed_stdin(self) -> None:
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("{not-json")), mock.patch.object(sys, "stdout", out):
            rc = guard.main(["session-start"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue()), {})


if __name__ == "__main__":
    unittest.main()
