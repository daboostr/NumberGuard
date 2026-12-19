import copy
import importlib.util
import threading
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from src.seed import create_database
from src.simulation.service import StreamService

try:
    HAS_CLOUD = importlib.util.find_spec("azure.data.tables") is not None
except ModuleNotFoundError:
    HAS_CLOUD = False

if HAS_CLOUD:
    from azure.core import MatchConditions
    from azure.core.exceptions import HttpResponseError, ResourceExistsError, ResourceNotFoundError
    from azure.data.tables import TableEntity, UpdateMode
    from numberguard.cloud_outbox import TableOutbox
    from numberguard.foundry import FoundryError


class FakeTable:
    def __init__(self):
        self.rows = {}
        self.version = 0
        self.lock = threading.RLock()

    def create_entity(self, entity):
        with self.lock:
            row = entity["RowKey"]
            if row in self.rows:
                raise ResourceExistsError("exists")
            self.version += 1
            self.rows[row] = (copy.deepcopy(entity), str(self.version))

    def get_entity(self, partition, row):
        with self.lock:
            if row not in self.rows:
                raise ResourceNotFoundError("missing")
            value, etag = self.rows[row]
            result = TableEntity()
            result.update(copy.deepcopy(value))
            result.metadata["etag"] = etag
            return result

    def update_entity(self, entity, mode, etag, match_condition):
        assert mode == UpdateMode.REPLACE
        assert match_condition == MatchConditions.IfNotModified
        with self.lock:
            row = entity["RowKey"]
            if row not in self.rows or self.rows[row][1] != etag:
                error = HttpResponseError("stale")
                error.status_code = 412
                raise error
            self.version += 1
            self.rows[row] = (copy.deepcopy(dict(entity)), str(self.version))

    def submit_transaction(self, operations):
        with self.lock:
            previous = copy.deepcopy(self.rows)
            version = self.version
            try:
                for operation in operations:
                    action, entity, *options = operation
                    if action == "create":
                        self.create_entity(entity)
                    elif action == "update":
                        self.update_entity(entity, **options[0])
                    else:
                        raise ValueError("Unexpected transaction operation")
            except Exception:
                self.rows, self.version = previous, version
                raise

    def query_entities(self, query_filter, parameters):
        with self.lock:
            if "start" in parameters:
                return [self.get_entity(value["PartitionKey"], row)
                        for row, (value, _) in sorted(self.rows.items())
                        if value.get("PartitionKey") == parameters["p"]
                        and parameters["start"] <= row < parameters["end"]]
            return [self.get_entity(value["PartitionKey"], row)
                    for row, (value, _) in sorted(self.rows.items())
                    if value.get("PartitionKey") == parameters["partition"]
                    and value.get("status") == parameters["status"]]


@unittest.skipUnless(HAS_CLOUD, "install deploy/requirements-cloud.txt")
class CloudOutboxTests(unittest.TestCase):
    def setUp(self):
        self.path = Path.cwd() / ("test-cloud-outbox-" + uuid.uuid4().hex + ".sqlite3")
        create_database(self.path)
        self.now = 1_000_000
        self.stream = StreamService(self.path, clock=lambda: self.now)
        self.stream.start(duration_seconds=60)
        self.now += 60_000
        events = self.stream.list_events()
        self.hero = next(e for e in events if e.risk == "high")
        self.related = tuple(e for e in events if e.sequence in self.hero.evidence and e.sequence != self.hero.sequence)
        self.table = FakeTable()
        self.outbox = TableOutbox(self.table)
        self.instance = "a" * 32

    def tearDown(self):
        self.stream.close()
        self.path.unlink(missing_ok=True)

    def test_persistent_idempotent_enqueue_and_correlated_dispatch(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        self.outbox.enqueue(self.instance, self.hero, self.related)
        self.assertEqual(len(self.table.rows), 4)
        row = self.outbox._row(self.instance, self.hero, "insider-collusion")
        stored = self.outbox.get(row)
        self.assertNotIn(self.hero.reason, stored["payload"])
        calls = []

        class Client:
            def invoke(_, role, event, instance, related):
                calls.append((role, event, instance, related))
                return "actual response"

        restarted = TableOutbox(self.table)
        self.assertTrue(restarted.dispatch(row, Client()))
        self.assertFalse(restarted.dispatch(row, Client()))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1].sequence, self.hero.sequence)
        self.assertEqual(calls[0][3][0].sequence, self.related[0].sequence)
        self.assertEqual(restarted.get(row)["status"], "completed")

    def test_no_retry_after_crash_and_recovery_fences_stale_completion(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        row = self.outbox._row(self.instance, self.hero, "authentication")
        claim = self.outbox.claim(row)
        restarted = TableOutbox(self.table)
        self.assertIsNone(restarted.claim(row))
        self.assertTrue(restarted.mark_interrupted_unknown(row, claim))
        self.assertFalse(self.outbox.finish(row, claim, "completed", "late"))
        self.assertEqual(restarted.get(row)["status"], "unknown")
        self.assertIsNone(restarted.claim(row))

    def test_stale_etag_cannot_claim_same_job_twice(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        row = self.outbox._row(self.instance, self.hero, "authentication")
        first = self.outbox.get(row)
        second = self.outbox.get(row)
        first["status"], second["status"] = "dispatching", "dispatching"
        self.assertTrue(self.outbox._replace(first))
        self.assertFalse(self.outbox._replace(second))

    def test_missing_evidence_and_conflicting_replay_fail_closed(self):
        with self.assertRaises(ValueError):
            self.outbox.enqueue(self.instance, self.hero)
        self.assertEqual(len(self.table.rows), 0)
        self.outbox.enqueue(self.instance, self.hero, self.related)
        with self.assertRaises(ValueError):
            self.outbox.enqueue(self.instance, replace(self.hero, offset_ms=self.hero.offset_ms + 1), self.related)

    def test_invalid_persisted_payload_never_invokes(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        row = self.outbox._row(self.instance, self.hero, "authentication")
        entity = self.outbox.get(row)
        entity["payload"] = '{"event":{},"related":[]}'
        self.assertTrue(self.outbox._replace(entity))

        class Client:
            def invoke(self, *args, **kwargs):
                raise AssertionError("Must not invoke")

        self.assertTrue(self.outbox.dispatch(row, Client()))
        self.assertEqual(self.outbox.get(row)["status"], "failed")

    def test_timeout_unavailable_does_not_retry(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        row = self.outbox._row(self.instance, self.hero, "authentication")
        calls = []

        class Client:
            def invoke(self, *args, **kwargs):
                calls.append(1)
                raise FoundryError("Foundry unavailable")

        self.outbox.dispatch(row, Client())
        self.assertEqual(self.outbox.get(row)["status"], "unavailable")
        self.assertFalse(self.outbox.dispatch(row, Client()))
        self.assertEqual(len(calls), 1)

    def test_unexpected_worker_crash_leaves_dispatching_without_retry(self):
        self.outbox.enqueue(self.instance, self.hero, self.related)
        row = self.outbox._row(self.instance, self.hero, "authentication")

        class Client:
            def invoke(self, *args, **kwargs):
                raise RuntimeError("worker died")

        with self.assertRaises(RuntimeError):
            self.outbox.dispatch(row, Client())
        job = self.outbox.get(row)
        self.assertEqual(job["status"], "dispatching")
        self.assertIsNone(self.outbox.claim(row))
        self.assertTrue(self.outbox.mark_interrupted_unknown(row, job["claim"]))

    def test_managed_identity_only_and_endpoint_validation(self):
        with patch("numberguard.cloud_outbox.ManagedIdentityCredential") as identity, \
                patch("numberguard.cloud_outbox.TableServiceClient") as service, \
                patch.dict("os.environ", {"NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID":
                                          "15200250-d06b-4467-8854-9d3963175fc9"}):
            box = TableOutbox.connect_managed_identity("validaccount")
            identity.assert_called_once_with(client_id="15200250-d06b-4467-8854-9d3963175fc9")
            service.assert_called_once_with(endpoint="https://validaccount.table.core.windows.net",
                                            credential=identity.return_value)
            box.close()
            identity.return_value.close.assert_called_once()
            with self.assertRaises(ValueError):
                TableOutbox.connect_managed_identity("evil.example")


if __name__ == "__main__":
    unittest.main()
