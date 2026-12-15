"""Runs the registered /agy handler against a fake Hermes context and a fake agy executable.
No Hermes install is needed. The fake agy is a real script, so the subprocess path is exercised."""
import asyncio
import os
import stat
import tempfile
import unittest
from types import SimpleNamespace

from _load import agy

FAKE_AGY = """#!/bin/sh
printf '%s\n' '{"event":"init","conversation_id":"c1","init":{}}'
printf '%s\n' '{"event":"step_update","step_update":{"step_type":"tool","state":"ACTIVE","tool_name":"read_file"}}'
printf '%s\n' '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"Hello @everyone"}}'
printf '%s\n' '{"event":"result","result":{"status":"SUCCESS","response":"Hello @everyone\\n    indented"}}'
"""


class FakeHandle:
    def __init__(self, text, log):
        self.text = text
        self.log = log

    async def aedit(self, text):
        self.log.append(("edit", text))
        return {"ok": True}


class FakeCtx:
    def __init__(self, config):
        self.config = config
        self.commands = {}
        self.posts = []

    def get_config(self, key, default=None):
        return self.config.get(key, default)

    def register_command(self, name, handler, **kw):
        self.commands[name] = (handler, kw)

    async def apost_message(self, text):
        self.posts.append(("post", text))
        return FakeHandle(text, self.posts)

    def session_cwd(self):
        return tempfile.gettempdir()


def discord_source(user_id="111"):
    return SimpleNamespace(platform=SimpleNamespace(value="discord"), user_id=user_id, is_bot=False)


class HandlerFlowTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, "agy")
        with open(path, "w") as fh:
            fh.write(FAKE_AGY)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.fake_agy = path

    def _register(self, **overrides):
        config = {"binary": self.fake_agy, "allowed_user_ids": ["111"], "progress_interval_seconds": 0.5}
        config.update(overrides)
        ctx = FakeCtx(config)
        agy.register(ctx)
        handler, kw = ctx.commands["agy"]
        return ctx, handler, kw

    def test_command_is_registered_with_args_hint(self):
        _, _, kw = self._register()
        self.assertEqual(kw["args_hint"], "<prompt>")
        self.assertIsNone(kw.get("busy_policy"))

    def test_authorised_run_posts_progress_then_sanitised_response(self):
        ctx, handler, _ = self._register()
        result = asyncio.run(handler("say hi", source=discord_source()))
        self.assertIsNone(result)  # plugin posts its own messages
        texts = [t for _, t in ctx.posts]
        self.assertTrue(texts[0].startswith("**Antigravity is working**"))
        self.assertIn("Reading a file", " ".join(texts))
        final_parts = [t for t in texts[1:] if "Hello" in t]
        self.assertTrue(final_parts)
        self.assertNotIn("@everyone", final_parts[-1])
        self.assertIn("    indented", final_parts[-1])  # indentation preserved in the final message

    def test_unauthorised_user_gets_no_reply_and_agy_is_not_run(self):
        ctx, handler, _ = self._register()
        result = asyncio.run(handler("say hi", source=discord_source("999")))
        self.assertIsNone(result)
        self.assertEqual(ctx.posts, [])

    def test_empty_allowlist_fails_closed(self):
        ctx, handler, _ = self._register(allowed_user_ids=[])
        asyncio.run(handler("say hi", source=discord_source()))
        self.assertEqual(ctx.posts, [])

    def test_bad_prompt_returns_usage_text(self):
        _, handler, _ = self._register()
        self.assertEqual(asyncio.run(handler("   ", source=discord_source())), "Usage: /agy <prompt>")

    def test_missing_binary_returns_message(self):
        _, handler, _ = self._register(binary="/nonexistent/agy-xyz")
        result = asyncio.run(handler("hi", source=discord_source()))
        self.assertIsNone(result)
        self.assertEqual(agy.active_runs(), 0)


if __name__ == "__main__":
    unittest.main()
