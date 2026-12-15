import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace

from _load import agy


class FakePlatform:
    def __init__(self, value):
        self.value = value


def src(platform="discord", user_id="111", is_bot=False):
    return SimpleNamespace(platform=FakePlatform(platform), user_id=user_id, is_bot=is_bot)


class AccessControlTests(unittest.TestCase):
    ALLOW = ["111"]

    def test_allowed_discord_user_passes(self):
        self.assertEqual(agy.is_authorized(src(), self.ALLOW), (True, "ok"))

    def test_fail_closed_when_source_missing(self):
        self.assertFalse(agy.is_authorized(None, self.ALLOW)[0])

    def test_fail_closed_when_allowlist_empty(self):
        ok, reason = agy.is_authorized(src(), [])
        self.assertFalse(ok)
        self.assertEqual(reason, "allowlist is empty")

    def test_non_discord_platform_denied(self):
        self.assertFalse(agy.is_authorized(src(platform="telegram"), self.ALLOW)[0])

    def test_plain_string_platform_accepted(self):
        self.assertTrue(agy.is_authorized(SimpleNamespace(platform="Discord", user_id="111", is_bot=False),
                                          self.ALLOW)[0])

    def test_bot_and_webhook_authors_denied(self):
        ok, reason = agy.is_authorized(src(is_bot=True), self.ALLOW)
        self.assertFalse(ok)
        self.assertEqual(reason, "bot or webhook author")

    def test_missing_user_id_denied(self):
        self.assertFalse(agy.is_authorized(src(user_id=None), self.ALLOW)[0])
        self.assertFalse(agy.is_authorized(src(user_id=" "), self.ALLOW)[0])

    def test_user_not_in_allowlist_denied(self):
        self.assertFalse(agy.is_authorized(src(user_id="999"), self.ALLOW)[0])

    def test_user_id_numeric_type_matches_string_allowlist(self):
        self.assertTrue(agy.is_authorized(src(user_id=111), self.ALLOW)[0])

    def test_validate_prompt(self):
        self.assertEqual(agy.validate_prompt("  hi  "), "hi")
        for bad in [None, "", "   "]:
            with self.assertRaises(agy.PromptError):
                agy.validate_prompt(bad)
        with self.assertRaises(agy.PromptError):
            agy.validate_prompt("a\x00b")
        with self.assertRaises(agy.PromptError):
            agy.validate_prompt("x" * 11, max_chars=10)

    def test_settings_defaults_are_safe(self):
        cfg = agy.resolve_settings(lambda k, d: d)
        self.assertFalse(cfg["skip_permissions"])
        self.assertEqual(cfg["allowed_user_ids"], [])
        self.assertEqual(cfg["timeout_seconds"], 135)
        self.assertEqual(cfg["cli_print_timeout_seconds"], 120)

    def test_settings_bad_values_fall_back(self):
        raw = {"max_concurrent": "nope", "skip_permissions": "yes", "allowed_user_ids": [" 42 ", ""]}
        cfg = agy.resolve_settings(lambda k, d: raw.get(k, d))
        self.assertEqual(cfg["max_concurrent"], 2)
        self.assertFalse(cfg["skip_permissions"])
        self.assertEqual(cfg["allowed_user_ids"], ["42"])

    def test_skip_permissions_only_when_true(self):
        cfg = agy.resolve_settings(lambda k, d: True if k == "skip_permissions" else d)
        self.assertIn("--dangerously-skip-permissions", agy.build_argv("agy", "p", cfg))
        default = agy.resolve_settings(lambda k, d: d)
        self.assertNotIn("--dangerously-skip-permissions", agy.build_argv("agy", "p", default))

    def test_child_env_is_allowlisted(self):
        env = agy.build_env({"PATH": "/bin", "HOME": "/h", "DISCORD_BOT_TOKEN": "x", "OPENAI_API_KEY": "y"})
        self.assertEqual(env, {"PATH": "/bin", "HOME": "/h"})

    def test_argv_is_exec_style_and_prompt_is_one_argument(self):
        cfg = agy.resolve_settings(lambda k, d: d)
        argv = agy.build_argv("/bin/agy", "; rm -rf / $(id)", cfg)
        self.assertIn("--prompt=; rm -rf / $(id)", argv)
        self.assertIn("--disable-slash-commands", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")

    def test_concurrency_limit(self):
        self.assertTrue(agy.try_acquire(2))
        self.assertTrue(agy.try_acquire(2))
        self.assertFalse(agy.try_acquire(2))
        agy.release()
        self.assertTrue(agy.try_acquire(2))
        agy.release()
        agy.release()
        self.assertEqual(agy.active_runs(), 0)

    def test_resolve_binary(self):
        self.assertEqual(agy.resolve_binary("/opt/agy"), "/opt/agy")
        self.assertEqual(agy.resolve_binary("auto", which=lambda n: "/usr/bin/" + n), "/usr/bin/agy")
        self.assertIsNone(agy.resolve_binary("auto", which=lambda n: None))


class FakeProc:
    def __init__(self, lines, returncode=0, stderr=b""):
        self._lines = list(lines)
        self.returncode = None
        self._rc = returncode
        self.stdout = self
        self.stderr = None
        self._stderr = stderr
        self.killed = False

    async def readline(self):
        return self._lines.pop(0) if self._lines else b""

    async def wait(self):
        self.returncode = self._rc
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class RunnerTests(unittest.TestCase):
    def _run(self, proc, timeout=5, on_event=None):
        async def fake_exec(*argv, **kw):
            self.argv = argv
            self.kw = kw
            return proc

        orig = agy.asyncio.create_subprocess_exec
        agy.asyncio.create_subprocess_exec = fake_exec
        try:
            return asyncio.run(agy.run_agy(["agy", "--prompt=hi"], cwd=tempfile.gettempdir(), env={"PATH": "/bin"},
                                           timeout_seconds=timeout, on_event=on_event))
        finally:
            agy.asyncio.create_subprocess_exec = orig

    def test_success_path_and_events(self):
        lines = [
            b'{"event":"init","conversation_id":"c","init":{}}\n',
            b'{"event":"step_update","step_update":{"step_type":"tool","state":"ACTIVE","tool_name":"grep_search"}}\n',
            b'{"event":"result","result":{"status":"SUCCESS","response":"done"}}\n',
        ]
        seen = []
        state = self._run(FakeProc(lines), on_event=lambda s, changed: seen.append(changed))
        self.assertEqual(state.final_text, "done")
        self.assertEqual(state.activity, ["Searching code"])
        self.assertEqual(seen, [False, True, True])
        self.assertIsNone(self.kw.get("shell"))  # never a shell

    def test_nonzero_exit_is_reported(self):
        state = self._run(FakeProc([b'{"event":"result","result":{"status":"SUCCESS","response":"x"}}\n'], returncode=3))
        self.assertIn("code 3", state.error)

    def test_missing_result_is_reported(self):
        state = self._run(FakeProc([b'{"event":"init","init":{}}\n']))
        self.assertIn("without a result", state.error)

    def test_timeout_kills_child(self):
        proc = FakeProc([])

        async def slow_readline():
            await asyncio.sleep(10)
            return b""

        proc.readline = slow_readline
        with self.assertRaises(asyncio.TimeoutError):
            self._run(proc, timeout=0.2)
        self.assertTrue(proc.killed)


if __name__ == "__main__":
    unittest.main()
