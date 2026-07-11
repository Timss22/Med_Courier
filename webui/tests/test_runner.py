import os, sys, time, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from runner import Runner

# Fake experiment: prints RUNNING, brakes cleanly on SIGINT, else runs 30s.
FAKE = ["bash", "-c", "trap 'echo STOPPED; exit 0' INT; echo RUNNING; sleep 30"]


def cmd_for(name):
    return FAKE if name in ("line", "avoid", "servo_rgb", "tcp") else None


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.log = tempfile.NamedTemporaryFile(delete=False).name
        self.r = Runner(cmd_for, self.log)

    def tearDown(self):
        self.r.stop(); time.sleep(0.3)

    def test_unknown_name_rejected(self):
        ok, err = self.r.start("nope")
        self.assertFalse(ok); self.assertIn("unknown", err)

    def test_start_sets_running_and_logs(self):
        ok, err = self.r.start("line")
        self.assertTrue(ok, err)
        time.sleep(0.4)
        st = self.r.status()
        self.assertEqual(st["running"], "line")
        self.assertIn("RUNNING", st["output"])

    def test_second_start_is_busy(self):
        self.assertTrue(self.r.start("line")[0])
        time.sleep(0.2)
        ok, err = self.r.start("avoid")
        self.assertFalse(ok); self.assertEqual(err, "busy")

    def test_stop_returns_to_idle(self):
        self.r.start("line"); time.sleep(0.3)
        self.r.stop(); time.sleep(0.6)
        self.assertIsNone(self.r.status()["running"])


if __name__ == "__main__":
    unittest.main()
