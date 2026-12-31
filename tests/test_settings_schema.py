import pytest

from src.config import DEFAULT_CONFIG
from src.settings_schema import (
    SETTINGS,
    SETTINGS_BY_KEY,
    TAB_ORDER,
    NumericSettingError,
    SettingMetadata,
    format_number,
    normalize_value,
    parse_numeric_text,
    settings_for_tab,
)


def test_settings_metadata_covers_gui_managed_config_without_sample_rate():
    expected_keys = set(DEFAULT_CONFIG) - {
        "sample_rate",
        "logging_consent_updated_at",
        "logging_consent_source",
        "speaker_names",
    }

    assert set(SETTINGS_BY_KEY) == expected_keys
    setting_tabs = {setting.tab for setting in SETTINGS}
    assert setting_tabs == set(TAB_ORDER)


def test_tabs_have_expected_order_and_settings():
    assert TAB_ORDER == (
        "General",
        "Speech Detection",
        "Transcription",
        "LLM Cleanup",
        "Data Privacy",
        "Statistics",
    )
    assert [setting.key for setting in settings_for_tab("General")] == [
        "microphone",
        "hotkey",
        "start_with_windows",
        "pause_media_while_recording",
        "keep_microphone_ready",
    ]


def test_statistics_defaults_on_without_restart_and_invalid_values_opt_out():
    setting = SETTINGS_BY_KEY["enable_statistics"]
    assert setting.default is True
    assert setting.restart_required is False
    assert settings_for_tab("Statistics") == (setting,)
    assert normalize_value(True, setting) is True
    for value in (False, None, "true", "false", 1):
        assert normalize_value(value, setting) is False


@pytest.mark.parametrize("key", ["diagnostic_logging", "diagnostic_debug"])
def test_diagnostics_require_explicit_opt_in(key):
    setting = SETTINGS_BY_KEY[key]
    assert setting.default is False
    assert setting.restart_required is False
    assert setting.tab == "Data Privacy"
    assert normalize_value(True, setting) is True
    for value in (False, None, "true", "false", 1):
        assert normalize_value(value, setting) is False


def test_microphone_preference_normalizes_without_persisting_device_index():
    setting = SETTINGS_BY_KEY["microphone"]
    assert normalize_value(None, setting) is None
    assert normalize_value(
        {"name": " Focusrite ", "hostapi": " WASAPI ", "index": 7}, setting
    ) == {"name": "Focusrite", "hostapi": "WASAPI"}
    assert normalize_value({"name": "Focusrite"}, setting) is None
    assert setting.restart_required is False
    assert [setting.key for setting in settings_for_tab("Speech Detection")] == [
        "vad_aggressiveness",
        "vad_padding_ms",
        "vad_silence_duration_ms",
    ]


def test_bounded_numeric_metadata_has_defaults_within_range():
    for setting in SETTINGS:
        if not setting.bounded:
            continue

        assert setting.min_value is not None
        assert setting.max_value is not None
        assert setting.step is not None
        assert setting.min_value <= setting.default <= setting.max_value


def test_runtime_cached_settings_are_marked_restart_required():
    assert SETTINGS_BY_KEY["keep_microphone_ready"].restart_required is True
    assert SETTINGS_BY_KEY["ollama_timeout_seconds"].restart_required is True


def test_numeric_values_are_clamped_for_display_and_save():
    timeout = SETTINGS_BY_KEY["ollama_timeout_seconds"]

    assert normalize_value(1, timeout) == 5
    assert normalize_value(10, timeout) == 10
    assert normalize_value(999, timeout) == 300
    assert parse_numeric_text("120", timeout) == 120


def test_select_values_outside_allowed_choices_normalize_to_default():
    model = SETTINGS_BY_KEY["model"]
    device = SETTINGS_BY_KEY["device"]

    assert normalize_value("bogus", model) == model.default
    assert normalize_value("gpu", device) == device.default
    assert normalize_value(" small ", model) == "small"


def test_numeric_text_entry_allows_values_between_slider_steps():
    vad_padding = SETTINGS_BY_KEY["vad_padding_ms"]

    assert parse_numeric_text("237", vad_padding) == 237


def test_numbers_convert_between_display_and_config_units():
    pause = SETTINGS_BY_KEY["vad_silence_duration_ms"]
    limit = SETTINGS_BY_KEY["max_recording_duration"]

    assert format_number(425, pause) == "0.425"
    assert parse_numeric_text("1.2", pause) == 1200
    assert format_number(400, pause) == "0.400"
    assert format_number(300, limit) == "5.0"
    assert format_number(45, limit) == "0.75"
    assert format_number(220, SETTINGS_BY_KEY["vad_padding_ms"]) == "220"
    assert parse_numeric_text("0.5", limit) == 30
    assert parse_numeric_text("300", limit) == 1800


@pytest.mark.parametrize(
    "key", ["vad_padding_ms", "vad_silence_duration_ms", "max_recording_duration"]
)
def test_displayed_numbers_never_change_the_saved_value(key: str):
    setting = SETTINGS_BY_KEY[key]
    assert setting.min_value is not None
    assert setting.max_value is not None
    for value in range(int(setting.min_value), int(setting.max_value) + 1):
        assert parse_numeric_text(format_number(value, setting), setting) == value


@pytest.mark.parametrize("value", ["abc", "inf"])
def test_invalid_numeric_text_raises_for_save_parsing(value: str):
    timeout = SETTINGS_BY_KEY["ollama_timeout_seconds"]

    with pytest.raises(NumericSettingError) as exc_info:
        parse_numeric_text(value, timeout)

    assert str(exc_info.value) == "ollama_timeout_seconds"


def test_non_finite_numeric_config_normalizes_to_default():
    timeout = SETTINGS_BY_KEY["ollama_timeout_seconds"]

    assert normalize_value("inf", timeout) == 15


def test_numeric_config_raises_clear_error_when_default_is_invalid():
    setting = SettingMetadata(
        key="demo_timeout",
        label="Demo timeout",
        tab="General",
        control="number",
        value_type="int",
        default="auto",
        min_value=0,
        max_value=10,
        step=1,
    )

    with pytest.raises(
        ValueError,
        match=r"^Setting 'demo_timeout' has an unparseable default: 'auto'$",
    ):
        normalize_value("bad", setting)
