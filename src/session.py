"""Per-attempt dictation lifecycle state, and how each stage looks to the user."""

import enum
import threading
from typing import TYPE_CHECKING, NamedTuple

from .hotkey import HotkeyState, RecordingRequest
from .recording_overlay import (
    CANCELLED,
    CANCELLED_DONE,
    ERROR,
    PROCESSING,
    PROCESSING_TRANSCRIBING,
    RECORDING,
)

if TYPE_CHECKING:
    from .usage_stats import SessionCollector

OVERLAY_START_FAILED = "Couldn't start recording"


class Stage(enum.Enum):
    """Where an accepted attempt is. Stages only move forward."""

    # The microphone is opening.
    PREPARING = "preparing"
    # Capture is running and the user has been told so.
    RECORDING = "recording"
    # One stop path owns finalization. Cancel still applies.
    FINALIZING = "finalizing"
    # The user or Exit discarded the attempt; its stop owner is tearing down.
    CANCELLING = "cancelling"
    # Clipboard and logging output began. Cancel no longer applies.
    DELIVERING = "delivering"
    # Torn down. Every late callback for this attempt is stale.
    DONE = "done"
    # The microphone never opened. Torn down like DONE.
    FAILED = "failed"


_CAPTURING = frozenset({Stage.PREPARING, Stage.RECORDING})
_NEXT_STAGES: dict[Stage, frozenset[Stage]] = {
    # Any stop path can claim the gap between capture starting and its cue.
    Stage.PREPARING: frozenset(
        {
            Stage.RECORDING,
            Stage.FINALIZING,
            Stage.CANCELLING,
            Stage.DONE,
            Stage.FAILED,
        }
    ),
    Stage.RECORDING: frozenset({Stage.FINALIZING, Stage.CANCELLING}),
    Stage.FINALIZING: frozenset({Stage.CANCELLING, Stage.DELIVERING, Stage.DONE}),
    Stage.CANCELLING: frozenset({Stage.DONE}),
    Stage.DELIVERING: frozenset({Stage.DONE}),
    Stage.DONE: frozenset(),
    Stage.FAILED: frozenset(),
}


class Session:
    """One accepted dictation attempt, from startup through teardown.

    MurmurApp makes every stage change through `_move_session`, which holds its
    recording stop lock, so a claim and the UI feedback that goes with it stay
    one atomic step. A new attempt gets a new Session, so it cannot inherit
    stale flags.
    """

    def __init__(self, session_id: int, request: RecordingRequest) -> None:
        # Increases per attempt; the overlay uses it to drop late older requests.
        self.id = session_id
        self.request = request
        self.stage = Stage.PREPARING
        self.stats: SessionCollector | None = None
        self.capture_error = False
        self.live_degraded_reason: str | None = None
        self.limit_stop_started = False
        # Set when the duration cap, not the user, stopped capture.
        self.limit_stop_seconds: float | None = None
        # Source app id of the media this attempt paused, if any.
        self.paused_media_source: str | None = None

    @property
    def cancelled(self) -> threading.Event:
        """Shared with live workers and transcription; set by stop or cancel."""
        return self.request.cancelled

    @property
    def capturing(self) -> bool:
        """Whether no stop path has claimed this attempt yet."""
        return self.stage in _CAPTURING

    @property
    def cancellable(self) -> bool:
        """Whether cancel or Exit can still discard this attempt's output."""
        return Stage.CANCELLING in _NEXT_STAGES[self.stage]

    @property
    def finished(self) -> bool:
        """Whether this attempt is torn down."""
        return not _NEXT_STAGES[self.stage]

    def advance(self, stage: Stage) -> bool:
        """Move to `stage`, or return False if this attempt is already past it."""
        if stage not in _NEXT_STAGES[self.stage]:
            return False
        self.stage = stage
        return True


class SessionView(NamedTuple):
    """What the tray, hotkey and pill show. None leaves that one unchanged."""

    tray: str | None = None
    hotkey: HotkeyState | None = None
    # Overlay state and message.
    pill: tuple[str, str] | None = None


def session_view(session: Session) -> SessionView:
    """Describe the session's current stage for every surface at once."""
    # An attempt that never captured shows no pill, because a cancel would not clear it.
    captured = session.request.capture_committed
    match session.stage:
        case Stage.PREPARING:
            # The hotkey manager locked itself when it accepted the press.
            return SessionView(tray="Preparing...")
        case Stage.RECORDING:
            return SessionView(tray="Recording...", pill=(RECORDING, ""))
        case Stage.FINALIZING:
            return SessionView(
                "Microphone error" if session.capture_error else "Finalizing...",
                HotkeyState.PROCESSING,
                (PROCESSING, PROCESSING_TRANSCRIBING) if captured else None,
            )
        case Stage.CANCELLING:
            return SessionView(
                "Cancelled",
                HotkeyState.PROCESSING,
                (CANCELLED, "") if captured else None,
            )
        case Stage.DELIVERING:
            # Still finalizing to the user; the pill reports the result next.
            return SessionView()
        case Stage.DONE:
            discarded = captured and session.cancelled.is_set()
            return SessionView(
                "Ready", HotkeyState.IDLE, (CANCELLED_DONE, "") if discarded else None
            )
        case Stage.FAILED:
            return SessionView("Error", HotkeyState.IDLE, (ERROR, OVERLAY_START_FAILED))
