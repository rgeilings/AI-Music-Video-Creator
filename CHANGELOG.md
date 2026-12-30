# Changelog

## 2.2

- Standalone Windows 11 installation targeting 64-bit Python 3.14; no dependency on earlier AMVC installations.
- First launch creates its own virtual environment; optional Whisper installation is isolated and checked separately.

- Translated the interface, built-in prompts, messages, logs and documentation into English.
- Replaced the large manual-export UI template with a compact native Stage 5 workflow (16 nodes, 19 links).
- Added a standalone compact Stage 6 HQ template (21 nodes, 26 links).
- Rebuild editable workflow links from the generated API graph; export one to four references and an optional start frame.
- Clarified single-scene and checked-batch render controls.
- Preserved v2.1.1 batch diagnostics and added separate optional dependency reporting.
- Added safe migration from v2.0 and v2.1 with a timestamped project backup.
- Added public-repository documentation, dependency checklist, tests and ignore rules.
- Changed new-project ComfyUI folder default to blank (or `COMFYUI_ROOT` if set), rather than a machine-specific path.

## 2.1.1

- Explicit queue status, current video filename, running time and persistent batch log.
- Verified checked scene order, stop-after-shot and error handling with simulated ComfyUI.

## 2.1

- Reference sets, performer assignment, model discovery, checked batch rendering, independent Stage 5/HQ review, take history and FFmpeg-based Whisper decoding.
