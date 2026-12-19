"""pair_tv.py --code checks that the waiting pairing run is still there, without signalling it.

On Windows, signal 0 is CTRL_C_EVENT, so os.kill(pid, 0) sends a console Ctrl+C event instead of
checking, and it returned normally for a run that had already ended.
"""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import pair_tv


class PairRunAliveTests(unittest.TestCase):
    def test_this_process_is_alive(self):
        self.assertTrue(pair_tv._alive(os.getpid()))

    def test_a_finished_run_is_not_alive(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertFalse(pair_tv._alive(p.pid))

    def test_a_running_run_is_alive_and_left_running(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertTrue(pair_tv._alive(p.pid))
            self.assertIsNone(p.poll())   # the check did not stop it
        finally:
            p.kill()
            p.wait()

    def test_no_pid_is_not_alive(self):
        for pid in (0, -1, None):
            self.assertFalse(pair_tv._alive(pid))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_windows_never_calls_os_kill(self):
        with patch.object(pair_tv.os, "kill") as kill:
            pair_tv._alive(os.getpid())
            kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
