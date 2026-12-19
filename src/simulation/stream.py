"""Polling-driven synthetic event stream; it never invokes carrier authority."""

import json
import random
import time
from datetime import datetime, timedelta, timezone

from src.contracts import PhoneSnapshot, StreamEvent, StreamFeedEvent, StreamStatus
from src.schema import STREAM_SCHEMA
from src.store import connect_existing, write_transaction


_PHONES = tuple(f"555-010{i}" for i in range(5))
_MAX_INTEGER = 2**63 - 1
_MAX_BACKGROUND_EVENTS = 10_000
_EVENT_ID_STRIDE = _MAX_BACKGROUND_EVENTS + 4
_NORMAL_REASON = "Synthetic demo activity; no insider/requester correlation."
_DEMO_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
_PORT_CARRIER = "Demo Carrier Port"


class NoStreamRunError(ValueError):
    """The stream has not yet been started."""


def _integer(name, value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")


def _evidence(value):
    items = json.loads(value)
    if (type(items) is not list
            or any(type(item) is not int or item < 1 for item in items)):
        raise ValueError("Invalid synthetic stream evidence")
    return tuple(items)


def _schedule(duration, cadence, seed):
    """Return a stable schedule, independent of polling frequency."""
    rng = random.Random(seed)
    scheduled = []
    for offset in range(cadence, duration + 1, cadence):
        phone = rng.choice(_PHONES[1:])
        kind = "port_out" if phone == _PHONES[2] else "sim_swap"
        scheduled.append((offset, 1, phone, kind, "demo-requester-background", None))
    middle = duration // 2
    window = min(300_000, duration // 4)
    scheduled.extend([
        (middle - window, 0, _PHONES[0], "insider_access",
         "demo-insider-1", "demo-case-hero"),
        (middle, 0, _PHONES[0], "sim_swap",
         "demo-requester-hero", "demo-case-hero"),
        (duration * 3 // 4, 0, _PHONES[2], "port_out",
         "demo-requester-background", None),
    ])
    return sorted(scheduled)


def _insert_details(connection, run_id, phone):
    if phone not in _PHONES:
        raise ValueError("Unexpected synthetic phone")
    number = _PHONES.index(phone)
    connection.execute(
        """INSERT INTO demo_stream_phone_details
           (run_id,phone,carrier,opted_in,device_type,last_device_change,
            last_carrier_change,previous_carrier,masked_device_id,synthetic)
           VALUES(?,?,?,?,?,?,?,?,?,1)""",
        (run_id, phone, "Demo Carrier Alpha" if number % 2 == 0 else "Demo Carrier Beta",
         int(number != 4), "Demo smartphone" if number % 2 == 0 else "Demo tablet",
         "2025-12-01T00:00:00Z", "2025-11-01T00:00:00Z",
         "Demo Carrier Previous", f"demo-***-{number:04d}"),
    )


def _apply_detail_event(connection, run_id, phone, kind, offset, sequence):
    if kind not in ("sim_swap", "port_out"):
        return
    stamp = (_DEMO_EPOCH + timedelta(milliseconds=offset)).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")
    if kind == "sim_swap":
        updated = connection.execute(
            """UPDATE demo_stream_phone_details SET last_device_change=?,
               masked_device_id=? WHERE run_id=? AND phone=?""",
            (stamp, f"demo-***-{sequence:04d}", run_id, phone),
        )
    else:
        updated = connection.execute(
            """UPDATE demo_stream_phone_details SET
               previous_carrier=CASE WHEN carrier<>? THEN carrier ELSE previous_carrier END,
               last_carrier_change=CASE WHEN carrier<>? THEN ? ELSE last_carrier_change END,
               carrier=? WHERE run_id=? AND phone=?""",
            (_PORT_CARRIER, _PORT_CARRIER, stamp, _PORT_CARRIER, run_id, phone),
        )
    if updated.rowcount != 1:
        raise ValueError("Missing synthetic phone details")


class SyntheticCarrierStream:
    """Persist a synthetic-only stream in an existing local carrier fixture.

    start/stop/status and list methods advance elapsed time when called; no
    background worker is required. Times are integer Unix milliseconds from the
    injected clock. A later dashboard should poll these methods.
    """

    def __init__(self, path, *, clock=None):
        if clock is not None and not callable(clock):
            raise ValueError("clock must be callable")
        self._clock = clock if clock is not None else lambda: time.time_ns() // 1_000_000
        self._connection = connect_existing(path)
        initialized = False
        try:
            with write_transaction(self._connection) as connection:
                if connection.execute(
                    "SELECT singleton FROM metadata WHERE singleton=1"
                ).fetchone() is None:
                    raise ValueError("Existing carrier fixture metadata required")
                details_exist = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='demo_stream_phone_details'"
                ).fetchone() is not None
                for statement in STREAM_SCHEMA:
                    connection.execute(statement)
                if not details_exist:
                    for phone in connection.execute(
                        "SELECT run_id,phone FROM demo_stream_phones ORDER BY run_id,phone"
                    ).fetchall():
                        _insert_details(connection, phone["run_id"], phone["phone"])
                    for event in connection.execute(
                        """SELECT run_id,phone,kind,offset_ms,sequence
                           FROM demo_stream_events ORDER BY run_id,sequence"""
                    ).fetchall():
                        _apply_detail_event(connection, event["run_id"], event["phone"],
                                            event["kind"], event["offset_ms"], event["sequence"])
            initialized = True
        finally:
            if not initialized:
                self._connection.close()
                self._connection = None

    def close(self):
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def _now(self):
        now = self._clock()
        _integer("clock time", now, 0, _MAX_INTEGER)
        return now

    def _open(self):
        if self._connection is None:
            raise RuntimeError("Synthetic stream is closed")
        return self._connection

    def start(self, *, duration_seconds=3000, cadence_seconds=30, seed=44):
        """Start a run; defaults to 50 minutes, with a 30-second cadence."""
        _integer("duration_seconds", duration_seconds, 4, 86_400)
        _integer("cadence_seconds", cadence_seconds, 1, duration_seconds)
        _integer("seed", seed, 0, _MAX_INTEGER)
        if duration_seconds // cadence_seconds > _MAX_BACKGROUND_EVENTS:
            raise ValueError("cadence creates more than 10000 scheduled events")
        now = self._now()
        duration, cadence = duration_seconds * 1000, cadence_seconds * 1000
        with write_transaction(self._open()) as connection:
            latest = connection.execute(
                "SELECT * FROM demo_stream_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if latest is not None:
                if now < latest["observed_at_ms"]:
                    raise ValueError("Synthetic stream clock moved backwards")
                latest = self._advance(connection, latest, now)
                if latest["state"] == "running":
                    raise RuntimeError("A synthetic stream is already running")
            cursor = connection.execute(
                """INSERT INTO demo_stream_runs
                   (state,started_at_ms,observed_at_ms,elapsed_ms,duration_ms,
                    cadence_ms,seed,synthetic) VALUES('running',?,?,0,?,?,?,1)""",
                (now, now, duration, cadence, seed),
            )
            run_id = cursor.lastrowid
            for phone in _PHONES:
                connection.execute(
                    """INSERT INTO demo_stream_phones
                       VALUES(?,?,?,'normal','normal',?,'[]',1)""",
                    (run_id, phone, "Demo subscriber ***-" + phone[-4:], _NORMAL_REASON),
                )
                _insert_details(connection, run_id, phone)
            return self._status(self._row(connection, run_id))

    def stop(self):
        """Stop the latest run after persisting all events due at this instant."""
        now = self._now()
        with write_transaction(self._open()) as connection:
            row = self._advance(connection, self._row(connection), now)
            if row["state"] == "running":
                connection.execute(
                    "UPDATE demo_stream_runs SET state='stopped' WHERE id=?", (row["id"],)
                )
                row = self._row(connection, row["id"])
            return self._status(row)

    def status(self, run_id=None):
        with write_transaction(self._open()) as connection:
            row = self._row(connection, run_id)
            return self._status(self._advance(connection, row, self._now()))

    def list_events(self, run_id=None):
        with write_transaction(self._open()) as connection:
            row = self._advance(connection, self._row(connection, run_id), self._now())
            return [
                StreamEvent(item["run_id"], item["sequence"], item["offset_ms"],
                            item["phone"], item["kind"], item["actor"],
                            item["correlation_id"], item["risk"], item["reason"],
                            _evidence(item["evidence"]))
                for item in connection.execute(
                    "SELECT * FROM demo_stream_events WHERE run_id=? ORDER BY sequence",
                    (row["id"],),
                )
            ]

    def list_feed_events(self, after_id=0):
        """Return persisted events across runs after an exclusive, stable cursor."""
        if type(after_id) is not int or after_id < 0:
            raise ValueError("after_id must be a nonnegative integer")
        with write_transaction(self._open()) as connection:
            self._advance(connection, self._row(connection), self._now())
            previous_run, sequence = divmod(after_id, _EVENT_ID_STRIDE)
            if previous_run >= _MAX_INTEGER:
                return []
            # ID = (run_id - 1) * stride + sequence, with sequence starting at 1.
            run_id = previous_run + 1
            return [
                StreamFeedEvent(
                    item["run_id"], item["sequence"], item["offset_ms"], item["phone"],
                    item["kind"], item["actor"], item["correlation_id"], item["risk"],
                    item["reason"], _evidence(item["evidence"]),
                    id=(item["run_id"] - 1) * _EVENT_ID_STRIDE + item["sequence"],
                )
                for item in connection.execute(
                    """SELECT * FROM demo_stream_events
                       WHERE run_id>? OR (run_id=? AND sequence>?)
                       ORDER BY run_id,sequence""",
                    (run_id, run_id, sequence),
                )
            ]

    def list_phone_snapshots(self, run_id=None):
        with write_transaction(self._open()) as connection:
            row = self._advance(connection, self._row(connection, run_id), self._now())
            result = []
            for item in connection.execute(
                """SELECT p.*,d.carrier,d.opted_in,d.device_type,d.last_device_change,
                          d.last_carrier_change,d.previous_carrier,d.masked_device_id,
                          d.synthetic AS details_synthetic
                   FROM demo_stream_phones p LEFT JOIN demo_stream_phone_details d
                   ON d.run_id=p.run_id AND d.phone=p.phone
                   WHERE p.run_id=? ORDER BY p.phone""",
                (row["id"],),
            ):
                if item["details_synthetic"] != 1 or item["opted_in"] not in (0, 1):
                    raise ValueError("Missing or invalid synthetic phone details")
                result.append(PhoneSnapshot(
                    item["run_id"], item["phone"], item["masked_identity"],
                    item["state"], item["risk"], item["reason"], _evidence(item["evidence"]),
                    carrier=item["carrier"], opted_in=bool(item["opted_in"]),
                    device_type=item["device_type"], last_device_change=item["last_device_change"],
                    last_carrier_change=item["last_carrier_change"],
                    previous_carrier=item["previous_carrier"],
                    masked_device_id=item["masked_device_id"],
                ))
            return result

    @staticmethod
    def _row(connection, run_id=None):
        if run_id is None:
            row = connection.execute(
                "SELECT * FROM demo_stream_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
        else:
            _integer("run_id", run_id, 1, _MAX_INTEGER)
            row = connection.execute(
                "SELECT * FROM demo_stream_runs WHERE id=?", (run_id,)
            ).fetchone()
        if row is None:
            if run_id is None:
                raise NoStreamRunError("Synthetic stream run not found")
            raise ValueError("Synthetic stream run not found")
        return row

    @staticmethod
    def _status(row):
        return StreamStatus(row["id"], row["state"], row["started_at_ms"],
                            row["elapsed_ms"], row["duration_ms"],
                            row["cadence_ms"], row["seed"])

    def _advance(self, connection, row, now):
        if row["state"] != "running":
            return row
        if now < row["observed_at_ms"]:
            raise ValueError("Synthetic stream clock moved backwards")
        elapsed = min(now - row["started_at_ms"], row["duration_ms"])
        schedule = _schedule(row["duration_ms"], row["cadence_ms"], row["seed"])
        processed = row["processed"]
        while processed < len(schedule) and schedule[processed][0] <= elapsed:
            self._record(connection, row, processed + 1, schedule[processed])
            processed += 1
        state = "completed" if elapsed == row["duration_ms"] else "running"
        connection.execute(
            """UPDATE demo_stream_runs SET observed_at_ms=?,elapsed_ms=?,
               processed=?,state=? WHERE id=?""",
            (now, elapsed, processed, state, row["id"]),
        )
        return self._row(connection, row["id"])

    @staticmethod
    def _record(connection, run, sequence, scheduled):
        offset, _, phone, kind, actor, correlation = scheduled
        risk, reason, evidence = "normal", _NORMAL_REASON, ()
        if kind in ("sim_swap", "port_out") and correlation is not None:
            prior = connection.execute(
                """SELECT sequence FROM demo_stream_events
                   WHERE run_id=? AND phone=? AND kind='insider_access'
                     AND correlation_id=? AND actor<>? AND offset_ms>=?
                     AND offset_ms<=? ORDER BY sequence DESC LIMIT 1""",
                (run["id"], phone, correlation, actor,
                 offset - min(300_000, run["duration_ms"] // 4), offset),
            ).fetchone()
            if prior is not None:
                risk = "high"
                evidence = (prior["sequence"], sequence)
                reason = (
                    "Synthetic insider access and requester activity share a demo case "
                    "and phone within the correlation window; investigation signal only."
                )
        connection.execute(
            "INSERT INTO demo_stream_events VALUES(?,?,?,?,?,?,?,?,?,?,1)",
            (run["id"], sequence, offset, phone, kind, actor, correlation,
             risk, reason, json.dumps(evidence)),
        )
        state = {"sim_swap": "sim-swapped", "port_out": "ported-out"}.get(kind)
        if state is not None:
            updated = connection.execute(
                "UPDATE demo_stream_phones SET state=? WHERE run_id=? AND phone=?",
                (state, run["id"], phone),
            )
            if updated.rowcount != 1:
                raise ValueError("Missing synthetic phone snapshot")
            _apply_detail_event(connection, run["id"], phone, kind, offset, sequence)
        if risk == "high":
            updated = connection.execute(
                """UPDATE demo_stream_phones SET risk=?,reason=?,evidence=?
                   WHERE run_id=? AND phone=?""",
                (risk, reason, json.dumps(evidence), run["id"], phone),
            )
            if updated.rowcount != 1:
                raise ValueError("Missing synthetic phone snapshot")
