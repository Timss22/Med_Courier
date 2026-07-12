"""End-to-end test of the /dispatch/* endpoints: HTTP button press -> JobBoard.

Unlike test_server.py (which launches real bash subprocesses and is Linux-only),
this touches no subprocess -- it starts the HTTP server with a stub command table
and checks a POST lands on the shared job-board file. Runs on Windows and Linux.
"""
import json
import os
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import server
from hospital.jobs import DEFAULT_BOARD_PATH, JobBoard


def post(url):
    return urlopen(Request(url, data=b"", method="POST"))


class DispatchEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server(
            port=0, log_path=os.devnull,
            command_for=lambda n: None)      # never launches a subprocess
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        try:
            os.unlink(DEFAULT_BOARD_PATH)
        except OSError:
            pass

    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def test_job_press_reaches_the_board(self):
        consumer = JobBoard()                       # the running dispatcher
        r = post(self.base() + "/dispatch/job/2")
        self.assertEqual(r.status, 200)
        self.assertEqual(json.loads(r.read().decode()), {"posted": "2"})
        cmd = consumer.poll(("job",))
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd["value"], "2")

    def test_confirm_press_reaches_the_board(self):
        consumer = JobBoard()
        r = post(self.base() + "/dispatch/confirm")
        self.assertEqual(r.status, 200)
        self.assertIsNotNone(consumer.poll(("confirm",)))

    def test_unknown_job_rejected_400(self):
        with self.assertRaises(HTTPError) as ctx:
            post(self.base() + "/dispatch/job/99")
        self.assertEqual(ctx.exception.code, 400)

    def test_charge_job_accepted(self):
        consumer = JobBoard()
        post(self.base() + "/dispatch/job/charge")
        cmd = consumer.poll(("job",))
        self.assertEqual(cmd["value"], "charge")


if __name__ == "__main__":
    unittest.main()
