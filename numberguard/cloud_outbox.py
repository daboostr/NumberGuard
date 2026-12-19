"""Durable, fail-closed Azure Table outbox for synthetic Foundry deliveries.

This module is not a cloud dashboard or stream store. It is intentionally not
connected to the local HTTP server.
"""

import json
import os
import re
import uuid

from azure.core import MatchConditions
from azure.core.exceptions import HttpResponseError, ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode
from azure.identity import ManagedIdentityCredential

from numberguard.foundry import FoundryError, ROLES, synthetic_envelope
from src.contracts import StreamFeedEvent


_ACCOUNT = re.compile(r"[a-z0-9]{3,24}\Z")
_INSTANCE = re.compile(r"[0-9a-f]{32}\Z")
_TERMINAL = frozenset(("completed", "failed", "unavailable", "unknown"))
_FIELDS = ("run_id", "sequence", "offset_ms", "phone", "kind", "actor",
           "correlation_id", "risk", "evidence", "synthetic", "id")
_PARTITION = "synthetic-outbox-v1"


def _wire_event(event, instance):
    synthetic_envelope(event, instance)
    return {key: getattr(event, key) for key in _FIELDS}


def _event(data, instance):
    if not isinstance(data, dict) or set(data) != set(_FIELDS):
        raise ValueError("Invalid persisted event")
    values = data.copy()
    if type(values["evidence"]) is not list:
        raise ValueError("Invalid persisted evidence")
    values["evidence"] = tuple(values["evidence"])
    result = StreamFeedEvent(reason="", **values)
    synthetic_envelope(result, instance)
    return result


def _payload(instance, event, related):
    current = _wire_event(event, instance)
    needed = set(event.evidence) - {event.sequence}
    previous = []
    for item in related:
        value = _wire_event(item, instance)
        if (item.run_id != event.run_id or item.phone != event.phone
                or item.correlation_id is None or item.correlation_id != event.correlation_id
                or item.sequence >= event.sequence or item.offset_ms > event.offset_ms
                or item.sequence not in needed):
            raise ValueError("Invalid correlated evidence")
        previous.append(value)
    if len(previous) != len(needed) or {e["sequence"] for e in previous} != needed:
        raise ValueError("Missing or duplicate correlated evidence")
    previous.sort(key=lambda e: e["sequence"])
    return json.dumps({"event": current, "related": previous},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _decode_payload(payload, instance):
    value = json.loads(payload)
    if not isinstance(value, dict) or set(value) != {"event", "related"} or type(value["related"]) is not list:
        raise ValueError("Invalid persisted payload")
    event = _event(value["event"], instance)
    related = tuple(_event(item, instance) for item in value["related"])
    if _payload(instance, event, related) != payload:
        raise ValueError("Invalid persisted correlation")
    return event, related


class TableOutbox:
    """Conditional per-job state transitions; interrupted calls are never retried."""

    def __init__(self, table):
        self.table = table

    @classmethod
    def connect_managed_identity(cls, account, table_name="NumberGuardOutbox"):
        if not isinstance(account, str) or not _ACCOUNT.fullmatch(account):
            raise ValueError("Invalid Azure Storage account name")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,62}", table_name):
            raise ValueError("Invalid table name")
        client_id = os.environ.get("NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID")
        if client_id:
            client_id = str(uuid.UUID(client_id))
        credential = ManagedIdentityCredential(client_id=client_id)
        service = TableServiceClient(
            endpoint=f"https://{account}.table.core.windows.net",
            credential=credential,
        )
        outbox = cls(service.get_table_client(table_name))
        outbox._service = service
        outbox._credential = credential
        return outbox

    def close(self):
        if hasattr(self, "_service"):
            self._service.close()
            self._credential.close()

    @staticmethod
    def _row(instance, event, role):
        if not isinstance(instance, str) or not _INSTANCE.fullmatch(instance) or role not in ROLES:
            raise ValueError("Invalid outbox identity or role")
        return f"{instance}-{event.run_id:019d}-{event.sequence:05d}-{role}"

    def enqueue(self, instance, event, related=()):
        """Create four idempotent jobs; re-run after partial failure."""
        payload = _payload(instance, event, related)
        for role in ROLES:
            row = self._row(instance, event, role)
            entity = {"PartitionKey": _PARTITION, "RowKey": row, "instance": instance,
                      "role": role, "payload": payload, "status": "queued",
                      "detail": "", "claim": ""}
            try:
                self.table.create_entity(entity=entity)
            except ResourceExistsError:
                existing = self.table.get_entity(_PARTITION, row)
                if any(existing.get(key) != entity[key] for key in ("instance", "role", "payload")):
                    raise ValueError("Outbox key conflicts with existing payload") from None

    def get(self, row):
        return self.table.get_entity(_PARTITION, row)

    def queued(self):
        return self.table.query_entities(
            query_filter="PartitionKey eq @partition and status eq @status",
            parameters={"partition": _PARTITION, "status": "queued"},
        )

    def _replace(self, entity):
        try:
            self.table.update_entity(entity=entity, mode=UpdateMode.REPLACE,
                                     etag=entity.metadata["etag"],
                                     match_condition=MatchConditions.IfNotModified)
            return True
        except HttpResponseError as error:
            if error.status_code in (404, 409, 412):
                return False
            raise

    def claim(self, row):
        """Atomically mark a queued job dispatching before any external call."""
        try:
            entity = self.get(row)
        except ResourceNotFoundError:
            return None
        if entity.get("status") != "queued":
            return None
        entity["status"] = "dispatching"
        entity["claim"] = uuid.uuid4().hex
        if not self._replace(entity):
            return None
        return entity["claim"]

    def finish(self, row, claim, status, detail):
        if status not in _TERMINAL or not isinstance(claim, str) or not _INSTANCE.fullmatch(claim):
            raise ValueError("Invalid outcome")
        if not isinstance(detail, str) or len(detail) > 9000:
            raise ValueError("Invalid outcome detail")
        entity = self.get(row)
        if entity.get("status") != "dispatching" or entity.get("claim") != claim:
            return False
        entity["status"], entity["detail"] = status, detail
        return self._replace(entity)

    def mark_interrupted_unknown(self, row, claim):
        """After a stopped worker is confirmed, preserve an uncertain result."""
        return self.finish(row, claim, "unknown", "Interrupted; invocation may have completed. Not retried.")

    def dispatch(self, row, client):
        """Claim and invoke once; a crash or timeout can leave an unknown outcome."""
        claim = self.claim(row)
        if claim is None:
            return False
        entity = self.get(row)
        if entity.get("status") != "dispatching" or entity.get("claim") != claim:
            return False
        try:
            instance, role = entity["instance"], entity["role"]
            if role not in ROLES or not isinstance(instance, str) or not _INSTANCE.fullmatch(instance):
                raise ValueError("Invalid persisted identity")
            event, related = _decode_payload(entity["payload"], instance)
            if self._row(instance, event, role) != row:
                raise ValueError("Persisted job identity mismatch")
        except (ValueError, KeyError, TypeError):
            self.finish(row, claim, "failed", "Invalid persisted synthetic job; not sent")
            return True
        try:
            result = client.invoke(role, event, instance, related=related)
            status, detail = "completed", result
            if not isinstance(detail, str) or len(detail) > 9000:
                status, detail = "failed", "Invalid Foundry response"
        except FoundryError as error:
            status = error.status if error.status in ("failed", "unavailable") else "unavailable"
            detail = str(error)[:9000]
        self.finish(row, claim, status, detail)
        return True
