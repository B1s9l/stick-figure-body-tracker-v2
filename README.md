# Body Tracker Qt App

This folder contains the Qt-based rewrite of the body tracker visualizer.

## What this version does

- keeps the existing Flask sensor server
- keeps the Garmin heart-rate BLE integration
- keeps the logging and replay data format
- replaces the pygame renderer with PyQt6 widgets

## Run

From the repository root:

```bash
python3 body_tracker_app/main.py
```

Replay shell:

```bash
python3 body_tracker_app/main.py --replay --log-file logs/log_file_1.jsonl
```

## Notes

- The current pygame app in the repository root is left intact as a fallback.
- This Qt version is being built as a side-by-side replacement so the two apps can be compared directly.
