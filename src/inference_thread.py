"""One long-lived thread for Whisper model calls."""

import threading
from collections.abc import Callable
from concurrent.futures import Future
from functools import partial
from queue import SimpleQueue


class InferenceThread:
    """Run calls one at a time on a single thread, started on first use.

    PyTorch's OpenMP runtime gives each thread that runs model work its own team
    of worker threads, and keeps that team after the thread ends. Running the
    model on a new thread per recording would add a team every time.

    This is a daemon thread rather than a ThreadPoolExecutor because Python
    waits for executor threads at exit, even in the middle of a model call.
    """

    def __init__(self) -> None:
        self._jobs: SimpleQueue[Callable[[], None]] = SimpleQueue()
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def run[T](self, call: Callable[[], T]) -> T:
        """Wait for ``call`` to finish, then return its result or raise its error."""
        self._ensure_started()
        future: Future[T] = Future()
        self._jobs.put(partial(_complete, future, call))
        try:
            return future.result()
        finally:
            # A raised error's traceback holds this frame. Drop the future, which
            # holds the error, so the audio is freed without waiting for the GC.
            del future

    def _ensure_started(self) -> None:
        with self._start_lock:
            if self._thread is None:
                thread = threading.Thread(
                    target=_run_jobs,
                    args=(self._jobs,),
                    name="whisper-inference",
                    daemon=True,
                )
                thread.start()
                self._thread = thread


def _run_jobs(jobs: SimpleQueue[Callable[[], None]]) -> None:
    while True:
        # Bind no job to a local, which would keep its audio alive while idle.
        jobs.get()()


def _complete[T](future: Future[T], call: Callable[[], T]) -> None:
    """Hand the outcome of ``call`` to the waiting thread."""
    try:
        result = call()
    except BaseException as exc:
        future.set_exception(exc)
        del future  # Break the error -> traceback -> frame -> future cycle.
    else:
        future.set_result(result)
