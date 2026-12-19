"""Azure Table-backed deterministic stream and fenced, bounded dispatcher.

Not a web server: callers must provide authenticated and authorized controls.
"""

import time
import threading
import uuid

from azure.core import MatchConditions
from azure.core.exceptions import HttpResponseError, ResourceExistsError, ResourceNotFoundError
from azure.data.tables import UpdateMode

from numberguard.cloud_outbox import TableOutbox, _PARTITION, _payload
from numberguard.foundry import ROLES
from src.contracts import StreamFeedEvent
from src.simulation.stream import _NORMAL_REASON, _schedule


_STATE = "!stream"
_SLOT = "!dispatch-slot"
_REASON = ("Synthetic insider access and requester activity share a demo case "
           "and phone within the correlation window; investigation signal only.")


def project_events(run_id, duration_ms, cadence_ms, seed, elapsed_ms):
    """Reconstruct the synthetic event sequence from persisted run parameters."""
    if (type(run_id) is not int or not 1 <= run_id <= 2147483647
            or type(duration_ms) is not int or not 2_700_000 <= duration_ms <= 3_600_000
            or cadence_ms != 30_000 or type(cadence_ms) is not int
            or seed != 44 or type(seed) is not int
            or type(elapsed_ms) is not int or not 0 <= elapsed_ms <= duration_ms):
        raise ValueError("Invalid persisted synthetic run parameters")
    events = []
    for offset, _, phone, kind, actor, correlation in _schedule(duration_ms, cadence_ms, seed):
        if offset > elapsed_ms:
            break
        sequence = len(events) + 1
        prior = next((e for e in reversed(events)
                      if correlation is not None and e.kind == "insider_access"
                      and e.phone == phone and e.correlation_id == correlation
                      and e.actor != actor and 0 <= offset - e.offset_ms <= min(300_000, duration_ms // 4)), None)
        high = prior is not None and kind in ("sim_swap", "port_out")
        events.append(StreamFeedEvent(
            run_id, sequence, offset, phone, kind, actor, correlation,
            "high" if high else "normal", _REASON if high else _NORMAL_REASON,
            (prior.sequence, sequence) if high else (),
            id=(run_id - 1) * 10004 + sequence,
        ))
    return events


class TableStream:
    """A stream checkpoint and its outbox jobs share one Table partition."""

    def __init__(self, table, *, clock=None):
        self.table = table
        self.outbox = TableOutbox(table)
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)

    def initialize(self):
        for entity in (
            {"PartitionKey": _PARTITION, "RowKey": _STATE, "instance": uuid.uuid4().hex,
             "run_id": 0, "state": "idle", "started_ms": "0", "observed_ms": "0",
             "elapsed_ms": 0, "duration_ms": 0, "cadence_ms": 30_000, "seed": 44,
             "processed": 0},
            {"PartitionKey": _PARTITION, "RowKey": _SLOT, "owner": ""},
        ):
            try:
                self.table.create_entity(entity=entity)
            except ResourceExistsError:
                pass

    def _get(self, row):
        return self.table.get_entity(_PARTITION, row)

    def _replace(self, entity):
        return self.outbox._replace(entity)

    def read(self):
        return self._get(_STATE)

    def start(self, duration_seconds=3000):
        if type(duration_seconds) is not int or not 2700 <= duration_seconds <= 3600:
            raise ValueError("Duration must be between 45 and 60 minutes")
        state = self.read()
        if state["state"] == "running":
            raise RuntimeError("A synthetic run is already active")
        due = project_events(state["run_id"], state["duration_ms"], state["cadence_ms"],
                             state["seed"], state["elapsed_ms"]) if state["run_id"] else []
        if state["processed"] != len(due):
            raise RuntimeError("Previous run has undispatched events awaiting checkpoint")
        now = self.clock()
        if now < int(state["observed_ms"]):
            raise ValueError("Clock moved backwards")
        if state["run_id"] >= 2147483647:
            raise ValueError("Run identifier exhausted")
        state.update(run_id=state["run_id"] + 1, state="running", started_ms=str(now),
                     observed_ms=str(now), elapsed_ms=0, duration_ms=duration_seconds * 1000,
                     processed=0)
        if not self._replace(state):
            raise RuntimeError("Concurrent stream update; retry")
        return state

    def stop(self):
        state = self.read()
        if state["state"] != "running":
            raise RuntimeError("No active synthetic run")
        now = self.clock()
        if now < int(state["observed_ms"]):
            raise ValueError("Clock moved backwards")
        state.update(state="stopped", observed_ms=str(now),
                     elapsed_ms=min(now - int(state["started_ms"]), state["duration_ms"]))
        if not self._replace(state):
            raise RuntimeError("Concurrent stream update; retry")
        return state

    def tick(self, max_events=8):
        """Commit each event and four jobs atomically using checkpoint ETags."""
        if type(max_events) is not int or not 1 <= max_events <= 16:
            raise ValueError("max_events must be 1..16")
        committed = 0
        for _ in range(max_events):
            state = self.read()
            if state["state"] == "idle":
                break
            now = self.clock()
            if now < int(state["observed_ms"]):
                raise ValueError("Clock moved backwards")
            elapsed = (min(now - int(state["started_ms"]), state["duration_ms"])
                       if state["state"] == "running" else state["elapsed_ms"])
            events = project_events(state["run_id"], state["duration_ms"],
                                    state["cadence_ms"], state["seed"], elapsed)
            processed = state["processed"]
            if type(processed) is not int or not 0 <= processed <= len(events):
                raise ValueError("Invalid stream checkpoint")
            if processed == len(events):
                if state["state"] == "running":
                    state["observed_ms"], state["elapsed_ms"] = str(now), elapsed
                    if elapsed == state["duration_ms"]:
                        state["state"] = "completed"
                    self._replace(state)
                break
            event = events[processed]
            related = tuple(e for e in events[:processed] if e.sequence in event.evidence)
            payload = _payload(state["instance"], event, related)
            etag = state.metadata["etag"]
            state.update(processed=processed + 1, elapsed_ms=elapsed, observed_ms=str(now))
            operations = [("update", state, {"mode": UpdateMode.REPLACE, "etag": etag,
                                              "match_condition": MatchConditions.IfNotModified})]
            for role in ROLES:
                operations.append(("create", {
                    "PartitionKey": _PARTITION,
                    "RowKey": self.outbox._row(state["instance"], event, role),
                    "instance": state["instance"], "role": role, "payload": payload,
                    "status": "queued", "detail": "", "claim": "",
                }))
            try:
                self.table.submit_transaction(operations)
            except HttpResponseError as error:
                if error.status_code in (404, 412):
                    break
                raise
            committed += 1
        return committed

    def dispatch_one(self, client):
        """One global slot; no time-based takeover of a potentially live call."""
        slot = self._get(_SLOT)
        if slot["owner"]:
            return False
        owner = uuid.uuid4().hex
        slot["owner"] = owner
        if not self._replace(slot):
            return False
        try:
            job = next(iter(self.outbox.queued()), None)
            if job is None:
                return False
            return self.outbox.dispatch(job["RowKey"], client)
        finally:
            current = self._get(_SLOT)
            if current.get("owner") == owner:
                current["owner"] = ""
                self._replace(current)

    def recover_slot(self, owner):
        """Only after independently verifying the owner process is stopped."""
        slot = self._get(_SLOT)
        if not owner or slot["owner"] != owner:
            return False
        uncertain = self.table.query_entities(
            query_filter="PartitionKey eq @partition and status eq @status",
            parameters={"partition": _PARTITION, "status": "dispatching"},
        )
        if next(iter(uncertain), None) is not None:
            raise RuntimeError("Resolve dispatching jobs before recovering the slot")
        slot["owner"] = ""
        return self._replace(slot)


class Scheduler:
    """Two bounded loops: one advancing events, one dispatching sequentially."""

    def __init__(self, stream, client, *, interval_seconds=2):
        if not 0.1 <= interval_seconds <= 60:
            raise ValueError("Invalid scheduler interval")
        self.stream, self.client = stream, client
        self.interval = interval_seconds
        self.stop_event = threading.Event()
        self.errors = []
        self.threads = []

    def _run(self, operation):
        try:
            while not self.stop_event.is_set():
                operation()
                self.stop_event.wait(self.interval)
        except Exception as error:
            self.errors.append(type(error).__name__)
            self.stop_event.set()

    def start(self):
        if self.threads:
            raise RuntimeError("Scheduler already started")
        self.threads = [
            threading.Thread(target=self._run, args=(self.stream.tick,), daemon=True),
            threading.Thread(target=self._run, args=(lambda: self.stream.dispatch_one(self.client),),
                             daemon=True),
        ]
        for thread in self.threads:
            thread.start()

    def close(self, timeout=30):
        self.stop_event.set()
        deadline = time.monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))
        return all(not thread.is_alive() for thread in self.threads)
