"""Check local Qwen budget policy without loading weights."""
import runpy
from pathlib import Path
import unittest

local = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/claude-local'))
apply_budget = local['apply_budget']


class Budget(unittest.TestCase):
    def test_reasoning_ceiling(self):
        for requested in [None, 8192, 4096, 2048, 512]:
            data = {'max_tokens': 8192}
            if requested:
                data['thinking'] = {'type': 'enabled', 'budget_tokens': requested}
            apply_budget(data, True)
            self.assertEqual(data['thinking']['budget_tokens'], min(4096, requested or 4096))
            self.assertEqual(data['max_tokens'], 8192)
            self.assertTrue(data['chat_template_kwargs']['enable_thinking'])

    def test_short_answer_bypasses_thinking(self):
        data = {'thinking': {'type': 'enabled', 'budget_tokens': 4096}, 'max_tokens': 64}
        apply_budget(data, False)
        self.assertNotIn('thinking', data)
        self.assertFalse(data['chat_template_kwargs']['enable_thinking'])
        self.assertEqual(data['max_tokens'], 64)

    def test_room_for_answer(self):
        data = {'max_tokens': 32000}
        apply_budget(data, True, remaining=131072 - 126511 - 1)
        self.assertEqual(data['max_tokens'], 4560)
        self.assertEqual(data['thinking']['budget_tokens'], 4096)
        apply_budget(data, True, remaining=512)
        self.assertEqual(data['thinking']['budget_tokens'], 256)
        self.assertEqual(data['max_tokens'], 512)
        data = {'max_tokens': 32000}
        apply_budget(data, True, remaining=3560)
        self.assertEqual(data['max_tokens'], 3560)
        self.assertEqual(data['thinking']['budget_tokens'], 3304)
