import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from local_ai_tune.arena import cli_args, matrix, rank, request
from local_ai_tune.cases import CASES
from local_ai_tune.download import fetch


class Arena(unittest.TestCase):
    def test_pairs(self):
        pairs = [
            (b, k)
            for b, k, _ in matrix(
                ["current", "9b", "mtp", "caldera"], ["llama", "strata", "caldera"]
            )
        ]
        self.assertEqual(
            pairs,
            [
                ("llama", "current"),
                ("llama", "9b"),
                ("llama", "mtp"),
                ("strata", "mtp"),
                ("caldera", "caldera"),
            ],
        )

    def test_ranking(self):
        a = {"passed": 11, "total": 11, "tps": 35, "ttft_ms": 100}
        b = {"passed": 4, "total": 11, "tps": 70, "ttft_ms": 90}
        self.assertIs(rank([a, b, {"error": "unavailable"}], 0.65)[0], a)
        self.assertIs(rank([a, b], 0)[0], b)
        self.assertFalse(rank([], 1))

    def test_stream(self):
        stream = (
            b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n'
            + b'data: {"choices":[{"delta":{"content":"x"}}]}\n' * 2
            + b'data: {"choices":[],"usage":{"completion_tokens":51}}\ndata: [DONE]\n'
        )
        with (
            patch("local_ai_tune.arena.api", return_value=BytesIO(stream)),
            patch(
                "time.perf_counter", side_effect=[0, 0.01, 0.1, 0.1, 1.1, 1.1, 1.2, 1.2]
            ),
        ):
            r = request(1, "m", "p", stream=True)
            self.assertEqual(r["tps"], 50)
            self.assertEqual(r["ttft_ms"], 100)

    def test_no_fake_speed(self):
        with patch("local_ai_tune.arena.api", return_value=BytesIO(b"data: [DONE]\n")):
            with self.assertRaises(ValueError):
                request(1, "m", "p", stream=True)

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            f = d / "model"
            f.write_bytes(b"ok")
            item = {
                "file": "model",
                "size": 2,
                "sha": hashlib.sha256(b"ok").hexdigest(),
            }
            fetch(item, d)
            f.write_bytes(b"no")
            with self.assertRaises(ValueError):
                fetch(item, d)

    def test_check_keys(self):
        answers = [
            '["Bea","Eli","Ava","Mia"]',
            "3",
            "[8 9 3]",
            "376",
            "EABDC",
            '{"ids":["C","F"]}',
            "items if items is not None else []",
            '{"replicas":9,"status":"rejected"}',
            "2024-02-29 00:25 UTC",
            "482",
        ]
        for (_, _, check), value in zip(CASES, answers, strict=True):
            self.assertTrue(check(value))

    def test_local(self):
        for b in ("llama", "caldera", "strata"):
            cmd = cli_args(b, Path("m"), 12345, 8192)
            self.assertTrue("127.0.0.1" in cmd or "local" in cmd)
