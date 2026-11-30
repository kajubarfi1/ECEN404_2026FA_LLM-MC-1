#!/usr/bin/env python3
"""A simulation that ends without a verdict must leave a line saying why,
and stage 4a must keep that line when it discards the run (11-17: twenty
random runs INCOMPLETE and nothing left to read)."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "Validation", "tools"))
import run_path as RP            # noqa: E402
import validate_drop as VD       # noqa: E402


class TestSimOutcome(unittest.TestCase):
    def test_finished_run_has_no_outcome_line(self):
        self.assertIsNone(RP.sim_outcome({"stdout": "xrun: ...", "exit_code": 0}, 1500))

    def test_remote_guard_names_the_timeout_and_srun_words(self):
        res = {"stdout": "", "exit_code": 124,
               "stderr": "srun: job 123 queued and waiting for resources\nsrun: error: killed"}
        why = RP.sim_outcome(res, 1500)
        self.assertIn("1500 s", why)
        self.assertIn("queued and waiting", why)

    def test_channel_timeout_is_distinguished(self):
        why = RP.sim_outcome({"stdout": "", "exit_code": -1, "timed_out": True,
                              "stderr": "command exceeded the 1530s channel timeout"}, 1500)
        self.assertIn("1530 s", why)
        self.assertIn("no exit status", why)

    def test_srun_failure_before_xrun(self):
        why = RP.sim_outcome({"stdout": "", "exit_code": 1,
                              "stderr": "srun: error: Unable to allocate resources"}, 1500)
        self.assertIn("exited 1", why)
        self.assertIn("Unable to allocate", why)


class TestKeepNotRunLogs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_logs_move_aside_and_clue_is_the_outcome_line(self):
        rd = os.path.join(self.tmp, "path_19_row_conflict_s2")
        os.makedirs(rd)
        with open(os.path.join(rd, "run_path.log"), "w") as f:
            f.write("Running: xrun ...\n  log -> x\n\n  SIM DID NOT FINISH: killed by the remote "
                    "timeout guard at 1500 s; srun stderr: srun: job 9 queued and waiting\n"
                    "path verdict : INCOMPLETE\n")
        with open(os.path.join(rd, "path_19_row_conflict_sim.log"), "w") as f:
            f.write("xrun output\n")
        keep = os.path.join(self.tmp, "not_run")
        why = VD.keep_not_run_logs(rd, keep, "path_19_row_conflict_s2")
        self.assertTrue(why.startswith("SIM DID NOT FINISH: killed by the remote timeout guard"))
        self.assertIn("log kept:", why)
        self.assertTrue(os.path.exists(os.path.join(keep, "path_19_row_conflict_s2.run_path.log")))
        self.assertTrue(os.path.exists(os.path.join(keep, "path_19_row_conflict_s2.sim.log")))
        self.assertFalse(os.path.exists(os.path.join(rd, "run_path.log")))

    def test_no_log_means_nothing_to_keep(self):
        rd = os.path.join(self.tmp, "empty_s1")
        os.makedirs(rd)
        self.assertIsNone(VD.keep_not_run_logs(rd, os.path.join(self.tmp, "not_run"), "empty_s1"))

    def test_clue_falls_back_to_last_line(self):
        self.assertEqual(VD.why_not_run("a\nb\n\n"), "b")
        self.assertEqual(VD.why_not_run(""), "run_path printed nothing")
        self.assertIn("ssh connect attempt", VD.why_not_run(
            "    ssh connect attempt 3 failed (SSHException: banner); retrying in 20s\nlater line"))


if __name__ == "__main__":
    unittest.main()
