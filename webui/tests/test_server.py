import os, sys, time, json, tempfile, threading, unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server

FAKE = ["bash", "-c", "trap 'echo STOPPED; exit 0' INT; echo RUNNING; sleep 30"]


def post(url):
    return urlopen(Request(url, data=b"", method="POST"))


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        log = tempfile.NamedTemporaryFile(delete=False).name
        cls.httpd = server.make_server(
            port=0, log_path=log,
            command_for=lambda n: FAKE if n in server.EXPERIMENTS else None)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        try:
            post("http://127.0.0.1:%d/stop" % cls.port)
        except Exception:
            pass
        cls.httpd.shutdown()

    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def test_index_served(self):
        body = urlopen(self.base() + "/").read().decode()
        self.assertIn("<html", body.lower())
        self.assertIn("STOP", body)

    def test_run_then_status_then_stop(self):
        r = post(self.base() + "/run/line")
        self.assertEqual(r.status, 200)
        time.sleep(0.4)
        st = json.loads(urlopen(self.base() + "/status").read().decode())
        self.assertEqual(st["running"], "line")
        post(self.base() + "/stop"); time.sleep(0.6)
        st = json.loads(urlopen(self.base() + "/status").read().decode())
        self.assertIsNone(st["running"])

    def test_busy_returns_409(self):
        post(self.base() + "/run/line"); time.sleep(0.3)
        with self.assertRaises(HTTPError) as ctx:
            post(self.base() + "/run/avoid")
        self.assertEqual(ctx.exception.code, 409)
        post(self.base() + "/stop"); time.sleep(0.5)

    def test_unknown_experiment_404(self):
        with self.assertRaises(HTTPError) as ctx:
            post(self.base() + "/run/bogus")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
