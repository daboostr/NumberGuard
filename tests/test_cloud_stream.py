import importlib.util
import threading
import unittest
import uuid
from pathlib import Path

from src.seed import create_database
from src.simulation.service import StreamService
from tests.test_cloud_outbox import FakeTable

try:
    HAS_CLOUD = importlib.util.find_spec("azure.data.tables") is not None
except ModuleNotFoundError:
    HAS_CLOUD = False

if HAS_CLOUD:
    from azure.core.exceptions import HttpResponseError
    from azure.data.tables._serialize import _add_entity_properties
    from numberguard.cloud_outbox import _PARTITION
    from numberguard.cloud_stream import Scheduler, TableStream, project_events


@unittest.skipUnless(HAS_CLOUD, "install deploy/requirements-cloud.txt")
class CloudStreamTests(unittest.TestCase):
    def setUp(self):
        self.table = FakeTable()
        self.now = 1_800_000_000_000
        self.stream = TableStream(self.table, clock=lambda: self.now)
        self.stream.initialize()

    def test_projection_matches_existing_simulator(self):
        path = Path.cwd() / ("test-projection-" + uuid.uuid4().hex + ".sqlite3")
        try:
            create_database(path)
            local = StreamService(path, clock=lambda: self.now)
            local.start(duration_seconds=2700)
            for elapsed in (0, 30_000, 1_350_000, 2_700_000):
                projected = project_events(1, 2_700_000, 30_000, 44, elapsed)
                self.now = 1_800_000_000_000 + elapsed
                self.assertEqual(projected, local.list_events())
        finally:
            if "local" in locals():
                local.close()
            path.unlink(missing_ok=True)

    def test_restart_recovers_checkpoint_and_atomic_jobs(self):
        self.stream.start(2700)
        self.now += 1_350_000
        self.assertEqual(self.stream.tick(max_events=2), 2)
        self.assertEqual(self.stream.read()["processed"], 2)
        self.assertEqual(len(list(self.stream.outbox.queued())), 8)
        self.stream = TableStream(self.table, clock=lambda: self.now)
        while self.stream.tick(max_events=8):
            pass
        state = self.stream.read()
        events = project_events(1, 2_700_000, 30_000, 44, 1_350_000)
        self.assertEqual(state["processed"], len(events))
        self.assertEqual(len(list(self.stream.outbox.queued())), len(events) * 4)
        self.assertTrue(any(event.risk == "high" for event in events))

    def test_conflict_rolls_back_checkpoint_and_all_jobs(self):
        self.stream.start(2700)
        self.now += 30_000
        before = self.stream.read()
        event = project_events(1, 2_700_000, 30_000, 44, 30_000)[0]
        self.stream.outbox.enqueue(before["instance"], event)
        with self.assertRaises(Exception):
            self.stream.tick()
        self.assertEqual(self.stream.read()["processed"], 0)
        self.assertEqual(len(list(self.stream.outbox.queued())), 4)

    def test_stop_drains_due_events_and_new_run_is_gated(self):
        self.stream.start(2700)
        self.now += 120_000
        self.stream.stop()
        with self.assertRaises(RuntimeError):
            self.stream.start(2700)
        while self.stream.tick():
            pass
        stopped = self.stream.read()
        self.assertEqual(stopped["state"], "stopped")
        self.assertEqual(stopped["elapsed_ms"], 120_000)
        self.assertEqual(self.stream.start(3600)["run_id"], 2)

    def test_stale_checkpoint_cannot_advance(self):
        self.stream.start(2700)
        first, stale = self.stream.read(), self.stream.read()
        first["elapsed_ms"] = 1
        stale["elapsed_ms"] = 2
        self.assertTrue(self.stream._replace(first))
        self.assertFalse(self.stream._replace(stale))
        self.assertEqual(self.stream.read()["elapsed_ms"], 1)

    def test_competing_ticks_do_not_duplicate_jobs(self):
        self.stream.start(2700)
        self.now += 120_000
        start = threading.Barrier(3)
        errors = []

        def run():
            peer = TableStream(self.table, clock=lambda: self.now)
            try:
                start.wait()
                peer.tick()
            except Exception as error:
                errors.append(error)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        start.wait()
        for thread in threads:
            thread.join(5)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        state = self.stream.read()
        self.assertEqual(len(list(self.stream.outbox.queued())), state["processed"] * 4)
        self.assertEqual(state["processed"], len(project_events(1, 2_700_000, 30_000, 44, 120_000)))

    def test_dispatch_slot_bounds_global_concurrency_and_recovers(self):
        self.stream.start(2700)
        self.now += 30_000
        self.stream.tick()
        other = TableStream(self.table, clock=lambda: self.now)
        calls = []

        class Client:
            def invoke(inner, *args, **kwargs):
                calls.append(1)
                self.assertFalse(other.dispatch_one(inner))
                return "completed response"

        self.assertTrue(self.stream.dispatch_one(Client()))
        self.assertEqual(len(calls), 1)
        slot = self.table.get_entity(_PARTITION, "!dispatch-slot")
        slot["owner"] = "a" * 32
        self.assertTrue(self.stream._replace(slot))
        self.assertFalse(other.dispatch_one(Client()))
        self.assertFalse(other.recover_slot("wrong"))
        self.assertTrue(other.recover_slot("a" * 32))
        self.assertTrue(other.dispatch_one(Client()))

    def test_slot_recovery_requires_interrupted_job_resolution(self):
        self.stream.start(2700)
        self.now += 30_000
        self.stream.tick()
        job = next(iter(self.stream.outbox.queued()))
        claim = self.stream.outbox.claim(job["RowKey"])
        slot = self.table.get_entity(_PARTITION, "!dispatch-slot")
        slot["owner"] = "b" * 32
        self.assertTrue(self.stream._replace(slot))
        with self.assertRaises(RuntimeError):
            self.stream.recover_slot("b" * 32)
        self.assertTrue(self.stream.outbox.mark_interrupted_unknown(job["RowKey"], claim))
        self.assertTrue(self.stream.recover_slot("b" * 32))

    def test_timestamp_values_serialize_and_backward_time_is_rejected(self):
        self.stream.start(2700)
        _add_entity_properties(dict(self.stream.read()))
        self.now -= 1
        with self.assertRaises(ValueError):
            self.stream.tick()
        with self.assertRaises(ValueError):
            self.stream.stop()

    def test_duration_and_processing_bounds(self):
        for duration in (60, 2699, 3601, True):
            with self.assertRaises(ValueError):
                self.stream.start(duration)
        for maximum in (0, 17, True):
            with self.assertRaises(ValueError):
                self.stream.tick(maximum)

    def test_scheduler_advances_while_external_call_is_blocked(self):
        self.stream.start(2700)
        self.now += 30_000
        entered, release, advanced = threading.Event(), threading.Event(), threading.Event()
        original_tick = self.stream.tick

        def tick():
            result = original_tick()
            if self.stream.read()["processed"] >= 2:
                advanced.set()
            return result

        self.stream.tick = tick

        class Client:
            def invoke(inner, *args, **kwargs):
                entered.set()
                release.wait(5)
                return "completed response"

        scheduler = Scheduler(self.stream, Client(), interval_seconds=0.1)
        scheduler.start()
        try:
            self.assertTrue(entered.wait(5))
            self.now += 30_000
            self.assertTrue(advanced.wait(5))
            self.assertFalse(scheduler.close(timeout=0.01))
        finally:
            release.set()
            self.assertTrue(scheduler.close(timeout=5))
        self.assertEqual(scheduler.errors, [])


if __name__ == "__main__":
    unittest.main()
