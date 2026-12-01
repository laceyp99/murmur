# Changelog

All notable changes to murmur are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Release versions are declared in `pyproject.toml`.

## [Unreleased]

### Changed

- Resuming paused music no longer delays the copied text.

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
