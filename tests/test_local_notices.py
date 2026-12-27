"""Check the launcher with a fake Claude process, including byte-for-byte diagnostics."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parents[1] / 'scripts/claude-local'
NOTICE = b'[claude-code:unrecognized_model] {"model":"Qwen3.6-35B-A3B-Q4_K_M","query_source":"sdk"}\n'
OTHER = (NOTICE.replace(b'Qwen3.6', b'Other') + b'[claude-code:unrecognized_model] bad json\n'
         + b'ordinary failure: Qwen3.6-35B-A3B-Q4_K_M\n\xff')


class Diagnostics(unittest.TestCase):
    def invoke(self, args, keep=False):
        with tempfile.TemporaryDirectory() as tmp:
            mock = Path(tmp) / 'claude'
            mock.write_text('#!/usr/bin/env python3\nimport sys\n'
                            f'sys.stderr.buffer.write({NOTICE+OTHER!r})\n'
                            'print("stdout intact")\nsys.exit(17)\n')
            mock.chmod(0o700)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ['PATH'],
                       QWEN_DIAGNOSTICS='1' if keep else '0')
            result = subprocess.run([LAUNCHER, *args], env=env, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 17)
            self.assertEqual(result.stdout, b'stdout intact\n')
            return result.stderr

    def test_only_matching_notice_is_filtered(self):
        for flag in ('-p', '--print'):
            self.assertEqual(self.invoke([flag]), OTHER)

    def test_session_and_diagnostic_passthrough(self):
        self.assertEqual(self.invoke([]), NOTICE + OTHER)
        self.assertEqual(self.invoke(['--', '-p']), NOTICE + OTHER)
        self.assertEqual(self.invoke(['-p'], keep=True), NOTICE + OTHER)
