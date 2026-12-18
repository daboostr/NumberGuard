import json
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from numberguard.app import DashboardHandler
from src.seed import create_database
from src.simulation.service import StreamService


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        database = Path(self.directory.name) / "demo.sqlite3"
        create_database(database)
        self.stream = StreamService(database)
        handler = type("TestDashboardHandler", (DashboardHandler,), {"stream": self.stream})
        self.server = HTTPServer(("127.0.0.1", 0), handler)
        self.server.timeout = 3
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.server_close()
        self.stream.close()
        self.directory.cleanup()

    def request(self, path, *, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(self.base + path, data=data,
                          headers={"Content-Type": "application/json"} if data else {})
        outcome = {}

        def send():
            try:
                response = urlopen(request, timeout=3)
            except HTTPError as error:
                response = error
            outcome["response"] = response
            outcome["body"] = response.read().decode("utf-8")

        client = threading.Thread(target=send)
        client.start()
        self.server.handle_request()
        client.join(timeout=3)
        self.assertIn("response", outcome, "HTTP client did not receive a response")
        response = outcome["response"]
        return response.status, outcome["body"], response.headers

    def test_dashboard_and_state_are_explicitly_synthetic(self):
        status, page, headers = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("DEMO · SIMULATED DATA", page)
        self.assertIn("Risk is derived by explicit correlation rules", page)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

        status, body, _ = self.request("/api/state")
        self.assertEqual(status, 200, body)
        idle = json.loads(body)
        self.assertIn("status", idle)
        self.assertIn("events", idle)
        self.assertIn("numbers", idle)
        status, body, _ = self.request("/api/start", payload={"duration_seconds": 60})
        self.assertEqual(status, 200, body)
        state = json.loads(body)
        self.assertTrue(state["numbers"])
        required = {
            "phone", "masked_identity", "state", "risk", "reason", "evidence",
            "synthetic", "carrier", "opted_in", "device_type", "last_device_change",
            "last_carrier_change", "previous_carrier", "masked_device_id",
        }
        for number in state["numbers"]:
            self.assertTrue(required.issubset(number))
            self.assertIs(number["synthetic"], True)
            self.assertIn("555", number["phone"])

    def test_start_stop_and_invalid_duration(self):
        status, body, _ = self.request("/api/start", payload={"duration_seconds": 60})
        self.assertEqual(status, 200, body)
        self.assertIn("status", json.loads(body))
        status, body, _ = self.request("/api/start", payload={"duration_seconds": 60})
        self.assertEqual(status, 409)
        self.assertIn("already running", json.loads(body)["error"])
        status, body, _ = self.request("/api/stop", payload={})
        self.assertEqual(status, 200)
        stopped = json.loads(body)
        self.assertIn("status", stopped)
        self.assertNotEqual(stopped["status"]["state"], "running")

        status, body, _ = self.request("/api/start", payload={"duration_seconds": 59})
        self.assertEqual(status, 400)
        self.assertIn("between 60 and 3600", json.loads(body)["error"])

    def test_remote_listener_requires_explicit_opt_in(self):
        from numberguard.app import parser

        args = parser().parse_args(["--host", "0.0.0.0"])
        self.assertFalse(args.allow_remote)
        args = parser().parse_args(["--host", "0.0.0.0", "--allow-remote"])
        self.assertTrue(args.allow_remote)


if __name__ == "__main__":
    unittest.main()
