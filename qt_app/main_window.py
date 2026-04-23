from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout, QWidget, QMainWindow

from config import WINDOW_H, WINDOW_W, ALL_LIMBS, FOUR_PHONE_MODE, DEVICE_TO_LIMB

from .replay_window import ReplayWindow
from .widgets import AvatarWidget, GpsMapWidget, HeartRateGraphWidget


class ControlPanel(QWidget):
    def __init__(self, runtime, parent=None):
        super().__init__(parent)
        self.runtime = runtime
        self.setMinimumWidth(250)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Body Tracker")
        title.setStyleSheet("font-size: 22px; font-weight: 800;")
        layout.addWidget(title)

        subtitle = QLabel("Qt control surface")
        subtitle.setStyleSheet("color: rgba(230, 230, 230, 180);")
        layout.addWidget(subtitle)

        self.record_button = QPushButton("Record")
        self.logs_button = QPushButton("Open replay")
        self.clear_gps_button = QPushButton("Clear")
        self.simulation_button = QPushButton("Start simulation")

        self.record_button.clicked.connect(self._toggle_recording)
        self.logs_button.clicked.connect(self._open_replay)
        self.clear_gps_button.clicked.connect(self.runtime.clear_gps_history)
        self.simulation_button.clicked.connect(self._toggle_simulation)

        layout.addWidget(self.record_button)
        layout.addWidget(self.logs_button)
        layout.addWidget(self.clear_gps_button)
        layout.addWidget(self.simulation_button)

        # Main status section with larger font
        self.record_state = QLabel("Recording: off")
        self.record_state.setStyleSheet("font-size: 14px; font-weight: 600; color: black;")
        layout.addWidget(self.record_state)

        self.hr_state = QLabel("Heart rate: waiting")
        self.hr_state.setStyleSheet("font-size: 14px; font-weight: 600; color: black;")
        layout.addWidget(self.hr_state)

        self.gps_state = QLabel("GPS: waiting")
        self.gps_state.setStyleSheet("font-size: 14px; font-weight: 600; color: black;")
        layout.addWidget(self.gps_state)

        self.four_phone_mode_label = QLabel(f"Four-phone mode: {'on' if FOUR_PHONE_MODE else 'off'}")
        self.four_phone_mode_label.setStyleSheet("font-size: 12px; color: black;")
        layout.addWidget(self.four_phone_mode_label)

        # Limb connection status section
        limbs_title = QLabel("Limb Status")
        limbs_title.setStyleSheet("font-size: 12px; font-weight: 700; color: black; margin-top: 8px;")
        layout.addWidget(limbs_title)

        self.limb_labels = {}
        for limb in ALL_LIMBS:
            label = QLabel(f"{limb}: ✗")
            label.setStyleSheet("font-size: 11px; color: black;")
            self.limb_labels[limb] = label
            layout.addWidget(label)

        layout.addStretch(1)

    def refresh(self):
        status = self.runtime.app_state.get_recording_status()
        self.record_button.setText("Stop" if status["active"] else "Record")
        self.record_state.setText(f"Recording: {'on' if status['active'] else 'off'}")

        hr = self.runtime.app_state.get_hr_snapshot()
        hr_status = hr["status_text"]
        bpm = hr["bpm"]
        hr_text = f"Heart rate: {hr_status}"
        if bpm is not None:
            hr_text += f" {bpm} bpm"
        self.hr_state.setText(hr_text)

        gps = self.runtime.app_state.get_gps_snapshot()
        provider = gps.get("provider") or "none"
        stale = gps.get("provider_stale", True)
        stale_text = "stale" if stale and provider != "simulation" else "live"
        self.gps_state.setText(f"GPS provider: {provider} ({stale_text})")

        sim_active = self.runtime.is_simulation_active()
        self.simulation_button.setText("Stop simulation" if sim_active else "Start simulation")

        # Update limb connection status
        latest = self.runtime.app_state.latest_by_device
        connected_limbs = set()
        for device in latest.keys():
            if device in DEVICE_TO_LIMB:
                limb = DEVICE_TO_LIMB[device]
                connected_limbs.add(limb)
        
        for limb in ALL_LIMBS:
            connected = limb in connected_limbs
            status_char = "✓" if connected else "✗"
            self.limb_labels[limb].setText(f"{limb}: {status_char}")
            self.limb_labels[limb].setStyleSheet(f"font-size: 11px; color: black;")

    def _toggle_recording(self):
        self.runtime.toggle_recording()
        self.refresh()

    def _open_replay(self):
        initial_log = self.runtime.list_logs()[0] if self.runtime.list_logs() else ""
        self.replay_window = ReplayWindow(self.runtime, initial_log_file=initial_log, parent=self)
        self.replay_window.show()

    def _toggle_simulation(self):
        if self.runtime.is_simulation_active():
            self.runtime.stop_simulation()
        else:
            self.runtime.start_simulation()
        self.refresh()


class BodyTrackerMainWindow(QMainWindow):
    def __init__(self, runtime, parent=None):
        super().__init__(parent)
        self.runtime = runtime
        self.setWindowTitle("Body Tracker Qt")
        self.resize(WINDOW_W, WINDOW_H)

        root = QWidget(self)
        root_layout = QHBoxLayout(root)

        self.control_panel = ControlPanel(runtime)
        root_layout.addWidget(self.control_panel, 0)

        main_area = QVBoxLayout()

        figures = QSplitter(Qt.Orientation.Horizontal)
        self.avatar_widget = AvatarWidget(runtime)
        self.map_widget = GpsMapWidget(runtime)
        figures.addWidget(self.avatar_widget)
        figures.addWidget(self.map_widget)
        figures.setStretchFactor(0, 3)
        figures.setStretchFactor(1, 2)
        main_area.addWidget(figures, 3)

        self.hr_widget = HeartRateGraphWidget(runtime)
        main_area.addWidget(self.hr_widget, 1)

        root_layout.addLayout(main_area, 1)
        self.setCentralWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh)
        self.timer.start(16)

        self.control_panel.refresh()

    def _refresh(self):
        self.runtime.tick()
        self.avatar_widget.update()
        self.map_widget.update()
        self.hr_widget.update()
        self.control_panel.refresh()
