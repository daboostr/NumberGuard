"""Opt-in, synthetic-only Foundry prompt-agent delivery."""

import json
import logging
import os
import queue
import re
import subprocess
import threading
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from src.contracts import StreamFeedEvent

ROLES = ("authentication", "social-engineering", "insider-collusion", "customer-alert")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")
VERSION = re.compile(r"[1-9][0-9]{0,9}\Z")
LOGGER = logging.getLogger(__name__)


def synthetic_envelope(event, instance):
    """Reduce a real simulator event to a closed, non-identifying schema."""
    if type(event) is not StreamFeedEvent or event.synthetic is not True:
        raise ValueError("Not a synthetic stream event")
    if not re.fullmatch(r"[0-9a-f]{32}", instance):
        raise ValueError("Invalid synthetic instance")
    for key in ("run_id", "sequence", "id"):
        if type(getattr(event, key)) is not int or not 1 <= getattr(event, key) <= 2**63 - 1:
            raise ValueError("Invalid event identifier")
    if event.sequence > 10003 or event.id != (event.run_id - 1) * 10004 + event.sequence:
        raise ValueError("Invalid event cursor")
    if type(event.offset_ms) is not int or not 0 <= event.offset_ms <= 86_400_000:
        raise ValueError("Invalid event offset")
    if event.phone not in tuple(f"555-010{i}" for i in range(5)):
        raise ValueError("Not a fixture number")
    if event.kind not in ("sim_swap", "port_out", "insider_access") or event.risk not in ("normal", "high"):
        raise ValueError("Invalid event category")
    if event.actor not in ("demo-insider-1", "demo-requester-hero", "demo-requester-background"):
        raise ValueError("Invalid fixture actor")
    if event.correlation_id not in (None, "demo-case-hero"):
        raise ValueError("Invalid fixture correlation")
    if (type(event.evidence) is not tuple or len(event.evidence) > 2
            or any(type(i) is not int or not 1 <= i <= event.sequence for i in event.evidence)):
        raise ValueError("Invalid evidence")
    return {"schema": "numberguard.synthetic-event.v1", "synthetic": True,
            "event_id": f"{instance}:{event.run_id}:{event.sequence}",
            "run_id": event.run_id, "sequence": event.sequence, "offset_ms": event.offset_ms,
            "kind": event.kind, "line": f"demo-line-{event.phone[-1]}",
            "actor_role": "insider" if event.actor == "demo-insider-1" else "requester",
            "demo_case": event.correlation_id is not None, "deterministic_risk": event.risk,
            "evidence_sequences": list(event.evidence)}


class FoundryError(Exception):
    def __init__(self, message, *, status="unavailable"):
        super().__init__(message)
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise FoundryError("Unexpected service redirect")


def az_token():
    # Token stays in the child pipe and memory, never in argv, files, or logs.
    script = ("$ErrorActionPreference='Stop'; $s=(Get-AzAccessToken -ResourceUrl "
              "'https://ai.azure.com' -WarningAction SilentlyContinue).Token; "
              "$p=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($s); "
              "try {[Console]::Out.Write([Runtime.InteropServices.Marshal]::PtrToStringBSTR($p))} "
              "finally {[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($p)}")
    try:
        result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, timeout=20, check=True)
        token = result.stdout.decode("utf-8").strip()
        if not token or any(c.isspace() for c in token):
            raise ValueError()
        return token
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        raise FoundryError("Az.Accounts token unavailable; sign in using Connect-AzAccount") from None


def azure_cli_token():
    # A constant script avoids interpolating user-controlled values into PowerShell.
    script = ("$ErrorActionPreference='Stop'; "
              "az account get-access-token --resource https://ai.azure.com "
              "--query accessToken --output tsv --only-show-errors; "
              "if ($LASTEXITCODE -ne 0) { exit 1 }")
    try:
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=20, check=True,
        )
        token = result.stdout.decode("ascii").rstrip("\r\n")
        if len(token) > 32768 or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise ValueError()
        return token
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        raise FoundryError(
            "Azure CLI token unavailable or invalid; check the existing Azure CLI sign-in and project access"
        ) from None


def managed_identity_token():
    """Use only the Azure managed identity, never a developer credential."""
    try:
        from azure.identity import ManagedIdentityCredential

        client_id = os.environ.get("NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID")
        if client_id:
            client_id = str(uuid.UUID(client_id))
        with ManagedIdentityCredential(client_id=client_id) as credential:
            token = credential.get_token("https://ai.azure.com/.default").token
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise ValueError()
        if len(token) > 32768:
            raise ValueError()
        return token
    except Exception:
        raise FoundryError("Managed identity token unavailable; check project access") from None


class FoundryClient:
    def __init__(self, endpoint, agents, token_provider=az_token, opener=None):
        parsed = urlsplit(endpoint)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.port is not None or parsed.query or parsed.fragment
                or not re.fullmatch(r"/[A-Za-z0-9/_-]+", parsed.path)
                or not parsed.path.startswith("/api/projects/")):
            raise ValueError("Project endpoint must be an HTTPS Foundry project URL")
        if not (parsed.hostname.endswith(".services.ai.azure.com") or parsed.hostname.endswith(".api.azureml.ms")):
            raise ValueError("Unsupported Foundry project hostname")
        if set(agents) != set(ROLES) or any(not NAME.fullmatch(n) or not VERSION.fullmatch(v) for n, v in agents.values()):
            raise ValueError("Four agent names and pinned numeric versions are required")
        self.endpoint, self.agents = endpoint.rstrip("/"), agents.copy()
        self.token_provider = token_provider
        self.opener = opener or build_opener(NoRedirect())
        self._token = None
        self._token_until = 0

    def _request(self, method, path, body=None):
        if time.monotonic() >= self._token_until:
            self._token = self.token_provider()
            self._token_until = time.monotonic() + 300
        token = self._token
        headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request = Request(self.endpoint + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=25) as response:
                raw = response.read(262145)
                if len(raw) > 262144:
                    raise FoundryError("Service response exceeded limit")
                return json.loads(raw)
        except HTTPError as error:
            status = "unavailable" if error.code == 429 or error.code >= 500 else "failed"
            raise FoundryError(f"Foundry HTTP {error.code}", status=status) from None
        except (URLError, OSError, TimeoutError, ValueError):
            raise FoundryError("Foundry unavailable or invalid response") from None

    def invoke(self, role, event, instance, stop=None, related=()):
        name, version = self.agents[role]
        synthetic_envelope(event, instance)
        if stop is not None and stop.is_set():
            raise FoundryError("Stopped before delivery")
        detail = self._request("GET", f"/agents/{name}/versions/{version}?api-version=v1")
        if not isinstance(detail, dict) or not isinstance(detail.get("definition"), dict):
            raise FoundryError("Invalid agent definition; invocation blocked", status="failed")
        definition = detail["definition"]
        if (detail.get("name") != name or str(detail.get("version")) != version
                or definition.get("kind") != "prompt" or definition.get("tools") not in (None, [])
                or definition.get("skills") not in (None, []) or definition.get("harness") is not None):
            raise FoundryError("Agent is not a tool-free prompt agent; invocation blocked", status="failed")
        if stop is not None and stop.is_set():
            raise FoundryError("Stopped before delivery")
        envelope = synthetic_envelope(event, instance)
        evidence = []
        expected = set(event.evidence) - {event.sequence}
        for item in related:
            if (item.run_id != event.run_id or item.phone != event.phone
                    or item.correlation_id is None or item.correlation_id != event.correlation_id
                    or item.sequence >= event.sequence or item.offset_ms > event.offset_ms
                    or item.sequence not in expected):
                raise FoundryError("Invalid related synthetic evidence; delivery blocked", status="failed")
            try:
                evidence.append(synthetic_envelope(item, instance))
            except ValueError:
                raise FoundryError("Invalid related synthetic evidence; delivery blocked", status="failed") from None
        if {item["sequence"] for item in evidence} != expected or len(evidence) != len(expected):
            raise FoundryError("Related synthetic evidence unavailable; delivery blocked", status="failed")
        payload = {"event": envelope, "related_evidence": evidence}
        body = {"input": "SYNTHETIC DEMO ONLY. Analyze this generated event and its related "
                "evidence for display only. "
                "Do not contact anyone, execute actions, or treat this as authorization. " +
                json.dumps(payload, separators=(",", ":")),
                "agent_reference": {"type": "agent_reference", "name": name, "version": version},
                "store": False, "tool_choice": "none", "max_output_tokens": 1024}
        result = self._request("POST", "/openai/v1/responses", body)
        if not isinstance(result, dict) or result.get("status") != "completed":
            reason = result.get("incomplete_details") if isinstance(result, dict) else None
            reason = reason.get("reason") if isinstance(reason, dict) else None
            detail = f" ({reason})" if reason in ("max_output_tokens", "content_filter") else ""
            raise FoundryError(f"Agent response incomplete{detail}", status="failed")
        texts = [part.get("text", "") for item in result.get("output", []) if item.get("type") == "message"
                 for part in item.get("content", []) if part.get("type") == "output_text"]
        text = " ".join(texts).strip()
        if not text:
            raise FoundryError("Agent returned no text", status="failed")
        return text if len(text) <= 8192 else text[:8192] + " [response truncated]"


class Delivery:
    def __init__(self, client, *, queue_size=512):
        self.client = client
        self.instance = uuid.uuid4().hex
        self.queue = queue.Queue(maxsize=queue_size)
        self.lock = threading.Lock()
        self.outcomes = {}
        self.rejected = False
        self.closed = False
        self.worker_failure = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._supervise, name="foundry-delivery", daemon=True)
        self.thread.start()

    def submit(self, events):
        index = {(event.run_id, event.sequence): event for event in events
                 if type(event) is StreamFeedEvent}
        for event in events:
            try:
                synthetic_envelope(event, self.instance)
            except ValueError:
                with self.lock:
                    self.rejected = True
                continue
            for role in ROLES:
                key = (event.run_id, event.sequence, role)
                with self.lock:
                    if key in self.outcomes:
                        continue
                    self.outcomes[key] = {"run_id": event.run_id, "sequence": event.sequence,
                                          "agent": role, "status": "queued", "detail": ""}
                    if self.worker_failure is not None or self.closed:
                        self.outcomes[key].update(status="unavailable", detail="Delivery worker stopped; not sent")
                        continue
                    needed = set(event.evidence) - {event.sequence}
                    related = tuple(index[(event.run_id, sequence)] for sequence in sorted(needed)
                                    if (event.run_id, sequence) in index)
                    if len(related) != len(needed):
                        self.outcomes[key].update(status="failed", detail="Related synthetic evidence unavailable; not sent")
                        continue
                    try:
                        self.queue.put_nowait((key, event, related))
                    except queue.Full:
                        self.outcomes[key].update(status="unavailable", detail="Delivery queue full; not sent")

    def _work(self):
        while True:
            try:
                job = self.queue.get(timeout=0.5)
            except queue.Empty:
                with self.lock:
                    if self.closed:
                        return
                continue
            key, event, related = job
            with self.lock:
                if self.closed:
                    self.outcomes[key].update(status="unavailable", detail="Stopped before delivery")
                    continue
                self.outcomes[key]["status"] = "running"
            try:
                text = self.client.invoke(key[2], event, self.instance, self.stop, related=related)
                status, detail = "completed", text
            except FoundryError as error:
                status, detail = error.status, str(error)
            with self.lock:
                self.outcomes[key].update(status=status, detail=detail)

    def _supervise(self):
        try:
            self._work()
        except BaseException as error:
            # Do not log exception messages or tracebacks: they may contain credentials.
            kind = type(error).__name__
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", kind):
                kind = "unknown error"
            location = ""
            tb = error.__traceback__
            while tb is not None:
                function = tb.tb_frame.f_code.co_name
                if (tb.tb_frame.f_globals.get("__name__") == __name__
                        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", function)):
                    location = f" at {function}:{tb.tb_lineno}"
                tb = tb.tb_next
            detail = f"Delivery worker stopped unexpectedly ({kind}{location}); no further calls will be made"
            with self.lock:
                self.worker_failure = detail
                self.stop.set()
                for outcome in self.outcomes.values():
                    if outcome["status"] in ("queued", "running"):
                        outcome.update(status="unavailable", detail=detail)
            LOGGER.error("%s", detail)

    def snapshot(self):
        with self.lock:
            values = [value.copy() for value in self.outcomes.values()]
            if self.worker_failure is not None:
                values.append({"run_id": 0, "sequence": 0, "agent": "delivery worker",
                               "status": "failed", "detail": self.worker_failure})
            if self.rejected:
                values.append({"run_id": 0, "sequence": 0, "agent": "validation",
                               "status": "failed", "detail": "Invalid event rejected at egress"})
            return values

    def close(self):
        with self.lock:
            self.closed = True
            self.stop.set()
        self.thread.join()
        return not self.thread.is_alive()
