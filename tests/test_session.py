import pytest

from src.hotkey import RecordingRequest
from src.session import Session, Stage


def make_session() -> Session:
    request = RecordingRequest()
    assert request.commit_capture()
    return Session(1, request)


def test_only_the_first_stop_claim_owns_finalization():
    session = make_session()

    assert session.claim_stop()
    assert not session.claim_stop()
    assert session.stage is Stage.STOPPING


@pytest.mark.parametrize("claim_stop_first", [False, True])
def test_delivery_claim_closes_the_cancel_window(claim_stop_first):
    session = make_session()
    if claim_stop_first:
        session.claim_stop()

    assert session.cancellable
    assert session.claim_delivery()
    assert not session.cancellable
    assert not session.claim_delivery()
    assert not session.claim_stop()


def test_finished_session_rejects_every_late_claim():
    session = make_session()
    session.finish()

    assert not session.cancellable
    assert not session.claim_stop()
    assert not session.claim_delivery()


def test_cancelled_is_the_request_flag_shared_with_workers():
    session = make_session()

    session.cancelled.set()

    assert session.request.cancelled.is_set()
