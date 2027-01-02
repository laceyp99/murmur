import pytest

from src.hotkey import HotkeyState, RecordingRequest
from src.recording_overlay import CANCELLED, CANCELLED_DONE
from src.session import Session, Stage, session_view


def make_session(*stages: Stage, committed: bool = True) -> Session:
    request = RecordingRequest()
    if committed:
        assert request.commit_capture()
    session = Session(1, request)
    for stage in stages:
        assert session.advance(stage)
    return session


def test_only_the_first_stop_claim_owns_finalization():
    session = make_session(Stage.RECORDING)

    assert session.capturing
    assert session.advance(Stage.FINALIZING)
    assert not session.capturing
    assert not session.advance(Stage.FINALIZING)


def test_delivery_closes_the_cancel_window():
    session = make_session(Stage.RECORDING, Stage.FINALIZING)

    assert session.cancellable
    assert session.advance(Stage.DELIVERING)
    assert not session.cancellable
    assert not session.advance(Stage.CANCELLING)


def test_cancel_closes_the_delivery_window():
    session = make_session(Stage.RECORDING, Stage.FINALIZING, Stage.CANCELLING)

    assert not session.advance(Stage.DELIVERING)
    assert not session.advance(Stage.FINALIZING)
    assert session.advance(Stage.DONE)


@pytest.mark.parametrize("ending", [Stage.DONE, Stage.FAILED])
def test_finished_session_rejects_every_late_move(ending):
    session = make_session(ending)

    assert session.finished
    assert not any(session.advance(stage) for stage in Stage)
    assert session.stage is ending


def test_cancelled_is_the_request_flag_shared_with_workers():
    session = make_session()

    session.cancelled.set()

    assert session.request.cancelled.is_set()


@pytest.mark.parametrize("committed", [True, False])
def test_only_a_captured_session_shows_the_cancelled_pill(committed):
    session = make_session(committed=committed)
    session.cancelled.set()

    session.advance(Stage.CANCELLING)
    cancelling = session_view(session)
    session.advance(Stage.DONE)
    done = session_view(session)

    assert (cancelling.tray, cancelling.hotkey) == ("Cancelled", HotkeyState.PROCESSING)
    assert (done.tray, done.hotkey) == ("Ready", HotkeyState.IDLE)
    assert cancelling.pill == ((CANCELLED, "") if committed else None)
    assert done.pill == ((CANCELLED_DONE, "") if committed else None)
