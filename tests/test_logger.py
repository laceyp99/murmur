import errno
import json
import threading
import wave
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import src.logger as logger_module
from src.audio import AudioData
from src.llm_postprocess import CLEANUP_VERSION
from src.logger import DataLogger


class FakeConfig:
    enable_logging = True


def make_audio_data():
    return AudioData(
        audio=np.zeros(1600, dtype=np.float32),
        sample_rate=16000,
        duration=0.1,
    )


def read_single_entry(log_dir):
    [entry_line] = (
        (log_dir / "transcriptions.jsonl").read_text(encoding="utf-8").splitlines()
    )
    return json.loads(entry_line)


def test_data_logger_writes_ollama_cleanup_pair(monkeypatch, tmp_path):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    data_logger = DataLogger(log_dir=tmp_path)

    data_logger.log(
        make_audio_data(),
        "Hello, world.",
        cleanup_input="hello world",
        cleanup_status="success",
        cleanup_model="cleanup-model",
        session_id="session-1",
    )

    entry = read_single_entry(tmp_path)
    assert entry == {
        "session_id": "session-1",
        "audio_file": entry["audio_file"],
        "cleanup_input": "hello world",
        "transcription": "Hello, world.",
        "cleanup_status": "success",
        "cleanup_model": "cleanup-model",
        "cleanup_version": CLEANUP_VERSION,
    }
    with wave.open(str(tmp_path / "audio" / entry["audio_file"]), "rb") as clip:
        assert clip.getframerate() == 16000
        assert clip.getnframes() == 1600


def test_training_write_failure_omits_private_data(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    data_logger = DataLogger(log_dir=tmp_path)

    def fail(output, audio):
        output.write(b"partial audio")
        raise OSError(f"private audio at {output.name}")

    monkeypatch.setattr(data_logger, "_save_wav", fail)
    assert data_logger.log(make_audio_data(), "private dictation") is None
    output = capsys.readouterr().out
    assert "Failed to save training data. exception=OSError" in output
    assert "private" not in output
    assert str(tmp_path) not in output
    assert not list(data_logger.audio_dir.glob("*.wav"))


def use_distinct_save_times(monkeypatch):
    # Back-to-back saves can share a Windows clock tick and thus a WAV filename.
    times = (datetime(2026, 1, 1, 12, 0, second, tzinfo=UTC) for second in range(60))
    monkeypatch.setattr(logger_module, "datetime", SimpleNamespace(now=times.__next__))


def test_save_after_truncated_metadata_starts_a_new_row(monkeypatch, tmp_path):
    use_distinct_save_times(monkeypatch)
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    logger = DataLogger(tmp_path)
    truncated = b'{"transcription":"\xc3'
    logger.metadata_file.write_bytes(truncated)

    assert logger.log(make_audio_data(), "Café") is not None
    assert logger.log(make_audio_data(), "Next") is not None

    damaged, first, second = logger.metadata_file.read_bytes().splitlines()
    assert damaged == truncated
    assert json.loads(first)["transcription"] == "Café"
    assert json.loads(second)["transcription"] == "Next"


def test_disk_full_mid_row_preserves_previous_record_and_allows_retry(
    monkeypatch, tmp_path, capsys
):
    use_distinct_save_times(monkeypatch)
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    logger = DataLogger(tmp_path)
    previous = logger.log(make_audio_data(), "previous")
    wav = logger.audio_dir / previous.audio_file
    audio = wav.read_bytes()
    history = logger.metadata_file.read_bytes()
    original_open = Path.open

    def open_with_disk_limit(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path == logger.metadata_file:
            write = stream.write

            def partial_write(row):
                write(row[: len(row) // 2])
                stream.flush()
                raise OSError(errno.ENOSPC, "disk full", str(path))

            stream.write = partial_write
        return stream

    with monkeypatch.context() as disk:
        disk.setattr(Path, "open", open_with_disk_limit)
        assert logger.log(make_audio_data(), "private dictation") is None

    assert list(logger.audio_dir.iterdir()) == [wav]
    assert wav.read_bytes() == audio
    damaged = logger.metadata_file.read_bytes()
    assert damaged.startswith(history + b"{")
    assert not damaged.endswith(b"\n")
    output = capsys.readouterr().out
    assert "Failed to save training data" in output
    assert "private dictation" not in output
    assert str(tmp_path) not in output

    retry = logger.log(make_audio_data(), "recovered")
    assert (logger.audio_dir / retry.audio_file).is_file()
    last = json.loads(logger.metadata_file.read_bytes().splitlines()[-1])
    assert last["transcription"] == "recovered"
    assert last["audio_file"] == retry.audio_file


def test_failed_metadata_append_removes_only_new_wav(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    logger = DataLogger(tmp_path)
    logger.audio_dir.mkdir()
    previous = logger.audio_dir / "previous.wav"
    previous.write_bytes(b"preserve")
    logger.metadata_file.mkdir()  # Opening the JSONL for append will fail on any OS.

    assert logger.log(make_audio_data(), "private dictation") is None

    assert list(logger.audio_dir.iterdir()) == [previous]
    assert previous.read_bytes() == b"preserve"
    output = capsys.readouterr().out
    assert "Failed to save training data" in output
    assert "private dictation" not in output
    assert str(tmp_path) not in output


def test_failed_wav_rollback_warns_without_disclosing_path(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    logger = DataLogger(tmp_path)
    logger.metadata_file.mkdir()

    def deny_delete(path, **kwargs):
        raise PermissionError(f"private recording at {path}")

    monkeypatch.setattr(Path, "unlink", deny_delete)
    assert logger.log(make_audio_data(), "private dictation") is None

    output = capsys.readouterr().out
    assert "Could not remove incomplete training audio." in output
    assert "private" not in output
    assert str(tmp_path) not in output


def test_timestamp_collision_preserves_existing_record(monkeypatch, tmp_path):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    now = datetime.now(UTC)
    monkeypatch.setattr(logger_module, "datetime", SimpleNamespace(now=lambda: now))
    logger = DataLogger(tmp_path)
    original = logger.log(make_audio_data(), "first")
    path = logger.audio_dir / original.audio_file
    contents = path.read_bytes()
    second = make_audio_data()
    second.audio.fill(0.5)

    logger.log(second, "second")

    assert path.read_bytes() == contents
    assert read_single_entry(tmp_path)["transcription"] == "first"


def test_data_logger_omits_cleanup_labels_when_ollama_off(monkeypatch, tmp_path):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    data_logger = DataLogger(log_dir=tmp_path)

    data_logger.log(
        make_audio_data(),
        "Hello world.",
        cleanup_input="Hello world.",
        cleanup_status="off",
    )

    entry = read_single_entry(tmp_path)
    assert entry["session_id"] is None
    assert entry["cleanup_status"] == "off"
    assert entry["cleanup_model"] is None
    assert entry["cleanup_version"] is None


def test_storage_summary_counts_existing_logged_files_without_creating_dir(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    log_dir = tmp_path / "training_data"
    data_logger = DataLogger(log_dir=log_dir)

    empty_summary = data_logger.get_storage_summary()

    assert empty_summary.file_count == 0
    assert empty_summary.total_bytes == 0
    assert not log_dir.exists()

    audio_dir = log_dir / "audio"
    audio_dir.mkdir(parents=True)
    (audio_dir / "sample.wav").write_bytes(b"12345")
    (log_dir / "transcriptions.jsonl").write_text("{}", encoding="utf-8")
    (log_dir / "unrelated.tmp").write_text("ignored", encoding="utf-8")

    summary = data_logger.get_storage_summary()

    assert summary.file_count == 2
    assert summary.total_bytes == 7


def start_blocked_log(data_logger):
    """Start a log() call that pauses after writing its WAV, past the enabled check."""
    wav_written = threading.Event()
    release = threading.Event()
    save_wav = data_logger._save_wav

    def blocking_save_wav(output, audio_data):
        save_wav(output, audio_data)
        wav_written.set()
        assert release.wait(timeout=5)

    data_logger._save_wav = blocking_save_wav
    log_thread = threading.Thread(
        target=data_logger.log, args=(make_audio_data(), "Hello.")
    )
    log_thread.start()
    assert wav_written.wait(timeout=5)
    return log_thread, release


def run_while_log_blocked(data_logger, action):
    log_thread, release = start_blocked_log(data_logger)
    action_thread = threading.Thread(target=action)
    action_thread.start()

    action_thread.join(timeout=0.2)
    assert action_thread.is_alive(), "action returned while a write was in progress"

    release.set()
    log_thread.join(timeout=5)
    action_thread.join(timeout=5)
    assert not log_thread.is_alive()
    assert not action_thread.is_alive()


def test_purge_waits_for_in_progress_log_and_deletes_it(monkeypatch, tmp_path):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    log_dir = tmp_path / "training_data"
    data_logger = DataLogger(log_dir=log_dir)

    run_while_log_blocked(data_logger, data_logger.purge_all)

    assert not log_dir.exists()


def test_disable_waits_for_in_progress_log_and_blocks_later_logs(monkeypatch, tmp_path):
    monkeypatch.setattr(logger_module, "get_config", lambda: FakeConfig())
    data_logger = DataLogger(log_dir=tmp_path)

    run_while_log_blocked(data_logger, lambda: data_logger.set_enabled(False))

    assert data_logger.log(make_audio_data(), "After disable.") is None
    assert read_single_entry(tmp_path)["transcription"] == "Hello."
    assert len(list((tmp_path / "audio").glob("*.wav"))) == 1
