import base64
import http.client
import importlib.util
import json
import signal
import threading
import time
import unittest
from types import SimpleNamespace

from tests.test_cloud_outbox import FakeTable

try:
    HAS_CLOUD = importlib.util.find_spec("azure.data.tables") is not None
except ModuleNotFoundError:
    HAS_CLOUD = False

if HAS_CLOUD:
    from numberguard.cloud_app import BoundedHTTPServer, CloudDashboard, CloudHandler, _OID, _TID, platform_hostname, run_server
    from numberguard.cloud_stream import Scheduler, TableStream

TENANT = "22222222-2222-4222-8222-222222222222"
USER = "33333333-3333-4333-8333-333333333333"
HOST = "numberguard-test.azurewebsites.net"


def principal(oid=USER, tid=TENANT, auth_type="aad"):
    value = {"auth_typ": auth_type, "claims": [{"typ": _OID, "val": oid}, {"typ": _TID, "val": tid}]}
    return base64.b64encode(json.dumps(value).encode()).decode()


@unittest.skipUnless(HAS_CLOUD, "install deploy/requirements-cloud.txt")
class CloudAppTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000000
        self.stream = TableStream(FakeTable(), clock=lambda: self.now)
        self.stream.initialize()
        self.scheduler = SimpleNamespace(errors=[])
        handler = type("TestHandler", (CloudHandler,), {
            "dashboard": CloudDashboard(self.stream, self.scheduler), "tenant_id": TENANT,
            "operator_ids": frozenset((USER,)), "hostname": HOST})
        self.server = BoundedHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        all_headers = {"Host": HOST, "X-MS-CLIENT-PRINCIPAL-IDP": "aad"}
        all_headers.update(headers or {})
        connection.request(method, path, body=body, headers=all_headers)
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_denies_anonymous_other_tenants_and_unassigned_users(self):
        self.assertEqual(self.request("GET", "/")[0], 403)
        for value in (principal(oid="11111111-1111-4111-8111-111111111111"),
                      principal(tid="11111111-1111-4111-8111-111111111111"), "invalid",
                      base64.b64encode(b"[]").decode(),
                      base64.b64encode(b'{"auth_typ":123}').decode()):
            self.assertEqual(self.request("GET", "/", headers={"X-MS-CLIENT-PRINCIPAL": value})[0], 403)
        self.assertEqual(self.request("GET", "/", headers={"X-MS-CLIENT-PRINCIPAL": principal(),
                                                            "Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("GET", "/", headers={"X-MS-CLIENT-PRINCIPAL": principal(),
                                                            "X-MS-CLIENT-PRINCIPAL-IDP": "other"})[0], 403)
        self.assertEqual(self.request("GET", "/", headers={"X-MS-CLIENT-PRINCIPAL": principal(auth_type="Federation")})[0], 200)

    def test_csrf_controls_reject_cross_origin_and_missing_headers(self):
        auth = {"X-MS-CLIENT-PRINCIPAL": principal()}
        post = {"Origin": "https://" + HOST, "X-NumberGuard-Request": "1",
                "Content-Type": "application/json", **auth}
        for headers in (auth, {**post, "Origin": "https://evil.example"},
                        {**post, "Content-Type": "text/plain"},
                        {key: value for key, value in post.items() if key != "X-NumberGuard-Request"}):
            self.assertEqual(self.request("POST", "/api/start", '{"duration_seconds":2700}', headers)[0], 403)
        self.assertEqual(self.stream.read()["state"], "idle")
        self.assertEqual(self.request("POST", "/api/start", '{"duration_seconds":2700}', post)[0], 200)

    def test_referrer_policy_supports_easy_auth_csrf(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("GET", "/", headers={"Host": HOST, "X-MS-CLIENT-PRINCIPAL-IDP": "aad",
                                                       "X-MS-CLIENT-PRINCIPAL": principal()})
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Referrer-Policy"), "same-origin")
            response.read()
        finally:
            connection.close()

    def test_transfer_encoding_is_rejected(self):
        headers = {"X-MS-CLIENT-PRINCIPAL": principal(), "Origin": "https://" + HOST,
                   "X-NumberGuard-Request": "1", "Content-Type": "application/json",
                   "Transfer-Encoding": "chunked"}
        self.assertEqual(self.request("POST", "/api/start", '{"duration_seconds":2700}', headers)[0], 400)
        self.assertEqual(self.stream.read()["state"], "idle")

    def test_platform_hostname_is_bound_to_runtime(self):
        env = {"IDENTITY_ENDPOINT": "http://identity", "IDENTITY_HEADER": "runtime",
               "CONTAINER_APP_NAME": "numberguard-demo",
               "NUMBERGUARD_HOSTNAME": "numberguard-demo.sampledomain-0a1b2c3d.eastus2.azurecontainerapps.io"}
        self.assertEqual(platform_hostname(env), env["NUMBERGUARD_HOSTNAME"])
        for change in ({"NUMBERGUARD_HOSTNAME": "other.sampledomain-0a1b2c3d.eastus2.azurecontainerapps.io"},
                       {"NUMBERGUARD_HOSTNAME": "numberguard-demo.evil.example"},
                       {"IDENTITY_HEADER": ""}):
            with self.assertRaises((ValueError, RuntimeError)):
                platform_hostname({**env, **change})
        app_service = {"IDENTITY_ENDPOINT": "http://identity", "IDENTITY_HEADER": "runtime",
                       "WEBSITE_SITE_NAME": "numberguard-test", "NUMBERGUARD_HOSTNAME": HOST}
        self.assertEqual(platform_hostname(app_service), HOST)
        with self.assertRaises(ValueError):
            platform_hostname({**app_service, "WEBSITE_SITE_NAME": "other"})

    def test_state_shows_synthetic_high_risk_and_durable_outcome(self):
        auth = {"X-MS-CLIENT-PRINCIPAL": principal()}
        post = {"Origin": "https://" + HOST, "X-NumberGuard-Request": "1",
                "Content-Type": "application/json", **auth}
        status, page = self.request("GET", "/", headers=auth)
        self.assertEqual(status, 200)
        self.assertIn(b'X-NumberGuard-Request', page)
        self.request("POST", "/api/start", '{"duration_seconds":2700}', post)
        self.now += 1_350_000
        while self.stream.tick():
            pass
        class Client:
            def invoke(self, *args, **kwargs):
                return "actual agent response"
        self.stream.dispatch_one(Client())
        status, body = self.request("GET", "/api/state", headers=auth)
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(any(event["risk"] == "high" for event in data["events"]))
        self.assertEqual(data["numbers"][0]["risk"], "high")
        self.assertTrue(any(x["detail"] == "actual agent response" for x in data["foundry"]["outcomes"]))

    def test_scheduler_failure_blocks_start(self):
        self.scheduler.errors.append("StorageError")
        headers = {"X-MS-CLIENT-PRINCIPAL": principal(), "Origin": "https://" + HOST,
                   "X-NumberGuard-Request": "1", "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/start", '{"duration_seconds":2700}', headers)[0], 409)


@unittest.skipUnless(HAS_CLOUD, "install deploy/requirements-cloud.txt")
class CloudShutdownTests(unittest.TestCase):
    class Server:
        def __init__(self, on_request, requests_stopped=True):
            self.on_request = on_request
            self.requests_stopped = requests_stopped
            self.draining = False
            self.closed = False

        def handle_request(self):
            self.on_request()

        def begin_drain(self):
            self.draining = True

        def server_close(self):
            self.closed = True

        def wait_drained(self, timeout):
            return self.requests_stopped

    def make_scheduler(self):
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def dispatch(client):
            started.set()
            release.wait()
            finished.set()

        stream = SimpleNamespace(tick=lambda: None, dispatch_one=dispatch)
        scheduler = Scheduler(stream, None, interval_seconds=0.1)
        return scheduler, started, release, finished

    def test_sigterm_drains_active_worker_before_closing_clients(self):
        scheduler, started, release, finished = self.make_scheduler()
        closed = []
        box = SimpleNamespace(close=lambda: closed.append(finished.is_set()))
        def stop():
            self.assertTrue(started.wait(1))
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            threading.Timer(0.1, release.set).start()
        server = self.Server(stop)
        run_server(server, scheduler, box, shutdown_seconds=1)
        self.assertTrue(server.draining and server.closed)
        self.assertEqual(closed, [True])
        self.assertTrue(all(not thread.is_alive() for thread in scheduler.threads))

    def test_timeout_keeps_clients_open_and_reports_failure(self):
        scheduler, started, release, finished = self.make_scheduler()
        closed = []
        box = SimpleNamespace(close=lambda: closed.append(True))
        def stop():
            self.assertTrue(started.wait(1))
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        server = self.Server(stop)
        start = time.monotonic()
        try:
            with self.assertLogs("numberguard.cloud_app", level="ERROR") as logs:
                with self.assertRaisesRegex(SystemExit, "Unclean shutdown"):
                    run_server(server, scheduler, box, shutdown_seconds=0.1)
            self.assertLess(time.monotonic() - start, 1)
            self.assertIn("scheduler_stopped=False", " ".join(logs.output))
            self.assertEqual(closed, [])
            self.assertFalse(finished.is_set())
        finally:
            release.set()
            self.assertTrue(scheduler.close(timeout=1))

    def test_active_http_request_also_prevents_closing_clients(self):
        scheduler = SimpleNamespace(stop_event=threading.Event(), start=lambda: None,
                                    close=lambda timeout: True)
        closed = []
        server = self.Server(lambda: signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None),
                             requests_stopped=False)
        with self.assertLogs("numberguard.cloud_app", level="ERROR") as logs:
            with self.assertRaises(SystemExit):
                run_server(server, scheduler, SimpleNamespace(close=lambda: closed.append(True)),
                           shutdown_seconds=0.1)
        self.assertIn("requests_stopped=False", " ".join(logs.output))
        self.assertEqual(closed, [])

    def test_scheduler_drain_exception_does_not_close_clients(self):
        scheduler = SimpleNamespace(stop_event=threading.Event(), start=lambda: None)
        scheduler.close = lambda timeout: (_ for _ in ()).throw(RuntimeError("sensitive"))
        closed = []
        server = self.Server(lambda: signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None))
        with self.assertLogs("numberguard.cloud_app", level="ERROR") as logs:
            with self.assertRaises(SystemExit):
                run_server(server, scheduler, SimpleNamespace(close=lambda: closed.append(True)),
                           shutdown_seconds=0.1)
        self.assertNotIn("sensitive", " ".join(logs.output))
        self.assertEqual(closed, [])

    def test_client_close_failure_is_reported(self):
        scheduler = SimpleNamespace(stop_event=threading.Event(), start=lambda: None,
                                    close=lambda timeout: True)
        server = self.Server(lambda: signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None))
        def fail():
            raise RuntimeError("sensitive")
        with self.assertLogs("numberguard.cloud_app", level="ERROR") as logs:
            with self.assertRaises(SystemExit):
                run_server(server, scheduler, SimpleNamespace(close=fail), shutdown_seconds=1)
        self.assertIn("cleanup failed", " ".join(logs.output))
        self.assertNotIn("sensitive", " ".join(logs.output))

    def test_client_close_cannot_extend_deadline(self):
        scheduler = SimpleNamespace(stop_event=threading.Event(), start=lambda: None,
                                    close=lambda timeout: True)
        server = self.Server(lambda: signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None))
        release = threading.Event()
        try:
            with self.assertLogs("numberguard.cloud_app", level="ERROR"):
                with self.assertRaises(SystemExit):
                    run_server(server, scheduler, SimpleNamespace(close=release.wait),
                               shutdown_seconds=0.1)
        finally:
            release.set()

    def test_real_request_drain_tracks_active_handlers(self):
        entered = threading.Event()
        release = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                entered.set()
                release.wait()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = BoundedHTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = 1
        worker = threading.Thread(target=server.handle_request)
        worker.start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        try:
            conn.request("GET", "/")
            self.assertTrue(entered.wait(1))
            server.begin_drain()
            self.assertFalse(server.wait_drained(0.01))
            release.set()
            self.assertEqual(conn.getresponse().status, 204)
            self.assertTrue(server.wait_drained(1))
        finally:
            release.set()
            conn.close()
            worker.join(1)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
