import asyncio
import subprocess
import sys
import textwrap
import threading
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from src.media_control import MediaController

PLAYING = "playing"
PAUSED = "paused"


class FakeSession:
    def __init__(self, source_id, status=PLAYING):
        self.source_app_user_model_id = source_id
        self.status = status
        self.calls = []

    def get_playback_info(self):
        return SimpleNamespace(playback_status=self.status)

    async def try_pause_async(self):
        self.calls.append("pause")
        self.status = PAUSED
        return True

    async def try_play_async(self):
        self.calls.append("play")
        self.status = PLAYING
        return True


class FakeManager:
    """Stands in for the GSMTC session manager; tests switch `current` freely."""

    def __init__(self, *sessions):
        self.sessions = list(sessions)
        self.current = sessions[0] if sessions else None

    def get_current_session(self):
        return self.current

    def get_sessions(self):
        return list(self.sessions)


@pytest.fixture
def media(monkeypatch):
    """Install a fake WinRT media module and return a holder for its manager."""
    holder = SimpleNamespace(manager=None)

    async def request_async():
        return holder.manager

    module = ModuleType("winrt.windows.media.control")
    module.GlobalSystemMediaTransportControlsSessionManager = SimpleNamespace(
        request_async=request_async
    )
    module.GlobalSystemMediaTransportControlsSessionPlaybackStatus = SimpleNamespace(
        PLAYING=PLAYING, PAUSED=PAUSED
    )
    monkeypatch.setitem(sys.modules, "winrt.windows.media.control", module)
    controller = MediaController()
    controller._available = True
    holder.controller = controller
    return holder


def test_resume_targets_paused_app_after_current_session_switches(media):
    spotify, browser = FakeSession("Spotify"), FakeSession("Chrome")
    media.manager = FakeManager(spotify, browser)

    assert media.controller.pause() == "Spotify"
    media.manager.current = browser

    assert media.controller.play("Spotify") is True
    assert spotify.calls == ["pause", "play"]
    assert browser.calls == []


def test_resume_prefers_current_session_among_same_app_sessions(media):
    first_tab = FakeSession("Chrome", PAUSED)
    second_tab = FakeSession("Chrome", PAUSED)
    media.manager = FakeManager(first_tab, second_tab)
    media.manager.current = second_tab

    assert media.controller.play("Chrome") is True
    assert first_tab.calls == []
    assert second_tab.calls == ["play"]


def test_resume_skips_when_paused_app_closed(media):
    spotify, browser = FakeSession("Spotify"), FakeSession("Chrome", PAUSED)
    media.manager = FakeManager(spotify, browser)
    assert media.controller.pause() == "Spotify"
    media.manager.current = browser
    media.manager.sessions.remove(spotify)

    assert media.controller.play("Spotify") is True
    assert browser.calls == []


def test_resume_plays_app_whose_status_has_not_updated_yet(media):
    spotify, browser = FakeSession("Spotify"), FakeSession("Chrome", PAUSED)
    media.manager = FakeManager(spotify, browser)
    assert media.controller.pause() == "Spotify"
    # Stop right after pause: the app still reports PLAYING.
    spotify.status = PLAYING
    media.manager.current = browser

    assert media.controller.play("Spotify") is True
    assert spotify.calls == ["pause", "play"]
    assert browser.calls == []


def test_unavailable_manager_reports_failure(media):
    media.manager = None

    assert media.controller.pause() is None
    assert media.controller.play("Spotify") is False


def test_failed_pause_returns_no_source(media):
    session = FakeSession("Spotify")

    async def refuse_pause():
        return False

    session.try_pause_async = refuse_pause
    media.manager = FakeManager(session)

    assert media.controller.pause() is None


def test_timed_out_operation_is_cancelled(media):
    cancelled = threading.Event()

    async def blocked_request():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    module = sys.modules["winrt.windows.media.control"]
    module.GlobalSystemMediaTransportControlsSessionManager.request_async = (
        blocked_request
    )
    controller = MediaController(timeout=0.05)
    controller._available = True

    assert controller.pause() is None
    assert cancelled.wait(timeout=2)


def test_stuck_operation_does_not_block_process_exit():
    # The loop thread itself is blocked, so cancellation cannot free it.
    script = textwrap.dedent(
        """
        import sys, threading
        from types import ModuleType, SimpleNamespace

        async def stuck():
            threading.Event().wait()

        module = ModuleType("winrt.windows.media.control")
        module.GlobalSystemMediaTransportControlsSessionManager = SimpleNamespace(
            request_async=stuck
        )
        sys.modules["winrt.windows.media.control"] = module

        from src.media_control import MediaController

        controller = MediaController(timeout=0.05)
        controller._available = True
        assert controller.pause() is None
        """
    )
    repo_root = Path(__file__).resolve().parents[1]

    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, timeout=30
    )

    assert completed.returncode == 0
