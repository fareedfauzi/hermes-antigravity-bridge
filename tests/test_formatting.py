import unittest

from _load import agy


class FormattingTests(unittest.TestCase):
    def test_everyone_and_here_are_neutralised(self):
        out = agy.sanitize_mentions("ping @everyone and @here now")
        self.assertNotIn("@everyone", out)
        self.assertNotIn("@here", out)
        self.assertIn("everyone", out)

    def test_user_and_role_mentions_are_neutralised(self):
        out = agy.sanitize_mentions("<@123> <@!456> <@&789>")
        self.assertNotIn("<@123>", out)
        self.assertNotIn("<@!456>", out)
        self.assertNotIn("<@&789>", out)

    def test_plain_text_is_unchanged(self):
        self.assertEqual(agy.sanitize_mentions("hello `code` **bold**"), "hello `code` **bold**")

    def test_progress_shows_last_entries_and_truncates(self):
        labels = [f"step {i}" for i in range(30)]
        text = agy.render_progress(labels, 3.2)
        self.assertIn("step 29", text)
        self.assertNotIn("step 0\n", text)
        self.assertIn("18 earlier steps", text)
        self.assertLessEqual(len(text), agy.PROGRESS_CHAR_BUDGET)

    def test_progress_done_header(self):
        self.assertTrue(agy.render_progress(["Reading a file"], 2.0, done=True).startswith("**Antigravity finished**"))

    def test_progress_sanitises_mentions(self):
        self.assertNotIn("@everyone", agy.render_progress(["@everyone"], 1.0))

    def test_parts_have_headers_and_footer_on_last_only(self):
        text = "\n\n".join(["para %d " % i + "w" * 300 for i in range(20)])
        parts = agy.format_parts(text, footer="-# footer")
        self.assertGreater(len(parts), 1)
        self.assertTrue(parts[0].startswith("**Part 1/%d**" % len(parts)))
        self.assertTrue(parts[-1].endswith("-# footer"))
        for p in parts[:-1]:
            self.assertNotIn("-# footer", p)
        for p in parts:
            self.assertLess(len(p), 2000)

    def test_single_part_has_no_header(self):
        parts = agy.format_parts("short answer", footer="-# f")
        self.assertEqual(parts, ["short answer\n-# f"])

    def test_empty_response_placeholder(self):
        self.assertEqual(agy.format_parts("   ")[0], "_(empty response)_")

    def test_format_parts_sanitises_mentions(self):
        self.assertNotIn("@everyone", agy.format_parts("hi @everyone")[0])

    def test_discord_instructions_are_appended_to_prompt_only_in_argv(self):
        cfg = agy.resolve_settings(lambda k, d: d)
        argv = agy.build_argv("/bin/agy", "question" + agy.DISCORD_FORMAT_INSTRUCTIONS, cfg)
        prompt_arg = [a for a in argv if a.startswith("--prompt=")][0]
        self.assertIn("Discord", prompt_arg)
        self.assertTrue(prompt_arg.startswith("--prompt=question"))


if __name__ == "__main__":
    unittest.main()
