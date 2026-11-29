# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/). The HTTP API under `/v1` changes only additively within a major version.

## [Unreleased]

### Added

- Wake word with the TV on: the voice service reads back what the speakers play from BlackHole (a Multi-Output Device with BlackHole 2ch; the web TV is DRM-protected, so the browser cannot hand its sound over), removes it from the microphone with echo cancellation (WebRTC AEC3, `livekit`), ignores wake words the TV itself said, and reports the TV sound level every minute. Service flags: `--no-tv-reference`, `--tv-device`, `--no-aec`, `--no-tv-guard`, `--tv-guard-threshold`.
- Mute while listening falls back to muting the web TV when the Mac's output has no system mute (a Multi-Output Device). A command that changes the TV sound itself (mute, volume, 'vypni televizor') keeps its result.
- Wake-word benchmark: `tools/record_wake_bench.py` records TV audio and prompted "Antik" sessions, `tools/bench_wakeword.py` scores configurations by detected prompts and false wakes per hour.
- Training can use real recorded TV sound (`--tv-audio`, picked up automatically from `.antik-remote/wakeword/bench`): mixed into the variations at -5 to 10 dB, with room reverberation, and used as hard negatives.

## [1.0.0]

First stable release. Runs on macOS 12 or newer, on Intel and Apple Silicon.

### Added

- Package layout under `src/antik_remote/` with compatibility shims at the old top-level script paths (`antik_api.py`, `antik_mcp.py`, `refresh_channels.py`, `antik_voice/`), so existing commands keep working.
- Central configuration for ports and tool paths, read from environment variables.
- Installer `scripts/install.sh` with `--no-voice` (skip voice control), `--browser NAME` (choose the playback browser), `--yes` (non-interactive defaults) and `--uninstall` (remove the autostart items; data is kept).
- `antik-doctor` diagnostic command (`uv run antik-doctor`) that checks the install, services, browser setup and permissions, and prints the Python path needed for the Safari permission.
- Metal acceleration for the speech model on Apple Silicon. Intel Macs run voice control on the CPU.
- `version` field in the `/v1/status` response (additive).
- Continuous integration on macOS for Intel and Apple Silicon, running `ruff` and `pytest`.
- Unauthenticated `GET /v1/health` endpoint for monitoring. It returns only `status` and `version`.

### Changed

- The per-installation API token is owner-only (file mode 0600).
- The API prints a warning when it is bound to a non-loopback address (LAN exposure).
- Dependencies are pinned in `uv.lock`; install with `uv sync --locked`.
- A Brave tune waits up to `ANTIK_BRAVE_WAIT` seconds (default 15, `0` disables) for Brave's remote-debugging port before reporting that Brave is not running with remote control.

### Fixed

- After a restart, a first tune could fail because the API ran before Brave opened its remote-debugging port. The wait above covers this case.

### Security

- The API listens on `127.0.0.1` by default and requires a bearer token.
- The token is generated at first start and stored in `.antik-remote/token` with owner-only permissions.

## Planned

- English voice commands, selected with `ANTIK_LANG`. Voice control currently understands Slovak commands only.
