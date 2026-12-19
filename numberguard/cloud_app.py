"""Easy Auth frontend for the synthetic Table-backed demo.

Never expose directly: the trusted identity headers must be injected by the
Azure authentication middleware, with anonymous access denied.
"""

import base64
import json
import logging
import os
import re
import signal
import threading
import time
import uuid
from dataclasses import asdict
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from numberguard.app import HTML, MAX_REQUEST_BYTES
from numberguard.cloud_outbox import TableOutbox, _PARTITION
from numberguard.cloud_stream import Scheduler, TableStream, project_events
from numberguard.foundry import FoundryClient, ROLES, managed_identity_token
from src.simulation.stream import _DEMO_EPOCH, _NORMAL_REASON, _PHONES, _PORT_CARRIER


_OID = "http://schemas.microsoft.com/identity/claims/objectidentifier"
_TID = "http://schemas.microsoft.com/identity/claims/tenantid"
_LOGGER = logging.getLogger(__name__)
_SHUTDOWN_SECONDS = 25
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,58}[a-z0-9])?\.azurewebsites\.net\Z")
_ACA_HOST = re.compile(
    r"(?P<name>[a-z][a-z0-9-]{0,30}[a-z0-9])\."
    r"[a-z0-9-]+\.[a-z0-9]+\.azurecontainerapps\.io\Z")


def _guid(value):
    return str(uuid.UUID(value))


def authenticated_operator(headers, tenant_id, operator_ids):
    """Trust headers only when deployed behind enforced Azure Easy Auth."""
    try:
        values = headers.get_all("X-MS-CLIENT-PRINCIPAL", [])
        providers = headers.get_all("X-MS-CLIENT-PRINCIPAL-IDP", [])
        if (len(values) != 1 or len(values[0]) > 32768
                or len(providers) != 1 or providers[0].lower() != "aad"):
            return False
        decoded = base64.b64decode(values[0], validate=True)
        principal = json.loads(decoded)
        if (not isinstance(principal, dict) or not isinstance(principal.get("auth_typ"), str)
                or not principal["auth_typ"]):
            return False
        claims = principal["claims"]
        if not isinstance(claims, list) or len(claims) > 200:
            return False
        def claim(names):
            found = [c["val"] for c in claims if isinstance(c, dict) and c.get("typ") in names]
            if len(found) != 1 or not isinstance(found[0], str):
                raise ValueError("Missing or ambiguous claim")
            return _guid(found[0])
        return (claim(("tid", _TID)) == tenant_id
                and claim(("oid", _OID)) in operator_ids)
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return False


def _numbers(run_id, events):
    result = []
    for index, phone in enumerate(_PHONES):
        record = {"run_id": run_id, "phone": phone, "masked_identity": "Demo subscriber ***-" + phone[-4:],
                  "state": "normal", "risk": "normal", "reason": _NORMAL_REASON, "evidence": [],
                  "synthetic": True, "carrier": "Demo Carrier Alpha" if index % 2 == 0 else "Demo Carrier Beta",
                  "opted_in": index != 4, "device_type": "Demo smartphone" if index % 2 == 0 else "Demo tablet",
                  "last_device_change": "2025-12-01T00:00:00Z", "last_carrier_change": "2025-11-01T00:00:00Z",
                  "previous_carrier": "Demo Carrier Previous", "masked_device_id": f"demo-***-{index:04d}"}
        for event in events:
            if event.phone != phone:
                continue
            stamp = (_DEMO_EPOCH + timedelta(milliseconds=event.offset_ms)).isoformat(
                timespec="milliseconds").replace("+00:00", "Z")
            if event.kind == "sim_swap":
                record.update(state="sim-swapped", last_device_change=stamp,
                              masked_device_id=f"demo-***-{event.sequence:04d}")
            elif event.kind == "port_out":
                if record["carrier"] != _PORT_CARRIER:
                    record.update(previous_carrier=record["carrier"], last_carrier_change=stamp,
                                  carrier=_PORT_CARRIER)
                record["state"] = "ported-out"
            if event.risk == "high":
                record.update(risk="high", reason=event.reason, evidence=list(event.evidence))
        result.append(record)
    return result


class CloudDashboard:
    def __init__(self, stream, scheduler):
        self.stream, self.scheduler = stream, scheduler

    def state(self):
        state = self.stream.read()
        run = state["run_id"]
        events = (project_events(run, state["duration_ms"], state["cadence_ms"],
                                 state["seed"], state["elapsed_ms"])[:state["processed"]]
                  if run else [])
        outcomes = []
        if run:
            prefix = f'{state["instance"]}-{run:019d}-'
            rows = self.stream.table.query_entities(
                query_filter="PartitionKey eq @p and RowKey ge @start and RowKey lt @end",
                parameters={"p": _PARTITION, "start": prefix, "end": prefix + "~"})
            for row in rows:
                parts = row["RowKey"].split("-")
                if len(parts) < 4:
                    continue
                try:
                    sequence = int(parts[2])
                except ValueError:
                    continue
                outcomes.append({"run_id": run, "sequence": sequence, "agent": row.get("role", ""),
                                 "status": row.get("status", "unknown"), "detail": row.get("detail", "")})
        if self.scheduler.errors:
            outcomes.append({"run_id": run, "sequence": 0, "agent": "scheduler", "status": "failed",
                             "detail": "Scheduler stopped; operator investigation required."})
        return {"status": {"state": state["state"], "run_id": run or None,
                           "elapsed_ms": state["elapsed_ms"], "duration_ms": state["duration_ms"]},
                "events": [asdict(event) for event in events],
                "numbers": _numbers(run, events) if run else [],
                "foundry": {"outcomes": outcomes}}


class CloudHandler(BaseHTTPRequestHandler):
    dashboard = None
    tenant_id = None
    operator_ids = frozenset()
    hostname = None
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, format, *args):
        pass

    def _send(self, status, value, content_type="application/json; charset=utf-8"):
        data = value.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _authorize(self):
        if (len(self.headers.get_all("Host", [])) != 1 or self.headers.get("Host") != self.hostname
                or not authenticated_operator(self.headers, self.tenant_id, self.operator_ids)):
            self._send(403, '{"error":"Forbidden"}')
            self.close_connection = True
            return False
        return True

    def do_GET(self):
        if not self._authorize():
            return
        if self.path == "/":
            page = HTML.replace('min="1" max="60"', 'min="45" max="60"')
            page = page.replace("minutes<1||minutes>60", "minutes<45||minutes>60")
            page = page.replace("duration from 1 to 60 minutes", "duration from 45 to 60 minutes")
            page = page.replace('"Content-Type":"application/json"',
                                '"Content-Type":"application/json","X-NumberGuard-Request":"1"')
            self._send(200, page, "text/html; charset=utf-8")
        elif self.path == "/api/state":
            try:
                self._send(200, json.dumps(self.dashboard.state(), ensure_ascii=True))
            except Exception:
                self._send(503, '{"error":"Synthetic state unavailable"}')
        elif self.path == "/favicon.ico":
            self._send(204, "")
        else:
            self._send(404, '{"error":"Not found"}')

    def do_POST(self):
        if not self._authorize():
            return
        origin = self.headers.get_all("Origin", [])
        csrf = self.headers.get_all("X-NumberGuard-Request", [])
        content_type = self.headers.get_all("Content-Type", [])
        if (origin != ["https://" + self.hostname] or csrf != ["1"]
                or content_type != ["application/json"]):
            self._send(403, '{"error":"Invalid request origin or content type"}')
            self.close_connection = True
            return
        length = self.headers.get_all("Content-Length", [])
        if (self.headers.get_all("Transfer-Encoding", []) or len(length) != 1
                or not re.fullmatch(r"[0-9]{1,5}", length[0]) or int(length[0]) > MAX_REQUEST_BYTES):
            self._send(400, '{"error":"Invalid request length"}')
            self.close_connection = True
            return
        try:
            payload = json.loads(self.rfile.read(int(length[0])))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request")
            if self.path == "/api/start" and set(payload) == {"duration_seconds"}:
                if self.dashboard.scheduler.errors:
                    raise RuntimeError("Scheduler unavailable")
                self.dashboard.stream.start(payload["duration_seconds"])
            elif self.path == "/api/stop" and not payload:
                self.dashboard.stream.stop()
            else:
                raise ValueError("Invalid request")
            self._send(200, json.dumps(self.dashboard.state(), ensure_ascii=True))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, '{"error":"Invalid request"}')
        except RuntimeError:
            self._send(409, '{"error":"Stream cannot be changed"}')
        except Exception:
            self._send(503, '{"error":"Synthetic state unavailable"}')


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, max_requests=16):
        super().__init__(address, handler)
        self._slots = threading.BoundedSemaphore(max_requests)
        self._workers = threading.Condition()
        self._active = 0
        self._draining = False

    def process_request(self, request, client_address):
        with self._workers:
            accepted = not self._draining and self._slots.acquire(blocking=False)
            if accepted:
                self._active += 1
        if not accepted:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._worker_done()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_done()

    def _worker_done(self):
        with self._workers:
            self._active -= 1
            self._slots.release()
            self._workers.notify_all()

    def begin_drain(self):
        with self._workers:
            self._draining = True

    def wait_drained(self, timeout):
        with self._workers:
            return self._workers.wait_for(lambda: self._active == 0, timeout=max(0, timeout))


def run_server(server, scheduler, box, *, shutdown_seconds=_SHUTDOWN_SECONDS):
    """Stop admission and workers on SIGTERM; never close shared clients under live workers."""
    stopped = threading.Event()
    deadline = None

    def request_shutdown(signum, frame):
        nonlocal deadline
        if deadline is None:
            deadline = time.monotonic() + shutdown_seconds
        stopped.set()
        scheduler.stop_event.set()

    old_handlers = {}
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            old_handlers[sig] = signal.signal(sig, request_shutdown)
        server.timeout = 0.2
        scheduler.start()
        while not stopped.is_set():
            server.handle_request()
    finally:
        if deadline is None:
            deadline = time.monotonic() + shutdown_seconds
        scheduler.stop_event.set()
        server.begin_drain()
        server.server_close()
        clean = False
        try:
            workers_stopped = scheduler.close(timeout=max(0, deadline - time.monotonic()))
            requests_stopped = server.wait_drained(max(0, deadline - time.monotonic()))
            if workers_stopped and requests_stopped:
                clean = True
            else:
                _LOGGER.error("Shutdown deadline exceeded: scheduler_stopped=%s requests_stopped=%s; "
                              "leaving Table clients open and exiting; inspect uncertain dispatches and slot",
                              workers_stopped, requests_stopped)
        except Exception:
            _LOGGER.error("Shutdown drain failed; leaving Table clients open and exiting; "
                          "inspect uncertain dispatches and slot")
        if clean:
            closed = threading.Event()
            close_errors = []

            def close_clients():
                try:
                    box.close()
                except Exception:
                    close_errors.append(True)
                finally:
                    closed.set()

            threading.Thread(target=close_clients, daemon=True).start()
            clean = closed.wait(max(0, deadline - time.monotonic())) and not close_errors
            if clean:
                _LOGGER.warning("Shutdown completed: scheduler and requests drained")
            else:
                _LOGGER.error("Table client cleanup failed or exceeded the shutdown deadline")
        for sig, old in old_handlers.items():
            signal.signal(sig, old)
        if not clean:
            raise SystemExit("Unclean shutdown: operator recovery may be required")


def platform_hostname(environ):
    """Validate platform identifiers, not the independently required Easy Auth policy."""
    if not environ.get("IDENTITY_ENDPOINT") or not environ.get("IDENTITY_HEADER"):
        raise RuntimeError("Cloud dashboard requires Azure managed identity")
    host = environ["NUMBERGUARD_HOSTNAME"].lower()
    app_name = environ.get("CONTAINER_APP_NAME")
    if app_name:
        match = _ACA_HOST.fullmatch(host)
        if not match or match.group("name") != app_name:
            raise ValueError("Invalid Container App hostname")
    elif environ.get("WEBSITE_SITE_NAME"):
        if not _HOST.fullmatch(host) or host != environ["WEBSITE_SITE_NAME"].lower() + ".azurewebsites.net":
            raise ValueError("Invalid App Service hostname")
    else:
        raise RuntimeError("Cloud dashboard requires Azure App Service or Container Apps")
    return host


def main():
    host = platform_hostname(os.environ)
    tenant = _guid(os.environ["NUMBERGUARD_TENANT_ID"])
    operators = frozenset(_guid(x.strip()) for x in os.environ["NUMBERGUARD_OPERATOR_IDS"].split(","))
    if not operators:
        raise ValueError("At least one authorized operator is required")
    box = TableOutbox.connect_managed_identity(os.environ["NUMBERGUARD_STORAGE_ACCOUNT"])
    stream = TableStream(box.table)
    stream.initialize()
    agents = {role: ("numberguard-" + role, "1") for role in ROLES}
    client = FoundryClient(os.environ["NUMBERGUARD_FOUNDRY_ENDPOINT"], agents,
                           token_provider=managed_identity_token)
    scheduler = Scheduler(stream, client)
    handler = type("AppHandler", (CloudHandler,), {"dashboard": CloudDashboard(stream, scheduler),
                   "tenant_id": tenant, "operator_ids": operators, "hostname": host})
    server = BoundedHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), handler)
    run_server(server, scheduler, box)


if __name__ == "__main__":
    main()
