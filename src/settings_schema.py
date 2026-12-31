"""Metadata and value helpers for the murmur settings panel."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from .config import DEFAULT_CONFIG, MIN_OLLAMA_TIMEOUT_SECONDS

TAB_ORDER = (
    "General",
    "Speech Detection",
    "Transcription",
    "LLM Cleanup",
    "Data Privacy",
    "Statistics",
)

ControlType = Literal["bool", "number", "select", "text", "microphone"]
ValueType = Literal["bool", "int", "str", "optional_str", "microphone"]

DEVICE_NAMES = {"cuda": "NVIDIA GPU", "cpu": "CPU"}


@dataclass(frozen=True)
class SettingMetadata:
    """Describe how one config key is edited in the settings panel."""

    key: str
    label: str
    tab: str
    control: ControlType
    value_type: ValueType
    default: Any
    help_text: str = ""
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    choices: tuple[str, ...] = ()
    # Names shown for each whole number from min_value to max_value.
    level_names: tuple[str, ...] = ()
    # The value box shows config value / unit_size, labeled with unit.
    unit: str = ""
    unit_size: int = 1
    # Slider end labels when they read better in another unit.
    bound_labels: tuple[str, str] | None = None
    restart_required: bool = False

    @property
    def bounded(self) -> bool:
        return self.control == "number"

    @property
    def saved_unit(self) -> str:
        """Unit of the raw config value, which can differ from the one shown."""
        return {60: "sec", 1000: "ms"}.get(self.unit_size, self.unit)


SETTINGS: tuple[SettingMetadata, ...] = (
    SettingMetadata(
        key="enable_statistics",
        label="Collect local statistics",
        tab="Statistics",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["enable_statistics"],
        help_text="Save applies to future sessions. Existing history is retained.",
    ),
    SettingMetadata(
        key="microphone",
        label="Microphone",
        tab="General",
        control="microphone",
        value_type="microphone",
        default=DEFAULT_CONFIG["microphone"],
        help_text="Choose a preferred microphone or follow the Windows default.",
    ),
    SettingMetadata(
        key="hotkey",
        label="Hotkey",
        tab="General",
        control="text",
        value_type="str",
        default=DEFAULT_CONFIG["hotkey"],
        help_text="Keyboard shortcut that starts and stops recording.",
    ),
    SettingMetadata(
        key="start_with_windows",
        label="Start with Windows",
        tab="General",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["start_with_windows"],
    ),
    SettingMetadata(
        key="pause_media_while_recording",
        label="Pause media while recording",
        tab="General",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["pause_media_while_recording"],
    ),
    SettingMetadata(
        key="keep_microphone_ready",
        label="Keep microphone ready",
        tab="General",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["keep_microphone_ready"],
        restart_required=True,
    ),
    SettingMetadata(
        key="vad_aggressiveness",
        label="Ignore background noise",
        tab="Speech Detection",
        control="number",
        value_type="int",
        default=DEFAULT_CONFIG["vad_aggressiveness"],
        min_value=0,
        max_value=3,
        step=1,
        level_names=("Minimal", "Low", "Medium", "High"),
        help_text=(
            "Higher levels ignore more noise but may cut off quiet speech "
            "(VAD aggressiveness)."
        ),
        restart_required=True,
    ),
    SettingMetadata(
        key="vad_padding_ms",
        label="Extra audio around speech",
        tab="Speech Detection",
        control="number",
        value_type="int",
        default=DEFAULT_CONFIG["vad_padding_ms"],
        min_value=50,
        max_value=800,
        step=10,
        unit="ms",
        help_text="Increase this to protect word edges. More audio can delay live transcription.",
        restart_required=True,
    ),
    SettingMetadata(
        key="vad_silence_duration_ms",
        label="Pause between phrases",
        tab="Speech Detection",
        control="number",
        value_type="int",
        default=DEFAULT_CONFIG["vad_silence_duration_ms"],
        min_value=100,
        max_value=1500,
        step=25,
        unit="sec",
        unit_size=1000,
        bound_labels=("100 ms", "1.5 sec"),
        help_text="Minimum pause before splitting a phrase. Extra audio can extend the wait.",
        restart_required=True,
    ),
    SettingMetadata(
        key="model",
        label="Whisper model",
        tab="Transcription",
        control="select",
        value_type="str",
        default=DEFAULT_CONFIG["model"],
        choices=("tiny", "base", "small", "medium", "large"),
        restart_required=True,
    ),
    SettingMetadata(
        key="device",
        label="Run transcription on",
        tab="Transcription",
        control="select",
        value_type="str",
        default=DEFAULT_CONFIG["device"],
        choices=("cuda", "cpu"),
        restart_required=True,
    ),
    SettingMetadata(
        key="language",
        label="Language",
        tab="Transcription",
        control="text",
        value_type="optional_str",
        default=DEFAULT_CONFIG["language"],
        help_text="Type to search the list.",
        restart_required=True,
    ),
    SettingMetadata(
        key="max_recording_duration",
        label="Stop recording after",
        tab="Transcription",
        control="number",
        value_type="int",
        default=DEFAULT_CONFIG["max_recording_duration"],
        min_value=30,
        max_value=1800,
        step=30,
        unit="min",
        unit_size=60,
        bound_labels=("30 sec", "30 min"),
        help_text="Recording ends automatically at this limit.",
        restart_required=True,
    ),
    SettingMetadata(
        key="ollama_enabled",
        label="Enable Ollama cleanup",
        tab="LLM Cleanup",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["ollama_enabled"],
    ),
    SettingMetadata(
        key="ollama_endpoint",
        label="Ollama endpoint",
        tab="LLM Cleanup",
        control="text",
        value_type="str",
        default=DEFAULT_CONFIG["ollama_endpoint"],
        restart_required=True,
    ),
    SettingMetadata(
        key="ollama_model_name",
        label="Ollama model",
        tab="LLM Cleanup",
        control="text",
        value_type="str",
        default=DEFAULT_CONFIG["ollama_model_name"],
        restart_required=True,
    ),
    SettingMetadata(
        key="ollama_timeout_seconds",
        label="Ollama timeout",
        tab="LLM Cleanup",
        control="number",
        value_type="int",
        default=DEFAULT_CONFIG["ollama_timeout_seconds"],
        min_value=MIN_OLLAMA_TIMEOUT_SECONDS,
        max_value=300,
        step=5,
        unit="sec",
        help_text="Longest wait for one final cleanup request.",
        restart_required=True,
    ),
    SettingMetadata(
        key="ollama_preload_model",
        label="Preload Ollama model",
        tab="LLM Cleanup",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["ollama_preload_model"],
        help_text="Loads the model at startup and when recording starts, so cleanup does not wait for it.",
        restart_required=True,
    ),
    SettingMetadata(
        key="enable_logging",
        label="Enable training data logging",
        tab="Data Privacy",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["enable_logging"],
        help_text="Stores raw WAV audio and transcript text locally after confirmation.",
    ),
    SettingMetadata(
        key="diagnostic_logging",
        label="Diagnostic logging",
        tab="Data Privacy",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["diagnostic_logging"],
        help_text="Detailed adds troubleshooting info. Logs never include audio, dictated text or vocabulary.",
    ),
    SettingMetadata(
        key="diagnostic_debug",
        label="Detailed diagnostic logging",
        tab="Data Privacy",
        control="bool",
        value_type="bool",
        default=DEFAULT_CONFIG["diagnostic_debug"],
    ),
)

SETTINGS_BY_KEY = {setting.key: setting for setting in SETTINGS}


class NumericSettingError(ValueError):
    """Raised when numeric settings text cannot be parsed."""


def clamp_number(value: float, setting: SettingMetadata) -> int:
    """Clamp a numeric setting to its configured bounds."""
    if not math.isfinite(value):
        raise ValueError(setting.key)
    if setting.min_value is not None:
        value = max(setting.min_value, value)
    if setting.max_value is not None:
        value = min(setting.max_value, value)
    return round(value)


def parse_numeric_text(text: str, setting: SettingMetadata) -> int:
    """Convert text in the setting's display unit to a clamped config value."""
    try:
        return clamp_number(float(text.strip()) * setting.unit_size, setting)
    except (TypeError, ValueError, OverflowError) as exc:
        raise NumericSettingError(setting.key) from exc


def format_number(value: int, setting: SettingMetadata) -> str:
    """Format a config value in the setting's display unit.

    Every slider step gets the same number of decimals, so the text keeps its
    width while dragging.
    """

    def decimals(number: float) -> int:
        return len(f"{number:.3f}".rstrip("0").partition(".")[2])

    shown = value / setting.unit_size
    step = (setting.step or 1) / setting.unit_size
    return f"{shown:.{max(decimals(shown), decimals(step))}f}"


def normalize_value(value: Any, setting: SettingMetadata) -> Any:
    """Normalize a raw config or UI value for saving/display."""
    if setting.control == "microphone":
        if value is None:
            return None
        if isinstance(value, dict) and all(
            isinstance(value.get(key), str) and value[key].strip()
            for key in ("name", "hostapi")
        ):
            return {key: value[key].strip() for key in ("name", "hostapi")}
        return None
    if setting.control == "number":
        try:
            return clamp_number(float(value), setting)
        except (TypeError, ValueError, OverflowError):
            try:
                return clamp_number(float(setting.default), setting)
            except (TypeError, ValueError, OverflowError) as default_exc:
                raise ValueError(
                    f"Setting '{setting.key}' has an unparseable default: {setting.default!r}"
                ) from default_exc

    if setting.control == "select":
        text = "" if value is None else str(value).strip()
        return text if text in setting.choices else setting.default

    if setting.value_type == "bool":
        if setting.key in {
            "enable_statistics",
            "diagnostic_logging",
            "diagnostic_debug",
        }:
            return value is True
        return bool(value)

    if setting.value_type == "optional_str":
        text = "" if value is None else str(value).strip()
        return None if not text or text.lower() == "none" else text

    return "" if value is None else str(value).strip()


def settings_for_tab(tab: str) -> tuple[SettingMetadata, ...]:
    """Return settings displayed in one tab, preserving metadata order."""
    return tuple(setting for setting in SETTINGS if setting.tab == tab)
