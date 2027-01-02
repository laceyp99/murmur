from __future__ import annotations

import threading
from collections import deque
from queue import Empty, Queue
from typing import TYPE_CHECKING, Any, LiteralString

import numpy as np

from . import diagnostics
from .vad_audio import float32_to_pcm16
from .vad_config import SUPPORTED_VAD_SAMPLE_RATES, VADSettings
from .vad_segmenter import _create_vad
from .vad_types import AudioFrame, LiveSpeechSegment

if TYPE_CHECKING:
    from collections.abc import Callable


class LiveVADSegmentationWorker:
    """Consume recorder blocks in the background and emit sealed speech segments."""

    def __init__(
        self,
        settings: VADSettings | None = None,
        on_segment: Callable[[LiveSpeechSegment], None] | None = None,
        on_worker_degraded: Callable[[str], None] | None = None,
        vad: Any = None,
        queue_timeout_seconds: float = 0.1,
        **kwargs: int,
    ) -> None:
        if settings is not None and kwargs:
            raise ValueError(
                "Provide either settings or keyword VAD parameters, not both"
            )

        self.settings = settings or VADSettings(**kwargs)
        if self.settings.sample_rate not in SUPPORTED_VAD_SAMPLE_RATES:
            raise ValueError(
                "LiveVADSegmentationWorker requires a WebRTC-supported sample rate"
            )

        self.sample_rate = self.settings.sample_rate
        self.frame_samples = self.settings.frame_samples
        # Offline merges when the gap *after* both pads is <= the merge limit.
        # Keep one open segment until the next speech frame cannot join it.
        self._split_silence_samples = max(
            self.settings.silence_samples,
            self.settings.end_padding_samples
            + self.settings.merge_gap_samples
            + self.settings.start_padding_samples
            + 1,
        )
        self.on_segment = on_segment
        self.queue_timeout_seconds = queue_timeout_seconds
        self.on_worker_degraded = on_worker_degraded
        self._vad = vad or _create_vad(self.settings.aggressiveness)
        self._queue: Queue[np.ndarray | None] = Queue()
        self._thread: threading.Thread | None = None
        self._running = False
        self._state_lock = threading.RLock()
        self._cancelled = threading.Event()
        self._degraded = False
        self._last_error: str | None = None
        self._next_segment_id = 0
        self._processed_samples = 0
        self._pending_block = np.array([], dtype=np.float32)
        self._pre_speech_frames: deque[AudioFrame] = deque(
            maxlen=self.settings.start_padding_frames
        )
        self._current_audio: list[np.ndarray] = []
        self._segment_start = 0
        self._phrase_start: int | None = None
        self._last_speech_end = 0
        # End of the last phrase accepted into the open segment, before padding.
        self._accepted_speech_end: int | None = None

    def start(self) -> None:
        """Start the background segmentation worker."""
        if self._running or self.is_degraded():
            return

        self._running = True
        self._thread = threading.Thread(
            target=self._run,
            name="live-vad-segmentation",
            daemon=True,
        )
        self._thread.start()

    def submit_audio_block(self, audio_block: np.ndarray, *, copy: bool = True) -> None:
        """Queue a recorder block for background VAD processing."""
        if not self._running or self.is_degraded():
            return

        prepared_block = np.asarray(audio_block, dtype=np.float32).reshape(-1)
        if copy:
            prepared_block = prepared_block.copy()
        elif not prepared_block.flags.c_contiguous:
            prepared_block = np.ascontiguousarray(prepared_block)

        with self._state_lock:
            if not self._running or self._cancelled.is_set():
                return
            self._queue.put(prepared_block)

    def cancel(self) -> None:
        """Discard queued audio and skip the final speech flush without joining."""
        with self._state_lock:
            self._cancelled.set()
            self._running = False
            self._discard_queued_audio_blocks()
            self._queue.put(None)

    def stop(self) -> None:
        """Stop the worker and flush any pending speech segment."""
        with self._state_lock:
            if self._running:
                self._running = False
                self._queue.put(None)
        self._join_worker_thread()

    @property
    def processed_samples(self) -> int:
        """After stop, count all input samples including silence and the unpadded tail."""
        return self._processed_samples

    def is_degraded(self) -> bool:
        """Return whether live VAD has degraded for this worker."""
        with self._state_lock:
            return self._degraded

    def get_last_error(self) -> str | None:
        """Return the last content-safe live VAD degradation message."""
        with self._state_lock:
            return self._last_error

    def _run(self) -> None:
        while not self.is_degraded():
            try:
                audio_block = self._queue.get(timeout=self.queue_timeout_seconds)
            except Empty:
                # Only the stop marker orders the flush after all accepted blocks.
                continue

            if self._cancelled.is_set():
                self._clear_pending_audio_state()
                break

            if audio_block is None:
                try:
                    self._flush_pending_audio()
                except Exception as exc:
                    self._disable_after_worker_exception(exc)
                break

            try:
                self._process_block(audio_block)
            except Exception as exc:
                self._disable_after_worker_exception(exc)
                break

    def _flush_pending_audio(self) -> None:
        if self._pending_block.size > 0:
            frame_audio = np.zeros(self.frame_samples, dtype=np.float32)
            frame_audio[: self._pending_block.size] = self._pending_block
            frame = AudioFrame(
                start_sample=self._processed_samples,
                end_sample=self._processed_samples + self._pending_block.size,
                audio=frame_audio[: self._pending_block.size].copy(),
                pcm16=float32_to_pcm16(frame_audio),
            )
            self._processed_samples += self._pending_block.size
            self._pending_block = np.array([], dtype=np.float32)
            self._process_frame(frame)

        if self._phrase_start is not None:
            self._close_phrase(self._phrase_start)
        if self._accepted_speech_end is not None:
            self._seal_segment(self._accepted_speech_end)

    def _process_block(self, audio_block: np.ndarray) -> None:
        if audio_block.size == 0:
            return

        if self._pending_block.size == 0:
            buffered_audio = audio_block
        else:
            buffered_audio = np.concatenate((self._pending_block, audio_block))

        frame_count = buffered_audio.size // self.frame_samples
        consumed_samples = frame_count * self.frame_samples
        self._pending_block = buffered_audio[consumed_samples:].copy()

        for frame_index in range(frame_count):
            if self.is_degraded() or self._cancelled.is_set():
                break

            frame_start = frame_index * self.frame_samples
            frame_audio = buffered_audio[
                frame_start : frame_start + self.frame_samples
            ].copy()
            frame = AudioFrame(
                start_sample=self._processed_samples,
                end_sample=self._processed_samples + self.frame_samples,
                audio=frame_audio,
                pcm16=float32_to_pcm16(frame_audio),
            )
            self._processed_samples += self.frame_samples
            self._process_frame(frame)

    def _process_frame(self, frame: AudioFrame) -> None:
        is_speech = self._vad.is_speech(frame.pcm16, self.sample_rate)

        if is_speech:
            if self._phrase_start is None:
                self._phrase_start = max(
                    0, frame.start_sample - self.settings.start_padding_samples
                )
            if not self._current_audio:
                self._segment_start = self._phrase_start
                for leading in self._pre_speech_frames:
                    offset = max(0, self._segment_start - leading.start_sample)
                    self._current_audio.append(leading.audio[offset:])
            self._pre_speech_frames.clear()
            self._last_speech_end = frame.end_sample
        else:
            self._pre_speech_frames.append(frame)
            if not self._current_audio:
                return

        self._current_audio.append(frame.audio)
        if self._phrase_start is not None:
            if frame.end_sample - self._last_speech_end < self._split_silence_samples:
                return
            self._close_phrase(self._phrase_start)

        speech_end = self._accepted_speech_end
        if speech_end is not None and (
            self._padded_end(speech_end) - self._segment_start
            >= self.settings.group_samples
            or frame.end_sample - speech_end >= self.settings.group_max_pause_samples
        ):
            self._seal_segment(speech_end)

    def _padded_end(self, speech_end: int) -> int:
        return min(
            self._processed_samples, speech_end + self.settings.end_padding_samples
        )

    def _close_phrase(self, phrase_start: int) -> None:
        """Accept the finished phrase into the open segment unless it is too short."""
        self._phrase_start = None
        length = self._padded_end(self._last_speech_end) - phrase_start
        if length >= self.settings.min_segment_samples:
            self._accepted_speech_end = self._last_speech_end
        elif self._accepted_speech_end is None:
            self._current_audio = []

    def _seal_segment(self, speech_end: int) -> None:
        """Emit the open segment, ending after its last accepted phrase."""
        end = self._padded_end(speech_end)
        length = end - self._segment_start
        audio = self._current_audio
        self._current_audio = []
        self._accepted_speech_end = None
        if self._cancelled.is_set():
            return

        segment = LiveSpeechSegment(
            segment_id=self._next_segment_id,
            start_sample=self._segment_start,
            end_sample=end,
            sample_rate=self.sample_rate,
            audio=np.concatenate(audio)[:length],
        )
        self._next_segment_id += 1
        if self.on_segment is not None and not self._cancelled.is_set():
            try:
                self.on_segment(segment)
            except Exception as exc:
                self._disable_after_degradation(
                    "Live VAD segment callback failed. Live segmentation disabled.", exc
                )

    def _disable_after_degradation(
        self, message: LiteralString, exc: Exception
    ) -> None:
        should_notify = self._record_degradation(message)
        self._running = False
        self._clear_pending_audio_state()
        self._discard_queued_audio_blocks()

        if should_notify:
            diagnostics.warning(message, exception=exc)
            self._invoke_worker_degraded(message)

    def _disable_after_worker_exception(self, exc: Exception) -> None:
        self._disable_after_degradation(
            "Live VAD worker failed. Live segmentation disabled.", exc
        )

    def _record_degradation(self, message: str) -> bool:
        with self._state_lock:
            should_notify = not self._degraded
            self._degraded = True
            self._last_error = message

        return should_notify

    def _invoke_worker_degraded(self, message: str) -> None:
        if self.on_worker_degraded is None:
            return

        try:
            self.on_worker_degraded(message)
        except Exception as exc:
            diagnostics.warning("Live VAD degradation callback failed.", exception=exc)

    def _clear_pending_audio_state(self) -> None:
        self._pending_block = np.array([], dtype=np.float32)
        self._pre_speech_frames.clear()
        self._current_audio.clear()
        self._phrase_start = None
        self._accepted_speech_end = None

    def _discard_queued_audio_blocks(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except Empty:
                return

    def _join_worker_thread(self) -> None:
        if self._thread is None:
            return

        if self._thread is threading.current_thread():
            return

        self._thread.join()
        self._thread = None
