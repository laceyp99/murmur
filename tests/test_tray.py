import builtins
import importlib
import sys
from types import SimpleNamespace

import pytest

import src
from src.tray import TrayManager


@pytest.fixture
def blocked_pystray(monkeypatch):
    original_import = builtins.__import__
    attempts = []

    def fake_import(name, *args, **kwargs):
        if name == "pystray" or name.startswith("pystray."):
            attempts.append(name)
            raise OSError('Bad display name ""')
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    return attempts


def test_src_main_imports_without_pystray_backend(monkeypatch, blocked_pystray):
    # Restore the original modules so entrypoint tests patch the same app they run.
    for name in ("main", "tray"):
        monkeypatch.delattr(src, name, raising=False)
        monkeypatch.delitem(sys.modules, f"src.{name}", raising=False)
    module = importlib.import_module("src.main")

    assert module.MurmurApp is not None
    assert blocked_pystray == []


def test_tray_run_noops_when_pystray_import_fails(blocked_pystray):
    tray = TrayManager()
    tray.run()

    assert blocked_pystray
    assert tray.icon is None


def test_tray_stop_before_run_prevents_icon_creation(blocked_pystray):
    tray = TrayManager()
    tray.stop()

    tray.run()

    assert blocked_pystray == []
    assert tray.icon is None


def test_tray_stop_during_startup_is_honored_when_backend_ready(monkeypatch):
    tray = TrayManager()
    stops = []

    class Icon:
        visible = False
        running = False

        def __init__(self, *args):
            pass

        def run(self, setup):
            tray.stop()
            assert stops == [False]
            self.running = True
            setup(self)
            assert not self.running

        def stop(self):
            stops.append(self.running)
            self.running = False

    class Menu:
        SEPARATOR = object()

        def __init__(self, *args):
            pass

    monkeypatch.setitem(
        sys.modules,
        "pystray",
        SimpleNamespace(Icon=Icon, Menu=Menu, MenuItem=lambda *a, **kw: None),
    )
    monkeypatch.setattr(tray, "_create_image", lambda: None)

    tray.run()

    assert stops == [False, True]
    assert tray.icon.visible is True


def test_on_settings_delegates_to_settings_gui(monkeypatch):
    show_calls = []
    monkeypatch.setitem(
        sys.modules,
        "src.settings_gui",
        SimpleNamespace(show_settings=lambda: show_calls.append(True)),
    )

    tray = TrayManager()
    tray._on_settings()
    tray._on_settings()

    assert show_calls == [True, True]


def test_cancel_runs_on_background_thread_only_when_enabled(monkeypatch):
    from src import tray as tray_module

    calls = []
    enabled = [False]
    threads = []
    monkeypatch.setattr(
        tray_module.threading,
        "Thread",
        lambda **kwargs: SimpleNamespace(start=lambda: threads.append(kwargs)),
    )
    tray = TrayManager(
        on_cancel_callback=lambda session: calls.append(session),
        get_cancel_session_callback=lambda: 7 if enabled[0] else None,
    )
    tray._on_cancel()
    assert threads == []
    enabled[0] = True
    assert tray._can_cancel() is True
    tray._on_cancel()
    assert calls == []
    assert threads[0]["daemon"] is True
    threads[0]["target"](*threads[0]["args"])
    assert calls == [7]


def test_tray_background_cancel_failure_omits_exception_contents(capsys):
    def fail(_session):
        raise ValueError("private transcript")

    TrayManager(on_cancel_callback=fail)._run_cancel(7)
    error = capsys.readouterr().out
    assert "ValueError" in error
    assert "private transcript" not in error


def test_tray_cancel_captures_session_before_background_dispatch(monkeypatch):
    from src import tray as tray_module

    session = [7]
    threads = []
    calls = []
    monkeypatch.setattr(
        tray_module.threading,
        "Thread",
        lambda **kw: SimpleNamespace(start=lambda: threads.append(kw)),
    )
    tray = TrayManager(
        on_cancel_callback=calls.append,
        get_cancel_session_callback=lambda: session[0],
    )
    tray._on_cancel()
    session[0] = 8
    threads[0]["target"](*threads[0]["args"])
    assert calls == [7]
    session[0] = None
    tray._on_cancel()
    assert len(threads) == 1


@pytest.mark.parametrize("restarting", [True, False])
def test_restart_to_update_stops_tray_only_when_restart_begins(restarting):
    stopped = []
    tray = TrayManager(on_update_callback=lambda: restarting)

    tray._on_update(SimpleNamespace(stop=lambda: stopped.append(True)), None)

    assert stopped == ([True] if restarting else [])


def test_restart_to_update_is_hidden_until_a_release_downloads(monkeypatch):
    from src import tray as tray_module

    pending = [None]
    monkeypatch.setattr(tray_module.updater, "pending_update", lambda: pending[0])
    tray = TrayManager(on_update_callback=lambda: True)

    assert tray._has_update() is False
    pending[0] = object()
    assert tray._has_update() is True
