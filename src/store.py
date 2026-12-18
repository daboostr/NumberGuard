"""Strict stored-record resolution inside the caller's SQLite transaction."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import fields
from pathlib import Path

from src.contracts import Authority, Principal, Session, Snapshot, DOMAIN, PROFILE


def decode_record(record_type, body):
    value = json.loads(body)
    if not isinstance(value, dict) or set(value) != {f.name for f in fields(record_type)}:
        raise ValueError("Invalid stored record fields")
    annotations = record_type.__annotations__
    for name, expected in annotations.items():
        item = value[name]
        if expected is bool and type(item) is not bool:
            raise ValueError("Invalid stored boolean")
        if expected is int and (type(item) is not int or not 0 <= item < 2**63):
            raise ValueError("Invalid stored integer")
        if expected is str and (not isinstance(item, str) or not item.isascii()):
            raise ValueError("Invalid stored string")
        if expected == str | None and item is not None and (
            not isinstance(item, str) or not item.isascii()
        ):
            raise ValueError("Invalid stored optional string")
        if expected == tuple[str, ...]:
            if not isinstance(item, list) or not all(type(v) is str and v.isascii() for v in item):
                raise ValueError("Invalid stored list")
            value[name] = tuple(item)
    return record_type(**value)


def resolve_session(connection, session_id):
    row = connection.execute("SELECT body FROM sessions WHERE id=?", (session_id,)).fetchone()
    if row is None:
        return None
    session = decode_record(Session, row[0])
    return session if session.id == session_id else None


def resolve_principals(connection):
    result = {}
    for row in connection.execute("SELECT id,body FROM principals"):
        principal = decode_record(Principal, row["body"])
        if principal.id != row["id"]:
            raise ValueError("Stored principal identity mismatch")
        result[principal.id] = principal
    return result


def scoped(principal, capability, intent, now):
    return (
        principal is not None and now is not None and principal.active
        and now < principal.expires and principal.account == intent["account_id"]
        and principal.line == intent["source_line_id"]
        and capability in principal.capabilities
    )


def access(connection, session, intent, capability):
    meta = connection.execute("SELECT * FROM metadata WHERE singleton=1").fetchone()
    if meta is None or session is None:
        return False
    now = meta["tick"]
    if type(now) is not int or now < meta["high_water"] or not meta["clock_trusted"]:
        return False
    principals = resolve_principals(connection)
    return (
        session.active and now < session.expires
        and session.channel in ("online", "retail_dealer", "care")
        and session.account == intent["account_id"] and session.line == intent["source_line_id"]
        and scoped(principals.get(session.actor), capability, intent, now)
        and (
            capability != "transaction.execute_request"
            or scoped(principals.get(session.executor), "carrier.execute", intent, now)
        )
    )


def build_snapshot(connection, transaction_id, session_id, grant_id, intent, digest):
    row = connection.execute("SELECT * FROM intents WHERE id=?", (transaction_id,)).fetchone()
    meta = connection.execute("SELECT * FROM metadata WHERE singleton=1").fetchone()
    if row is None:
        raise ValueError("Missing retained transaction")
    session = resolve_session(connection, session_id)
    principals = resolve_principals(connection)
    authorities = {}
    for item in connection.execute("SELECT id,body FROM authorities"):
        authority = decode_record(Authority, item["body"])
        if authority.id != item["id"]:
            raise ValueError("Stored authority identity mismatch")
        authorities[authority.id] = authority
    now = None
    if meta is not None and meta["clock_trusted"] == 1 and type(meta["tick"]) is int:
        if meta["high_water"] <= meta["tick"] < 2**63:
            now = meta["tick"]
    stop_row = connection.execute(
        "SELECT state FROM protections WHERE kind='stop' AND target=?", (transaction_id,)
    ).fetchone()
    hold_row = connection.execute(
        "SELECT state FROM protections WHERE kind='hold' AND target=?", (intent["subscriber_id"],)
    ).fetchone()
    versions_match = True
    for expected in intent["expected_resources"]:
        current = connection.execute(
            "SELECT version FROM resources WHERE kind=? AND id=?",
            (expected["resource_kind"], expected["resource_id"]),
        ).fetchone()
        if current is None or current["version"] != expected["version"]:
            versions_match = False
    generation_active = (
        meta is not None and meta["active"] == 1 and now is not None
        and meta["generation"] == intent["generation_id"] and meta["domain"] == DOMAIN
        and intent["security_domain_id"] == DOMAIN and meta["epoch"] == "synthetic-epoch-1"
        and meta["created"] <= now < meta["created"] + 604_800_000
    )
    return Snapshot(
        intent, digest, row["lifecycle"], now, generation_active,
        meta["policy"] if meta else None,
        stop_row["state"] if stop_row else None, hold_row["state"] if hold_row else None,
        versions_match, bool(row["consumed"]), session, principals, authorities,
        row["evidence_id"], row["consent_id"], row["approval_id"], grant_id,
        meta is not None and row["grant_id"] == grant_id and meta["policy"] == PROFILE,
    )


def connect(path):
    connection = sqlite3.connect(path, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA synchronous=FULL")
    return connection


def connect_existing(path):
    """Open an existing store without creating a database for a mistyped path."""
    connection = sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=rw", uri=True,
        isolation_level=None, timeout=5,
    )
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA synchronous=FULL")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


@contextmanager
def write_transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
        connection.commit()
    finally:
        if connection.in_transaction:
            connection.rollback()
