# Changelog

All notable changes to murmur are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Release versions are declared in `pyproject.toml`.

## [Unreleased]

## [0.2.30] - 2027-01-01

### Changed

- Murmur now joins short phrases into segments of about 10 seconds before transcribing them, so Whisper makes fewer mistakes around pauses. Pausing for 3 seconds or stopping sends the waiting audio right away.

## [0.2.29] - 2027-01-01

### Changed

- The pill switches to `Transcribing` as soon as you stop, together with the tray status.

### Fixed

- **Restart to update** in the tray menu is available again as soon as a dictation finishes.
- When the microphone disconnects mid-recording, the tray status reads `Microphone error` until the dictation finishes instead of changing straight to `Finalizing...`.

## [0.2.28] - 2026-12-31

### Fixed

- Live and offline dictation now split phrases consistently around short pauses. With default settings, Whisper can start transcribing during the same pauses as before. Stopping still sends the remaining audio immediately.

## [0.2.27] - 2026-12-31

### Changed

- Settings names controls by what they do. The VAD tab is now Speech Detection, and its background noise setting uses Minimal, Low, Medium and High instead of 0 to 3. Speech padding, silence to stop, device and maximum recording duration also have clearer names. Saved settings carry over.
- Language is now a searchable list instead of a text field.
- Diagnostic logging is one Paused, Basic or Detailed choice. Pausing remembers the Detailed preference.
- Sliders show units beside their values. Pause between phrases is shown in seconds and the recording limit in minutes.
- The startup repair notice shows values the way Settings does, with units for saved numbers.

## [0.2.26] - 2026-12-30

### Fixed

- A greeting could hide an assistant reply during Ollama cleanup. Murmur now checks for added phrases such as "here's the cleaned transcript" even after a greeting you dictated.

## [0.2.25] - 2026-12-30

### Fixed

- Murmur now starts even when the training log is locked or damaged.
- If saving training data fails, Murmur tries to remove the new audio file. An existing recording with the same timestamp stays intact.

## [0.2.24] - 2026-12-30

### Fixed

- With **Keep microphone ready** enabled, stopping just after speaking could cut off the last phrase. Murmur now uses the full recording if live processing missed audio.

## [0.2.23] - 2026-12-30

### Fixed

- Stopping dictation just as a background worker went idle could drop the last phrase. Murmur now finishes processing all queued audio and speech before copying the transcript.

## [0.2.22] - 2026-12-29

### Fixed

- Ollama cleanup no longer throws away its result when you start a dictation with "sure", "certainly", or "of course".
- Cleanup is less likely to answer a dictated request, such as "sure clean up the transcript", instead of cleaning it up.
- Cleanup keeps all the quotation marks when your text starts and ends with separate quoted phrases.

## [0.2.21] - 2026-12-29

### Changed

- The Settings window has a new navy and blue look that matches the Murmur logo, with matching colors for Windows light mode. Only **Save** is brightly colored, so it stands out from the other buttons.
- The Settings title bar now says just **murmur**, and the heading beside the logo says **Settings**.
- Number settings line up in one row, with a glowing slider between its lowest and highest values. A value that isn't a number gets a red border as you type.

### Fixed

- In Windows light mode, the **Details** window for repaired settings now has readable column headings and notes, including the name of your backup file.

## [0.2.20] - 2026-12-28

### Changed

- The pill's text now blurs smoothly from one state to the next as the pill eases to its new width, the success check and cancelled X draw themselves, and the failure icon pops in.
- The pill no longer draws lines between its text and buttons, and its text is centered in the space between them.

## [0.2.19] - 2026-12-25

### Added

- **Settings > LLM Cleanup** lists the Ollama models installed on your endpoint, so you pick one instead of typing its exact name. Models that can't generate text, such as embedding and decision models, are left out. If you typed a name without a tag before, such as `mistral`, pick `mistral:latest` from the list once so Murmur can find and preload it.

## [0.2.18] - 2026-12-22

### Fixed

- Murmur now recovers from microphone stalls, retries a reconnected microphone, and transcribes audio captured before a disconnect.

## [0.2.17] - 2026-12-20

### Added

- **Settings > General** has a **Test microphone** button. It shows a live level meter for the selected input, so you can check your voice is reaching Murmur before you save or dictate. Pressing the dictation hotkey ends the test and starts recording.

## [0.2.16] - 2026-12-20

### Added

- The recording pill shows how long you have been recording. In the last 15 seconds before your maximum recording duration, the timer turns amber and counts down.
- After you stop, the pill shows `Transcribing`, then `Cleaning up` while optional Ollama cleanup runs. With cleanup off, it stays on `Transcribing`.

## [0.2.15] - 2026-12-19

### Added

- Choose **Change** next to **Hotkey** in Settings and press your preferred shortcut. Murmur warns about common shortcuts such as Ctrl+C and applies your choice when you save.

## [0.2.14] - 2026-12-18

### Fixed

- If your shortcut fails, murmur tries Ctrl+Shift+Space without overwriting your preference. If neither works, Settings opens so you can change the hotkey or click Save to retry.
- Shortcut changes take effect as soon as you save while murmur is idle. If a replacement fails, your working shortcut stays active and other valid settings are saved.

## [0.2.13] - 2026-12-17

### Added

- If copying fails, murmur tries once more after 100 ms. If both attempts fail, click the circular arrow on the recording pill. The X discards the pending text.
- You have 15 seconds to retry a failed copy. A retry already underway can finish after the deadline. Recovery ends when you copy successfully, discard the text, exit murmur, or start a new dictation.

### Changed

- The recording pill is now always enabled so copy failures and recovery controls stay visible. The previous setting to hide it no longer applies.

## [0.2.12] - 2026-12-15

### Added

- **Settings > Data Privacy** has an **Open Training Data Folder** button that opens the folder in File Explorer.

### Changed

- The recording pill now shows about the last two seconds of microphone loudness as scrolling bars, with a row of dots for silence. Loudness stays in memory and is never logged or saved.
- The pill, its icons, and its rounded ends are now drawn with smooth edges.
- The pill shrinks while your recording is processed.
- The debug details switch is disabled while diagnostic logging is off.

## [0.2.11] - 2026-12-12

### Fixed

- Ollama cleanup now has examples for keeping text on both sides of a stray “Bye!” and preserving requests for help drafting a reply.

## [0.2.10] - 2026-12-11

### Fixed

- CPU-only builds now show a disabled `cpu` selector under **Settings > Transcription > Device** and hide the unavailable `cuda` option.

## [0.2.9] - 2026-12-11

### Removed

- Windows toast notifications and the **Enable notifications** setting. The
  recording overlay now carries this feedback, and `tools\register_toast_icon.py`
  is gone.

### Changed

- Copied text with a caveat shows a green pill that names it:
  `Copied; mic disconnected`, `Copied; stopped at 5 min limit` (your limit),
  `Copied; some audio lost`, or `Copied without cleanup`. `Copied; some audio
  lost` was previously an amber warning.
- If your saved hotkey is reset to `ctrl+shift+space` at startup, an amber pill
  says so for about 5 seconds and the Settings banner repeats the reason.
- If the Settings window cannot start at all, the tray menu status reads
  `Settings unavailable`.
- The Settings repair banner is now a single row that says what happened, such
  as `Hotkey reset` or `3 settings repaired`. **Details** lists each repaired
  setting's saved and new value, names the backup file, and can open its folder.

## [0.2.8] - 2026-12-09

### Changed

- Your `user_vocab.json` now fills the cleanup prompt's "Confirmed vocabulary"
  section, and the prompt no longer has personal names built in. The file is a
  list of `{"category": ..., "text": ...}` entries, which become one
  `- category: text` line each. Malformed entries are skipped with a warning.
  Without a file, the prompt has no vocabulary section.
- Older `{"heard": "correct"}` vocabulary files are no longer read. Murmur
  ignores them with a warning; rewrite them as category entries.
- The built-in prompt also dropped the general rules that sat in the old
  vocabulary lines, such as "Preserve other names unless the correction is
  clear." Keep rules like these in `user_vocab.json` entries.

## [0.2.7] - 2026-12-09

### Changed

- Development setup now uses uv. Run `uv sync --extra dev` to create `.venv`
  with the locked dependency versions that CI and releases use. The app itself
  behaves the same as before.

## [0.2.6] - 2026-12-03

### Changed

- Internal cleanup of how Murmur tracks each dictation from hotkey press to
  copied text. Recording, cancel, Exit, and the duration limit behave the same
  as before.

## [0.2.5] - 2026-12-01

### Changed

- Ollama cleanup is faster after a break. Murmur now starts loading the
  cleanup model when you begin recording, so it is ready by the time you stop.
  Before, the first dictation after about 10 idle minutes waited several
  extra seconds for the model to reload.
- Resuming paused music no longer delays the copied text.
- The Ollama timeout now defaults to 15 seconds instead of 60 and can be set
  as low as 5, so a stuck cleanup host no longer holds up your text for a
  minute. A timeout you saved before is kept.

## [0.2.4] - 2026-11-29

### Fixed

- Murmur now exits fully after quitting from the tray, even when Windows media
  controls stop responding during a dictation. Previously a stuck media pause
  or playback check could keep Murmur running in the background.

## [0.2.3] - 2026-11-29

### Changed

- The Statistics tab now leads with large headline numbers (words delivered
  and typical wait) and replaces rows of text with charts: how sessions ended,
  where processing time goes, and wait time by Whisper setup. It also lists
  the problems Murmur ran into and how many it recovered from automatically.

## [0.2.2] - 2026-11-29

### Changed

- Saving settings now asks to confirm training-data logging only after every
  other field is valid, so fixing a form error no longer asks for consent twice.

## [0.2.1] - 2026-11-29

### Fixed

- **Delete Logged Data** now also removes a dictation that was being saved at
  the moment you confirmed, instead of letting that recording reappear right
  after deletion. Turning training-data logging off waits for that save too.

## [0.2.0] - 2026-11-07

### Added

- Windows installer published with each GitHub Release. Installed copies check
  for updates from the settings window header and apply them through
  **Restart to update** in the tray, which stays unavailable during dictation.
- Release builds include small delta updates from the previous version.

### Changed

- Uninstalling removes this install's **Start with Windows** entry while keeping
  settings, statistics, and training data.

## [0.1.0] - 2026-11-06

### Added

- Local Whisper dictation with global hotkeys, microphone capture, live speech
  segmentation, and final clipboard output.
- Optional Ollama cleanup, user vocabulary, and opt-in local training data logging.
- Windows tray controls, recording feedback, startup settings, and a standalone
  Windows packaging workflow for local builds.
