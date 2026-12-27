from threading import Event
from types import SimpleNamespace

import pytest

from src.observations import emit_observation, observe_transcription
from src.transcription_live import LiveTranscriptionWorker, TranscriptAccumulator


class FakeLiveTranscriber:
    def __init__(self, responses):
        self._responses = dict(responses)
        self.calls = []

    def transcribe_segment(self, segment):
        self.calls.append(segment.segment_id)
        response = self._responses[segment.segment_id]
        if isinstance(response, list):
            response = response.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_segment(segment_id, duration=20.0):
    """Build a segment too long to share a Whisper call unless a test shortens it."""
    return SimpleNamespace(
        segment_id=segment_id, audio=[], sample_rate=16000, duration=duration
    )


def test_worker_installs_observer_in_thread_for_each_retry():
    class ObservedTranscriber:
        attempts = 0

        def transcribe_segment(self, segment):
            self.attempts += 1
            failed = self.attempts == 1
            emit_observation(
                outcome="failed" if failed else "success",
                seconds=0.25,
                code="whisper_failed" if failed else "whisper_completed",
                category="error" if failed else "success",
            )
            if failed:
                raise RuntimeError("private dictated sentence")
            return "private dictated sentence"

    events, outer = [], []
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(
        ObservedTranscriber(), accumulator, observer=events.append
    )
    with observe_transcription(outer.append):
        worker.start()
        worker.submit_segment(make_segment(0))
        worker.stop()
    assert accumulator.get_text() == "private dictated sentence"
    assert [event["outcome"] for event in events] == ["failed", "success"]
    assert all(event["stage"] == "whisper_live" for event in events)
    assert "private" not in repr(events)
    assert outer == []
    assert not worker.has_failures


def test_worker_observer_failure_does_not_cause_retry():
    class ObservedTranscriber:
        calls = 0

        def transcribe_segment(self, segment):
            self.calls += 1
            emit_observation(
                outcome="success",
                seconds=0.1,
                code="whisper_completed",
                category="success",
            )
            return "hello"

    def broken(event):
        raise RuntimeError("observer failure")

    transcriber = ObservedTranscriber()
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(transcriber, accumulator, observer=broken)
    worker.start()
    worker.submit_segment(make_segment(0))
    worker.stop()
    assert transcriber.calls == 1
    assert accumulator.get_text() == "hello"
    assert not worker.has_failures


@pytest.mark.parametrize("raises", [False, True])
def test_cancel_drops_queue_and_late_result_without_retry_or_callbacks(raises):
    entered = Event()
    release = Event()
    calls = []
    callbacks = []

    class BlockingTranscriber:
        def transcribe_segment(self, segment):
            calls.append(segment.segment_id)
            entered.set()
            assert release.wait(timeout=2.0)
            if raises:
                raise RuntimeError("late failure")
            return "late result"

    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(
        transcriber=BlockingTranscriber(),
        accumulator=accumulator,
        on_segment_transcribed=lambda chunk: callbacks.append("transcribed"),
        on_chunk_appended=lambda chunk, text: callbacks.append("appended"),
        on_segment_failed=lambda *args: callbacks.append("failed"),
        on_worker_degraded=lambda message: callbacks.append("degraded"),
        max_segment_retries=2,
    )
    worker.start()
    try:
        worker.submit_segment(make_segment(0))
        assert entered.wait(timeout=2.0)
        worker.submit_segment(make_segment(1))
        worker.cancel()
        worker.submit_segment(make_segment(2))
        assert worker._thread.is_alive()
        assert calls == [0]
    finally:
        release.set()
        worker.stop()

    assert worker._thread is None
    assert calls == [0]
    assert callbacks == []
    assert accumulator.get_text() == ""
    assert worker.failure_count == 0
    assert worker.is_degraded() is False


def test_transcript_accumulator_returns_text_in_segment_order():
    accumulator = TranscriptAccumulator()

    accumulator.add_chunk(
        SimpleNamespace(segment_id=2, text="third", latency_seconds=0.1)
    )
    accumulator.add_chunk(
        SimpleNamespace(segment_id=0, text="first", latency_seconds=0.1)
    )
    accumulator.add_chunk(
        SimpleNamespace(segment_id=1, text="second", latency_seconds=0.1)
    )

    assert [chunk.segment_id for chunk in accumulator.ordered_chunks()] == [0, 1, 2]
    assert accumulator.get_text() == "first second third"


def test_transcript_accumulator_summarizes_contributing_chunk_latency():
    accumulator = TranscriptAccumulator()

    accumulator.add_chunk(
        SimpleNamespace(segment_id=2, text="third", latency_seconds=0.6)
    )
    accumulator.add_chunk(
        SimpleNamespace(segment_id=0, text="first", latency_seconds=0.1)
    )
    accumulator.add_chunk(SimpleNamespace(segment_id=1, text="", latency_seconds=99.0))

    metrics = accumulator.get_metrics()

    assert metrics.segment_count == 2
    assert metrics.latency_avg_seconds == 0.35
    assert metrics.latency_max_seconds == 0.6


def test_transcript_accumulator_returns_empty_metrics_without_contributing_chunks():
    accumulator = TranscriptAccumulator()

    accumulator.add_chunk(SimpleNamespace(segment_id=0, text="", latency_seconds=99.0))

    metrics = accumulator.get_metrics()

    assert metrics.segment_count == 0
    assert metrics.latency_avg_seconds is None
    assert metrics.latency_max_seconds is None


def test_live_transcription_worker_processes_segments_serially_and_appends_in_order():
    queued_ids = []
    transcribed_ids = []
    appended_text = []
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(
        transcriber=FakeLiveTranscriber({0: "first", 1: "second"}),
        accumulator=accumulator,
        on_segment_queued=lambda segment: queued_ids.append(segment.segment_id),
        on_segment_transcribed=lambda chunk: transcribed_ids.append(chunk.segment_id),
        on_chunk_appended=lambda chunk, text: appended_text.append(
            (chunk.segment_id, text)
        ),
    )

    worker.start()
    worker.submit_segment(make_segment(0))
    worker.submit_segment(make_segment(1))
    worker.stop()

    assert queued_ids == [0, 1]
    assert transcribed_ids == [0, 1]
    assert accumulator.get_text() == "first second"
    assert appended_text == [(0, "first"), (1, "first second")]


def test_live_transcription_worker_skips_empty_transcript_appends():
    appended_text = []
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(
        transcriber=FakeLiveTranscriber({0: "", 1: "next"}),
        accumulator=accumulator,
        on_chunk_appended=lambda chunk, text: appended_text.append(
            (chunk.segment_id, text)
        ),
    )

    worker.start()
    worker.submit_segment(make_segment(0))
    worker.submit_segment(make_segment(1))
    worker.stop()

    assert accumulator.get_text() == "next"
    assert appended_text == [(1, "next")]


def test_live_transcription_worker_retries_failed_segment_and_continues_processing(
    capsys,
):
    failed_segments = []
    degraded_messages = []
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(
        transcriber=FakeLiveTranscriber(
            {
                0: [RuntimeError("boom"), RuntimeError("boom again")],
                1: "next",
            }
        ),
        accumulator=accumulator,
        on_segment_failed=lambda segment, exc, attempts: failed_segments.append(
            (segment.segment_id, str(exc), attempts)
        ),
        on_worker_degraded=degraded_messages.append,
        max_segment_retries=1,
    )

    worker.start()
    worker.submit_segment(make_segment(0))
    worker.submit_segment(make_segment(1))
    worker.stop()

    assert worker.is_degraded() is True
    assert worker.failure_count == 1
    assert worker.get_last_error() == (
        "Live transcription failed for segment 0 after 2 attempts."
    )
    assert accumulator.get_text() == "next"
    assert worker.transcriber.calls == [0, 0, 1]
    assert failed_segments == [(0, "boom again", 2)]
    assert degraded_messages == [
        "Live transcription failed for segment 0 after 2 attempts."
    ]
    stdout = capsys.readouterr().out
    assert "boom" not in stdout
    assert "boom again" not in stdout


def test_live_transcription_worker_recovers_from_temporary_chunk_callback_failure(
    capsys,
):
    appended_chunk_ids = []
    appended_text = []
    accumulator = TranscriptAccumulator()

    def temporarily_failing_chunk_callback(chunk, text):
        appended_chunk_ids.append(chunk.segment_id)
        if chunk.segment_id == 0:
            raise RuntimeError("chunk callback broke")
        appended_text.append(text)

    worker = LiveTranscriptionWorker(
        transcriber=FakeLiveTranscriber({0: "first", 1: "second"}),
        accumulator=accumulator,
        on_chunk_appended=temporarily_failing_chunk_callback,
    )

    worker.start()
    worker.submit_segment(make_segment(0))
    worker.submit_segment(make_segment(1))
    worker.stop()

    assert worker.is_degraded() is False
    assert accumulator.get_text() == "first second"
    assert appended_chunk_ids == [0, 1]
    assert appended_text == ["first second"]
    stdout = capsys.readouterr().out
    assert "chunk callback broke" not in stdout


class GatedTranscriber:
    """Hold the first call open so later segments wait, then record every call."""

    def __init__(self, fail_ids=(), merged_result="text"):
        self.entered = Event()
        self.release = Event()
        self.calls = []
        self._fail_ids = fail_ids
        self._merged_result = merged_result

    def transcribe_segment(self, segment):
        self.calls.append(segment.segment_id)
        if len(self.calls) == 1:
            self.entered.set()
            assert self.release.wait(timeout=2.0)
        if segment.segment_id in self._fail_ids:
            raise RuntimeError("private words")
        return f"text-{segment.segment_id}"

    def transcribe_merged(self, segments):
        ids = [segment.segment_id for segment in segments]
        self.calls.append(ids)
        if any(segment_id in self._fail_ids for segment_id in ids):
            raise RuntimeError("private words")
        if self._merged_result is None:
            return None
        return " ".join(f"text-{segment_id}" for segment_id in ids)


def run_with_backlog(transcriber, waiting, **callbacks):
    """Queue ``waiting`` behind a busy call, then stop and drain the worker."""
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(transcriber, accumulator, **callbacks)
    worker.start()
    worker.submit_segment(make_segment(0))
    assert transcriber.entered.wait(timeout=2.0)
    for segment in waiting:
        worker.submit_segment(segment)
    transcriber.release.set()
    worker.stop()
    return worker, accumulator


def test_waiting_segments_share_calls_that_fit_one_whisper_window():
    queued, transcribed = [], []
    transcriber = GatedTranscriber()

    _, accumulator = run_with_backlog(
        transcriber,
        [make_segment(index, duration=9.0) for index in range(1, 6)],
        on_segment_queued=lambda segment: queued.append(segment.segment_id),
        on_segment_transcribed=lambda chunk: transcribed.append(chunk.segment_id),
    )

    assert transcriber.calls == [0, [1, 2, 3], [4, 5]]
    assert queued == [0, 1, 2, 3, 4, 5]
    assert transcribed == [0, 1, 4]
    assert accumulator.get_text() == "text-0 text-1 text-2 text-3 text-4 text-5"


def test_failed_merged_call_blames_only_the_bad_segment():
    failed = []
    transcriber = GatedTranscriber(fail_ids=[2])

    worker, accumulator = run_with_backlog(
        transcriber,
        [make_segment(index, duration=2.0) for index in (1, 2, 3)],
        on_segment_failed=lambda segment, exc, attempts: failed.append(
            (segment.segment_id, attempts)
        ),
    )

    assert transcriber.calls == [0, [1, 2, 3], 1, 2, 2, 3]
    assert accumulator.get_text() == "text-0 text-1 text-3"
    assert failed == [(2, 2)]
    assert worker.failure_count == 1


def test_incomplete_merged_result_is_redone_one_segment_at_a_time():
    transcriber = GatedTranscriber(merged_result=None)

    worker, accumulator = run_with_backlog(
        transcriber, [make_segment(1, duration=2.0), make_segment(2, duration=2.0)]
    )

    assert transcriber.calls == [0, [1, 2], 1, 2]
    assert accumulator.get_text() == "text-0 text-1 text-2"
    assert not worker.is_degraded()


@pytest.mark.parametrize("fail_ids", [[], [2]])
def test_cancel_during_merged_call_drops_the_whole_group(fail_ids):
    class CancellingTranscriber(GatedTranscriber):
        def transcribe_merged(self, segments):
            worker.cancel()
            return super().transcribe_merged(segments)

    transcriber = CancellingTranscriber(fail_ids=fail_ids)
    accumulator = TranscriptAccumulator()
    worker = LiveTranscriptionWorker(transcriber, accumulator)
    worker.start()
    worker.submit_segment(make_segment(0))
    assert transcriber.entered.wait(timeout=2.0)
    worker.submit_segment(make_segment(1, duration=2.0))
    worker.submit_segment(make_segment(2, duration=2.0))
    transcriber.release.set()
    worker.stop()

    assert transcriber.calls == [0, [1, 2]]
    assert accumulator.get_text() == "text-0"
    assert not worker.is_degraded()
