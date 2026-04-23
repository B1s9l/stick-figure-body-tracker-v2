from typing import TYPE_CHECKING

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from .runtime import BodyTrackerRuntime

from .replay_model import ReplaySession
from .widgets import AvatarWidget, GpsMapWidget, HeartRateGraphWidget


class _ReplayRuntimeAdapter:
    def __init__(self, session: ReplaySession):
        self.app_state = session


class ReplayWindow(QMainWindow):
    def __init__(self, runtime, initial_log_file: str = "", parent=None):
        super().__init__(parent)
        self.runtime = runtime
        self.session = ReplaySession()
        self.replay_runtime = _ReplayRuntimeAdapter(self.session)
        self._last_tick_sec = 0.0
        self._slider_scrubbing = False
        self._suppress_file_selection = False
        self._loaded_log_path = ""

        self.setWindowTitle("Body Tracker Replay")
        self.resize(1380, 860)

        root = QWidget(self)
        layout = QHBoxLayout(root)

        left = QVBoxLayout()
        title = QLabel("Replay logs")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        left.addWidget(title)

        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_file_selected)
        left.addWidget(self.list_widget, 1)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh_logs)
        left.addWidget(self.refresh_button)

        self.load_button = QPushButton("Load selected")
        self.load_button.clicked.connect(self._open_selected)
        left.addWidget(self.load_button)

        self.play_button = QPushButton("Play")
        self.play_button.clicked.connect(self._toggle_play)
        left.addWidget(self.play_button)

        self.timeline_slider = QSlider(Qt.Orientation.Horizontal)
        self.timeline_slider.setRange(0, 1000)
        self.timeline_slider.sliderPressed.connect(self._on_slider_pressed)
        self.timeline_slider.sliderReleased.connect(self._on_slider_released)
        self.timeline_slider.valueChanged.connect(self._on_slider_changed)
        left.addWidget(self.timeline_slider)

        self.time_label = QLabel("00:00 / 00:00")
        left.addWidget(self.time_label)

        layout.addLayout(left, 1)

        right = QVBoxLayout()
        figures = QSplitter(Qt.Orientation.Horizontal)
        self.avatar_widget = AvatarWidget(self.replay_runtime)
        self.map_widget = GpsMapWidget(self.replay_runtime)
        figures.addWidget(self.avatar_widget)
        figures.addWidget(self.map_widget)
        figures.setStretchFactor(0, 3)
        figures.setStretchFactor(1, 2)
        right.addWidget(figures, 4)

        self.hr_widget = HeartRateGraphWidget(self.replay_runtime)
        right.addWidget(self.hr_widget, 2)

        self.status_label = QLabel("Select a replay file.")
        self.status_label.setStyleSheet("font-size: 13px; padding: 8px;")
        right.addWidget(self.status_label)

        layout.addLayout(right, 3)

        self.setCentralWidget(root)
        self.refresh_logs()

        if initial_log_file:
            self._select_log(initial_log_file)
            self._load_log(initial_log_file)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

        self.refresh_logs_timer = QTimer(self)
        self.refresh_logs_timer.timeout.connect(self.refresh_logs)
        self.refresh_logs_timer.start(2000)

    def _tick(self):
        now = self.timer.remainingTime()
        del now

        if self._last_tick_sec == 0.0:
            self._last_tick_sec = self._monotonic_seconds()
        current = self._monotonic_seconds()
        dt = max(0.0, current - self._last_tick_sec)
        self._last_tick_sec = current

        self.session.step(dt)
        self._sync_timeline_ui()
        self.avatar_widget.update()
        self.map_widget.update()
        self.hr_widget.update()

    @staticmethod
    def _monotonic_seconds() -> float:
        import time

        return time.monotonic()

    def refresh_logs(self):
        current = self.current_log_file() or self._loaded_log_path
        self._suppress_file_selection = True
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for path in self.runtime.list_logs():
            self.list_widget.addItem(QListWidgetItem(path))
        if current:
            self._select_log(current)
        self.list_widget.blockSignals(False)
        self._suppress_file_selection = False

    def _select_log(self, log_path: str):
        for index in range(self.list_widget.count()):
            item = self.list_widget.item(index)
            if item.text() == log_path:
                self.list_widget.setCurrentItem(item)
                break

    def _on_file_selected(self, current_item, _previous_item):
        if self._suppress_file_selection or current_item is None:
            return
        self._load_log(current_item.text())

    def current_log_file(self) -> str:
        item = self.list_widget.currentItem()
        return item.text() if item is not None else ""

    def _open_selected(self):
        log_path = self.current_log_file()
        self._load_log(log_path, force=True)

    def _load_log(self, log_path: str, force: bool = False):
        if not log_path:
            return
        if not force and self._loaded_log_path == log_path and self.session.file_path == log_path:
            return
        try:
            self.session.load_file(log_path)
            self._loaded_log_path = log_path
            self.session.playing = False
            self.play_button.setText("Play")
            self.status_label.setText(f"Loaded: {log_path}")
            self._sync_timeline_ui()
        except Exception as exc:
            self.status_label.setText(f"Failed to load file: {exc}")

    def _toggle_play(self):
        self.session.playing = not self.session.playing
        self.play_button.setText("Pause" if self.session.playing else "Play")

    def _on_slider_pressed(self):
        self._slider_scrubbing = True

    def _on_slider_released(self):
        self._slider_scrubbing = False
        self._apply_slider_seek()

    def _on_slider_changed(self, _value: int):
        if self._slider_scrubbing:
            self._apply_slider_seek()

    def _apply_slider_seek(self):
        if self.session.duration_sec <= 0.0:
            self.session.seek(0.0)
            return
        ratio = self.timeline_slider.value() / 1000.0
        self.session.seek(self.session.duration_sec * ratio)
        self._sync_timeline_ui()

    def _sync_timeline_ui(self):
        self.time_label.setText(self.session.get_duration_label())
        if self.session.duration_sec <= 0.0:
            self.timeline_slider.setValue(0)
            return
        if not self._slider_scrubbing:
            value = int(round((self.session.current_elapsed_sec / self.session.duration_sec) * 1000.0))
            self.timeline_slider.setValue(max(0, min(1000, value)))
