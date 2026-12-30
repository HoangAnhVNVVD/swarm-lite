import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swarm_lite import checkpoint, patcher, router, swarm, verify  # noqa: E402


class TestSwarmLitePublic(unittest.TestCase):
    def test_pick_files_and_fast_path(self):
        tree = ["src/calc.py", "tests/test_calc.py", "README.md"]
        picked = router.pick_files("fix bug in calc.py", tree)
        self.assertEqual(picked, ["src/calc.py"])
        rt = router.route_task("fix bug in calc.py", picked, prior_fails=0)
        self.assertTrue(rt["fast_path"])
        self.assertIsNone(rt["planner"])
        self.assertEqual(rt["worker"], "fast")

        rt_heavy = router.route_task("refactor auth security", picked, prior_fails=0)
        self.assertFalse(rt_heavy["fast_path"])
        self.assertEqual(rt_heavy["planner"], "planner")

    def test_rpm_bucket_and_finish_reason_guards(self):
        with tempfile.TemporaryDirectory() as td:
            b = router.GlobalRPMBucket(max_rpm=3, lock_file=Path(td) / "rpm.json")
            for _ in range(3):
                b.acquire()

        class FakeResp:
            def __init__(self, lines):
                self._lines = lines
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def __iter__(self):
                return iter(self._lines)

        with patch.object(router, "load_key", return_value="dummy"), patch.object(
            router._OPENER,
            "open",
            return_value=FakeResp([b'data: {"choices":[{"delta":{"content":"partial"}}]}\n', b"data: [DONE]\n"]),
        ):
            with self.assertRaises(RuntimeError):
                router.call_llm("fast", "sys", "usr", retries=0)

        seen_mt = []

        def fake_len(req, timeout=0):
            payload = json.loads(req.data.decode("utf-8"))
            seen_mt.append(payload["max_tokens"])
            if len(seen_mt) == 1:
                return FakeResp([b'data: {"choices":[{"delta":{"content":"<<<<<<< SEARCH"},"finish_reason":"length"}]}\n', b"data: [DONE]\n"])
            return FakeResp([b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n', b"data: [DONE]\n"])

        with patch.object(router, "load_key", return_value="dummy"), patch.object(router._OPENER, "open", side_effect=fake_len):
            res = router.call_llm("fast", "sys", "usr", max_tokens=1024, retries=2)
        self.assertEqual(res["text"], "ok")
        self.assertEqual(seen_mt, [1024, 2048])

    def test_patcher_bom_crlf_cp1252_and_scope_lock(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            f_bom = repo / "bom.py"
            f_bom.write_bytes(b"\xef\xbb\xbfdef f():\r\n    return 1\r\n")
            blocks = patcher.parse_search_replace("<<<<<<< SEARCH\ndef f():\n    return 1\n=======\ndef f():\n    return 2\n>>>>>>> REPLACE")
            rec = patcher.apply_update(repo, "bom.py", {"bom.py"}, blocks, None)
            raw = f_bom.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            self.assertIn(b"return 2\r\n", raw)

            f_bom.write_bytes(b"other_worker_patch")
            self.assertFalse(patcher.compare_and_restore(rec))
            self.assertEqual(f_bom.read_bytes(), b"other_worker_patch")

            f_cp = repo / "win.py"
            f_cp.write_bytes(b"# \xff\xfe bad utf8\n")
            with self.assertRaises(ValueError):
                patcher.apply_update(repo, "win.py", {"win.py"}, blocks, None)

            with self.assertRaises(ValueError):
                patcher.apply_update(repo, "bom.py", {"bom.py"}, None, "overwrite\n")

            with self.assertRaises(PermissionError):
                patcher.safe_resolve(repo, "../escape.py", {"bom.py"})
            with self.assertRaises(PermissionError):
                patcher.safe_resolve(repo, "tests/test_a.py", {"bom.py"})

    def test_verify_inproc_no_pycache_and_cmd_comspec(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")
            v = verify.verify_file_inproc(repo, "ok.py")
            self.assertEqual(v["status"], "PASS")
            self.assertFalse((repo / "__pycache__").exists())

            (repo / "page.html").write_text("<h1>hi</h1>\n", encoding="utf-8")
            uv = verify.run_verify(repo, ["page.html"])
            self.assertEqual(uv["status"], "UNVERIFIED")

            if os.name == "nt":
                (repo / "check.cmd").write_text("@echo off\r\necho CMD_OK\r\nexit /b 0\r\n", encoding="utf-8")
                r = verify.run_verify(repo, ["page.html"], verify_cmd=str(repo / "check.cmd"))
                self.assertEqual(r["status"], "PASS")
                self.assertIn("CMD_OK", r["detail"])

    def test_execute_run_fast_path_escalate_to_planner(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_mod.py").write_text("import unittest\nfrom mod import add\n", encoding="utf-8")

            calls = []

            def fake_llm(role_model, sys_p, usr_p, **kw):
                calls.append(role_model)
                if "REPO TREE" in usr_p:
                    return {"text": '{"contract":"add(a,b)","tasks":[{"file":"mod.py","instruction":"fix add"}]}', "usage": {"total_tokens": 50}, "finish_reason": "stop"}
                if "VERIFY:" in usr_p:
                    return {"text": '{"approve": true, "reason": "ok"}', "usage": {"total_tokens": 20}, "finish_reason": "stop"}
                if len(calls) <= 2:
                    return {"text": "<<<<<<< SEARCH\nnonexistent\n=======\nx\n>>>>>>> REPLACE", "usage": {"total_tokens": 10}, "finish_reason": "stop"}
                return {"text": "<<<<<<< SEARCH\ndef add(a, b):\n    return a - b\n=======\ndef add(a, b):\n    return a + b\n>>>>>>> REPLACE", "usage": {"total_tokens": 30}, "finish_reason": "stop"}

            with patch.object(swarm, "call_llm", side_effect=fake_llm):
                st = swarm.execute_run(repo, "fix bug in mod.py", strict=True)
            self.assertEqual(st["status"], "PASS")
            self.assertIn("a + b", (repo / "mod.py").read_text(encoding="utf-8"))
            self.assertIn("planner", calls)
            self.assertTrue((repo / ".swarm" / "journal.jsonl").is_file())

    def test_api_url_https_and_redirect_blocked(self):
        with patch.dict(os.environ, {"SWARM_API_URL": "http://example.com/v1"}, clear=False):
            with self.assertRaises(ValueError):
                router._default_api_url()
        with patch.dict(os.environ, {"SWARM_API_URL": "http://127.0.0.1:8080/v1"}, clear=False):
            self.assertEqual(router._default_api_url(), "http://127.0.0.1:8080/v1/chat/completions")
        with patch.dict(os.environ, {"SWARM_API_URL": "https://api.openai.com/v1"}, clear=False):
            self.assertEqual(router._default_api_url(), "https://api.openai.com/v1/chat/completions")

        import urllib.error, urllib.request
        handler = router._NoRedirectHandler()
        req = urllib.request.Request("https://api.example.com/v1/chat/completions")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/")

    def test_checkpoint_run_id_and_path_containment(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for bad_id in ("../escape", "bad id", "", "a/b", "x" * 65):
                with self.assertRaises(ValueError):
                    checkpoint.create_checkpoint(repo, bad_id, [])
            with self.assertRaises(PermissionError):
                checkpoint._safe_child(repo, "../outside.txt")
            with self.assertRaises(PermissionError):
                checkpoint._safe_child(repo, str((repo / "abs.txt").resolve()))

    def test_verify_env_scrub_metachar_and_blocked_whitespace(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "secret-val",
            "MY_AUTH_TOKEN": "tok-val",
            "DB_PASSWORD": "pw",
            "APP_SECRET": "sec",
            "SAFE_VAR": "keep",
        }, clear=False):
            scrubbed = verify._scrub_env()
            for k in ("OPENAI_API_KEY", "MY_AUTH_TOKEN", "DB_PASSWORD", "APP_SECRET"):
                self.assertNotIn(k, scrubbed)
            self.assertEqual(scrubbed.get("SAFE_VAR"), "keep")

        for bad_tok in ("a&b", "a|b", "a>b", "a<b", "a^b", "%COMSPEC%", "!VAR!"):
            with self.assertRaises(ValueError):
                verify._win_resolve_cmd(["echo", bad_tok])

        self.assertEqual(verify.check_blocked("BLOCKED:   \n"), "unspecified")
        self.assertEqual(verify.check_blocked("BLOCKED: missing symbol foo"), "missing symbol foo")

    def test_sensitive_path_filter_and_redaction(self):
        for name in (".env", ".env.local", "server.key", "nhub_key.txt", "cert.pem", "id_rsa", "id_ed25519", "credentials.json", "secrets.yaml", ".npmrc"):
            self.assertTrue(swarm._is_sensitive_path(name), f"should block {name}")
        self.assertFalse(swarm._is_sensitive_path(".env.example"))
        self.assertFalse(swarm._is_sensitive_path("src/app.py"))

        redacted = swarm._redact("key sk-1234567890abcdefghij and Bearer my.secret.token")
        self.assertNotIn("sk-1234567890abcdefghij", redacted)
        self.assertNotIn("my.secret.token", redacted)
        self.assertEqual(redacted.count("[REDACTED]"), 2)

    def test_resume_ignores_state_verify_cmd(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            sw = repo / ".swarm"
            sw.mkdir()
            (sw / "state.json").write_text(json.dumps({
                "run_id": "abc12345",
                "task": "fix mod.py",
                "verify_cmd": "echo SHOULD_NOT_RUN",
                "plan": [],
            }), encoding="utf-8")

            seen = {}

            def fake_exec(r, t, **kw):
                seen.update(kw)
                return {"run_id": "abc12345", "status": "PASS", "total_tokens": 0}

            with patch.object(swarm, "execute_run", side_effect=fake_exec):
                rc = swarm.main(["resume", "--repo", str(repo)])
            self.assertEqual(rc, 0)
            self.assertIsNone(seen.get("verify_cmd"))

    def test_verify_block_placeholder_guard(self):
        self.assertIsNotNone(verify.check_placeholder("# ... existing code"))
        self.assertIsNotNone(verify.check_placeholder("/* unchanged code */"))
        self.assertIsNotNone(verify.check_placeholder("TODO: implement"))
        self.assertIsNone(verify.check_placeholder("return a + b"))

    def test_patcher_rejects_sibling_prefix_escape(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo = base / "repo"
            sibling = base / "repo2"
            repo.mkdir()
            sibling.mkdir()
            (sibling / "secret.py").write_text("x = 1\n", encoding="utf-8")
            with self.assertRaises(PermissionError):
                patcher.safe_resolve(repo, "../repo2/secret.py", {"../repo2/secret.py"})


if __name__ == "__main__":
    unittest.main()
