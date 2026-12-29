import sys
from pathlib import Path
from queue import Empty, Queue
from threading import Event

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def isolate_autostart_registry(monkeypatch):
    """Require tests to opt into a fake registry rather than changing Windows."""
    monkeypatch.setattr("src.autostart.winreg", None)


@pytest.fixture
def timeout_during_stop() -> Queue:
    """Delay delivery of an idle timeout until stop has queued its marker."""
    stopped = Event()

    class StopQueue(Queue):
        timed_out = Event()
        first_read = True

        def get(self, block: bool = True, timeout: float | None = None) -> object:
            if self.first_read:
                self.first_read = False
                return super().get(timeout=2)
            if not self.timed_out.is_set():
                self.timed_out.set()
                assert stopped.wait(2)
                raise Empty
            return super().get(block, timeout)

        def put(
            self, item: object, block: bool = True, timeout: float | None = None
        ) -> None:
            super().put(item, block, timeout)
            if item is None:
                stopped.set()

    return StopQueue()
