import json
import unittest

from _load import agy


def ev(**kw):
    return json.dumps(kw)


class StreamParserTests(unittest.TestCase):
    def test_init_sets_conversation_id(self):
        p = agy.StreamParser()
        p.feed_line(json.dumps({"event": "init", "conversation_id": "c1", "init": {"cwd": "/x"}}))
        self.assertEqual(p.state.conversation_id, "c1")

    def test_text_deltas_accumulate(self):
        p = agy.StreamParser()
        for d in ["Hel", "lo", "\n"]:
            p.feed_line(json.dumps({"event": "step_update", "step_update": {
                "step_index": 1, "state": "ACTIVE", "step_type": "agent_response", "text_delta": d}}))
        self.assertEqual(p.state.final_text, "Hello\n")

    def test_tool_step_produces_activity_once(self):
        p = agy.StreamParser()
        line = json.dumps({"event": "step_update", "step_update": {
            "step_index": 2, "state": "ACTIVE", "step_type": "tool", "tool_name": "read_file"}})
        self.assertTrue(p.feed_line(line))
        self.assertFalse(p.feed_line(line))  # duplicate label not added again
        done = json.dumps({"event": "step_update", "step_update": {
            "step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "read_file"}})
        self.assertFalse(p.feed_line(done))
        self.assertEqual(p.state.activity, ["Reading a file"])

    def test_result_success_uses_response(self):
        p = agy.StreamParser()
        p.feed_line(json.dumps({"event": "step_update", "step_update": {
            "step_type": "agent_response", "text_delta": "partial"}}))
        p.feed_line(json.dumps({"event": "result", "result": {
            "status": "SUCCESS", "response": "final answer\n", "conversation_id": "c9"}}))
        self.assertTrue(p.state.finished)
        self.assertEqual(p.state.error, "")
        self.assertEqual(p.state.final_text, "final answer\n")
        self.assertEqual(p.state.conversation_id, "c9")

    def test_non_success_status_is_error(self):
        p = agy.StreamParser()
        p.feed_line(json.dumps({"event": "result", "result": {"status": "FAILED", "response": ""}}))
        self.assertIn("FAILED", p.state.error)

    def test_malformed_and_unknown_lines_are_ignored(self):
        p = agy.StreamParser()
        for line in ["", "not json", "[1,2]", json.dumps({"event": "mystery"})]:
            p.feed_line(line)
        self.assertEqual(p.state.ignored_lines, 3)  # empty line is skipped, not counted
        self.assertFalse(p.state.finished)

    def test_bytes_input_is_decoded(self):
        p = agy.StreamParser()
        p.feed_line(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "ok"}}).encode())
        self.assertEqual(p.state.final_text, "ok")

    def test_tool_label_sanitises_unknown_names(self):
        self.assertEqual(agy.tool_label("weird;rm -rf"), "Using tool: weirdrmrf")
        self.assertEqual(agy.tool_label(""), "Using a tool")
        self.assertEqual(agy.tool_label("run_command"), "Running a command")


if __name__ == "__main__":
    unittest.main()
