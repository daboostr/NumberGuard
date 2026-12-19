"""Small synthetic stream interface for callers such as a future dashboard."""

from src.contracts import PhoneSnapshot, StreamFeedEvent, StreamStatus
from src.simulation.stream import NoStreamRunError, SyntheticCarrierStream


class StreamService:
    """Operate an existing fixture; data and event cursors are local to its database.

    Lists and status advance the stream when polled. Events span retained runs;
    number snapshots and status describe the latest run. Event and snapshot
    evidence values are sequence numbers within their run, not feed cursor IDs.
    Before the first run, status is idle with no run-specific values and lists
    are empty; stop raises ValueError. SQLite and clock failures propagate.
    """

    def __init__(self, path, *, cadence_seconds=30, seed=44, clock=None):
        self._stream = SyntheticCarrierStream(path, clock=clock)
        self._cadence = cadence_seconds
        self._seed = seed

    def start(self, duration_seconds=None) -> StreamStatus:
        """Start a run; None selects 3000 seconds. Cadence must fit the duration."""
        duration = 3000 if duration_seconds is None else duration_seconds
        return self._stream.start(
            duration_seconds=duration, cadence_seconds=self._cadence, seed=self._seed
        )

    def stop(self) -> StreamStatus:
        return self._stream.stop()

    def status(self) -> StreamStatus:
        try:
            return self._stream.status()
        except NoStreamRunError:
            return StreamStatus(None, "idle", None, 0, None, None, None)

    def list_events(self, after_id=0) -> list[StreamFeedEvent]:
        """Return all retained events with ID strictly greater than after_id."""
        try:
            return self._stream.list_feed_events(after_id)
        except NoStreamRunError:
            return []

    def list_numbers(self) -> list[PhoneSnapshot]:
        try:
            return self._stream.list_phone_snapshots()
        except NoStreamRunError:
            return []

    def close(self) -> None:
        self._stream.close()
