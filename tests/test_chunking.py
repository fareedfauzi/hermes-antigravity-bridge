import unittest

from _load import agy


def fence_balanced(chunk: str) -> bool:
    return sum(1 for line in chunk.split("\n") if line.lstrip().startswith("```")) % 2 == 0


class ChunkingTests(unittest.TestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(agy.chunk_markdown("hello"), ["hello"])

    def test_empty_text_gives_no_chunks(self):
        self.assertEqual(agy.chunk_markdown(""), [])
        self.assertEqual(agy.chunk_markdown("\n\n"), [])

    def test_chunks_respect_limit(self):
        text = "\n".join("line %d %s" % (i, "y" * 80) for i in range(200))
        chunks = agy.chunk_markdown(text, limit=500)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertLessEqual(len(c), 500)

    def test_no_content_lost(self):
        lines = ["row %d" % i for i in range(300)]
        chunks = agy.chunk_markdown("\n".join(lines), limit=200)
        rejoined = "\n".join(chunks).split("\n")
        self.assertEqual([l for l in rejoined if l], lines)

    def test_indentation_is_preserved_across_splits(self):
        # Regression: Hermes base_chunking strips the remainder with lstrip(), losing indentation.
        text = "\n".join(["    indented line %d" % i for i in range(120)])
        chunks = agy.chunk_markdown(text, limit=300)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            for line in c.split("\n"):
                self.assertTrue(line.startswith("    indented line"), repr(line))

    def test_code_fence_closed_and_reopened_with_language(self):
        body = "\n".join("    value_%d = %d" % (i, i) for i in range(150))
        text = "Intro\n```python\n" + body + "\n```\nOutro"
        chunks = agy.chunk_markdown(text, limit=400)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertTrue(fence_balanced(c), c[:80])
        self.assertTrue(chunks[1].startswith("```python"))
        self.assertIn("Outro", chunks[-1])

    def test_very_long_single_line_is_hard_split(self):
        chunks = agy.chunk_markdown("x" * 5000, limit=1000)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))
        self.assertEqual("".join(chunks), "x" * 5000)

    def test_crlf_normalised(self):
        self.assertEqual(agy.chunk_markdown("a\r\nb"), ["a\nb"])

    def test_limit_too_small_rejected(self):
        with self.assertRaises(ValueError):
            agy.chunk_markdown("abc", limit=10)


if __name__ == "__main__":
    unittest.main()
