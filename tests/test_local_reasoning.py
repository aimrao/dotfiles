"""Run with python3 -m unittest discover -s tests from the dotfiles checkout."""
from pathlib import Path
import runpy
import unittest

route = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/claude-local"))["needs_thinking"]


class Routing(unittest.TestCase):
    def test_simple_with_claude_metadata(self):
        self.assertFalse(route([
            {"role": "user", "content": [
                {"type": "text", "text": "<system-reminder>context</system-reminder>"},
                {"type": "text", "text": "Reply with exactly: OK"},
            ]},
            {"role": "system", "content": []},
        ]))

    def test_reasoning_is_default(self):
        for text in ("Explain a race condition", "2+3?", "Hello, debug this", "Fix spelling: x\nThen calculate taxes"):
            self.assertTrue(route([{"role": "user", "content": text}]))
        self.assertTrue(route([{"role": "user", "content": [{"type": "tool_result"}]}]))

    def test_each_turn_is_independent(self):
        turns = [{"role": "user", "content": "debug this"}]
        self.assertTrue(route(turns))
        turns.append({"role": "user", "content": "Thanks!"})
        self.assertFalse(route(turns))
        turns.append({"role": "user", "content": "Evaluate the proposed patch"})
        self.assertTrue(route(turns))
