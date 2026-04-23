import subprocess
import sys
import threading
import time
import math
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from brain import update_angles
from config import LOGS_DIR, LOG_FILE_EXTENSION, LOG_FILE_PREFIX, GPS_SIMULATION_STEP_SEC
from heart_rate import start_heart_rate_thread
from server import run_server
from state import AppState

from .main_window import BodyTrackerMainWindow
from .replay_window import ReplayWindow


def _log_file_sort_key(path: Path):
    stem = path.stem
    if stem.startswith(LOG_FILE_PREFIX):
        suffix = stem[len(LOG_FILE_PREFIX):]
        try:
            return (1, int(suffix), path.stat().st_mtime)
        except ValueError:
            pass
    return (0, 0, path.stat().st_mtime)


def list_log_files() -> list[str]:
    project_root = Path(__file__).resolve().parent.parent
    log_dir = project_root / LOGS_DIR
    if not log_dir.exists():
        return []

    files = list(log_dir.glob(f"*{LOG_FILE_EXTENSION}"))
    files.sort(key=_log_file_sort_key, reverse=True)
    return [str(path) for path in files]


def launch_replay_process(log_file_path: str = ""):
    project_root = Path(__file__).resolve().parent.parent
    replay_main_path = project_root / "main.py"

    args = [sys.executable, str(replay_main_path), "--replay"]
    if log_file_path:
        args.extend(["--log-file", log_file_path])

    try:
        subprocess.Popen(args, cwd=str(project_root))
        return True
    except Exception as exc:
        print(f"[Replay] launch failed: {exc}")
        return False


class BodyTrackerRuntime:
    def __init__(self):
        self.app_state = AppState()
        self._services_started = False
        self._sim_origin = None
        self._sim_started_at = 0.0
        self._sim_last_step = 0.0

    def start_background_services(self):
        if self._services_started:
            return

        flask_thread = threading.Thread(target=run_server, args=(self.app_state,), daemon=True)
        flask_thread.start()

        start_heart_rate_thread(self.app_state)
        self._services_started = True

    def tick(self):
        update_angles(self.app_state)
        self._tick_simulation()

    def _tick_simulation(self):
        now = time.time()
        if now - self._sim_last_step < GPS_SIMULATION_STEP_SEC:
            return
        self._sim_last_step = now

        gps = self.app_state.get_gps_snapshot()
        if gps.get("provider") != "simulation":
            return

        if self._sim_origin is None:
            latitude = gps.get("latitude")
            longitude = gps.get("longitude")
            if latitude is None or longitude is None:
                return
            self._sim_origin = (latitude, longitude)
            self._sim_started_at = now

        if self._sim_origin is None:
            return

        elapsed = now - self._sim_started_at
        origin_lat, origin_lon = self._sim_origin

        # Small deterministic loop route around the origin.
        lat_offset = 0.0020 * math.sin(elapsed / 20.0)
        lon_offset = 0.0020 * math.cos(elapsed / 20.0)
        self.app_state.update_simulated_gps(origin_lat + lat_offset, origin_lon + lon_offset)

    def start_recording(self):
        return self.app_state.start_recording()

    def stop_recording(self):
        self.app_state.stop_recording()

    def toggle_recording(self):
        status = self.app_state.get_recording_status()
        if status["active"]:
            self.stop_recording()
        else:
            self.start_recording()

    def create_marker(self, name: str = "Unlabeled marker"):
        return self.app_state.create_marker(name)

    def start_simulation(self):
        gps = self.app_state.get_gps_snapshot()
        latitude = gps.get("latitude")
        longitude = gps.get("longitude")
        if latitude is None or longitude is None:
            latitude = 37.7749
            longitude = -122.4194

        self._sim_origin = (latitude, longitude)
        self._sim_started_at = time.time()
        self._sim_last_step = 0.0
        self.app_state.start_gps_simulation(latitude, longitude)

    def stop_simulation(self):
        self.app_state.stop_gps_simulation(clear_history=False)

    def is_simulation_active(self) -> bool:
        gps = self.app_state.get_gps_snapshot()
        return gps.get("provider") == "simulation"

    def clear_gps_history(self):
        self.app_state.clear_gps_history()

    def list_logs(self) -> list[str]:
        return list_log_files()

    def shutdown(self):
        self.stop_recording()


def run_qt_body_tracker(replay: bool = False, initial_log_file: str = "") -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Body Tracker")

    runtime = BodyTrackerRuntime()
    runtime.start_background_services()
    app.aboutToQuit.connect(runtime.shutdown)

    if replay:
        window = ReplayWindow(runtime, initial_log_file=initial_log_file)
    else:
        window = BodyTrackerMainWindow(runtime)

    window.show()
    return app.exec()
