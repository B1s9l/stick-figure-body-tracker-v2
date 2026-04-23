import math
import time
from collections import deque

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QSizePolicy

from config import (
    ACCEL_COLOR_MAX_VALUE,
    ALL_LIMBS,
    BG_COLOR,
    DEFAULT_ANGLES_DEG,
    FOUR_PHONE_MODE,
    HEAD_RADIUS,
    HIP_WIDTH,
    HR_STALE_TIMEOUT_SEC,
    LIMB_LENGTHS,
    LEFT_LIMB_MIRROR_SOURCE,
    SHOULDER_WIDTH,
    TEXT_COLOR,
    TORSO_LEN,
)
from config import DEVICE_TO_LIMB, GPS_MAP_RANGE_KM, WINDOW_H, WINDOW_W


def endpoint_from_angle(start, length, angle_deg):
    angle_rad = math.radians(angle_deg)
    x = start[0] + length * math.cos(angle_rad)
    y = start[1] + length * math.sin(angle_rad)
    return (x, y)


def _lerp_color(color_a, color_b, t: float):
    t_clamped = max(0.0, min(1.0, t))
    return (
        int(color_a[0] + (color_b[0] - color_a[0]) * t_clamped),
        int(color_a[1] + (color_b[1] - color_a[1]) * t_clamped),
        int(color_a[2] + (color_b[2] - color_a[2]) * t_clamped),
    )


def _limb_color_from_accel(limb: str, snapshot: dict, now: float, limb_to_device: dict):
    light_blue = (150, 210, 255)
    dark_red = (120, 30, 30)

    device_id = limb_to_device.get(limb)
    if device_id is None and FOUR_PHONE_MODE:
        source_limb = LEFT_LIMB_MIRROR_SOURCE.get(limb)
        if source_limb is not None:
            device_id = limb_to_device.get(source_limb)

    sample = snapshot.get(device_id) if device_id else None
    if sample is None or (now - sample.last_seen) >= 2.0:
        return light_blue

    accel_abs_avg = getattr(sample, "accel_abs_avg", None)
    if accel_abs_avg is None:
        return light_blue

    intensity = max(0.0, min(1.0, accel_abs_avg / max(1e-6, ACCEL_COLOR_MAX_VALUE)))
    return _lerp_color(light_blue, dark_red, intensity)


class BodyTrackerCard(QFrame):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            """
            QFrame {
                background: rgba(20, 22, 28, 220);
                border: 1px solid rgba(180, 180, 180, 80);
                border-radius: 12px;
            }
            """
        )
        self.title = title
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _draw_title(self, painter: QPainter):
        painter.save()
        painter.setPen(QColor(*TEXT_COLOR))
        font = QFont("Arial", 11)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(14, 22, self.title)
        painter.restore()


class AvatarWidget(BodyTrackerCard):
    def __init__(self, runtime, parent=None):
        super().__init__("Live Avatar", parent)
        self.runtime = runtime
        self.setMinimumSize(520, 640)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(*BG_COLOR))
        self._draw_title(painter)

        app_state = self.runtime.app_state
        angles = app_state.get_smoothed_angles_copy()
        snapshot = app_state.snapshot_devices()
        now = time.time()
        limb_to_device = {limb: device for device, limb in DEVICE_TO_LIMB.items()}

        limb_colors = {
            limb: _limb_color_from_accel(limb, snapshot, now, limb_to_device)
            for limb in ALL_LIMBS
        }

        width = self.width()
        cx = width // 2 + 10
        top_y = 110

        head_center = (cx, top_y)
        neck = (cx, top_y + HEAD_RADIUS + 12)
        hip_center = (cx, neck[1] + TORSO_LEN)

        left_shoulder = (cx - SHOULDER_WIDTH // 2, neck[1] + 8)
        right_shoulder = (cx + SHOULDER_WIDTH // 2, neck[1] + 8)

        left_hip = (cx - HIP_WIDTH // 2, hip_center[1])
        right_hip = (cx + HIP_WIDTH // 2, hip_center[1])

        upperarm_right_end = endpoint_from_angle(right_shoulder, LIMB_LENGTHS["upperarm_right"], angles["upperarm_right"])
        forearm_right_end = endpoint_from_angle(upperarm_right_end, LIMB_LENGTHS["forearm_right"], angles["forearm_right"])
        upperarm_left_end = endpoint_from_angle(left_shoulder, LIMB_LENGTHS["upperarm_left"], angles["upperarm_left"])
        forearm_left_end = endpoint_from_angle(upperarm_left_end, LIMB_LENGTHS["forearm_left"], angles["forearm_left"])
        upperleg_right_end = endpoint_from_angle(right_hip, LIMB_LENGTHS["upperleg_right"], angles["upperleg_right"])
        lowerleg_right_end = endpoint_from_angle(upperleg_right_end, LIMB_LENGTHS["lowerleg_right"], angles["lowerleg_right"])
        upperleg_left_end = endpoint_from_angle(left_hip, LIMB_LENGTHS["upperleg_left"], angles["upperleg_left"])
        lowerleg_left_end = endpoint_from_angle(upperleg_left_end, LIMB_LENGTHS["lowerleg_left"], angles["lowerleg_left"])

        self._draw_circle(painter, head_center, HEAD_RADIUS, QColor(240, 240, 240), width=3)
        self._draw_line(painter, neck, hip_center, QColor(240, 240, 240), width=4)
        self._draw_line(painter, left_shoulder, right_shoulder, QColor(180, 180, 180), width=3)
        self._draw_line(painter, left_hip, right_hip, QColor(180, 180, 180), width=3)

        self._draw_line(painter, right_shoulder, upperarm_right_end, QColor(*limb_colors["upperarm_right"]), width=6)
        self._draw_line(painter, upperarm_right_end, forearm_right_end, QColor(*limb_colors["forearm_right"]), width=6)
        self._draw_line(painter, left_shoulder, upperarm_left_end, QColor(*limb_colors["upperarm_left"]), width=6)
        self._draw_line(painter, upperarm_left_end, forearm_left_end, QColor(*limb_colors["forearm_left"]), width=6)
        self._draw_line(painter, right_hip, upperleg_right_end, QColor(*limb_colors["upperleg_right"]), width=7)
        self._draw_line(painter, upperleg_right_end, lowerleg_right_end, QColor(*limb_colors["lowerleg_right"]), width=7)
        self._draw_line(painter, left_hip, upperleg_left_end, QColor(*limb_colors["upperleg_left"]), width=7)
        self._draw_line(painter, upperleg_left_end, lowerleg_left_end, QColor(*limb_colors["lowerleg_left"]), width=7)

        joint_points = [
            neck,
            hip_center,
            left_shoulder,
            right_shoulder,
            upperarm_left_end,
            upperarm_right_end,
            forearm_left_end,
            forearm_right_end,
            left_hip,
            right_hip,
            upperleg_left_end,
            upperleg_right_end,
            lowerleg_left_end,
            lowerleg_right_end,
        ]
        for point in joint_points:
            self._draw_circle(painter, point, 6, QColor(240, 240, 240), fill=True)

        hr = app_state.get_hr_snapshot()
        hr_stale = (time.time() - hr["last_seen"]) > HR_STALE_TIMEOUT_SEC if hr["last_seen"] else True
        torso_center = ((neck[0] + hip_center[0]) / 2.0, (neck[1] + hip_center[1]) / 2.0)
        self._draw_heart(painter, torso_center, hr.get("bpm"), hr.get("connected"), hr_stale)

    def _draw_line(self, painter, start, end, color, width: int):
        pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QPointF(start[0], start[1]), QPointF(end[0], end[1]))

    def _draw_circle(self, painter, center, radius: int, color, width: int = 1, fill: bool = False):
        pen = QPen(color, width)
        painter.setPen(pen)
        painter.setBrush(color if fill else Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(center[0], center[1]), radius, radius)

    def _draw_heart(self, painter, center, bpm, connected, stale):
        label = str(bpm) if bpm is not None and connected and not stale else "--"
        painter.save()

        cx, cy = center
        heart_rect = self.rect().adjusted(0, 0, 0, 0)
        heart_rect.setLeft(int(cx - 70))
        heart_rect.setRight(int(cx + 70))
        heart_rect.setTop(int(cy - 70))
        heart_rect.setBottom(int(cy + 70))

        heart_font = QFont("Arial", 90)
        heart_font.setBold(True)
        painter.setFont(heart_font)
        painter.setPen(QColor(255, 70, 90))
        painter.drawText(heart_rect, Qt.AlignmentFlag.AlignCenter, "♥")

        bpm_font = QFont("Arial", 24)
        bpm_font.setBold(True)
        painter.setFont(bpm_font)
        painter.setPen(QColor(0, 0, 0))
        painter.drawText(heart_rect, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()


class GpsMapWidget(BodyTrackerCard):
    def __init__(self, runtime, parent=None):
        super().__init__("GPS Map", parent)
        self.runtime = runtime
        self.setMinimumSize(420, 420)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(24, 28, 34))
        self._draw_title(painter)

        snapshot = self.runtime.app_state.get_gps_snapshot()
        history = snapshot.get("history", [])
        provider = snapshot.get("provider")
        provider_stale = snapshot.get("provider_stale", True)

        content_rect = self.rect().adjusted(14, 34, -14, -14)
        painter.setPen(QPen(QColor(110, 120, 140), 1))
        painter.setBrush(QColor(20, 24, 30))
        painter.drawRoundedRect(content_rect, 10, 10)

        center_lat = snapshot.get("latitude")
        center_lon = snapshot.get("longitude")
        if center_lat is None or center_lon is None:
            if history:
                center_lat, center_lon = history[-1]

        if center_lat is None or center_lon is None:
            painter.setPen(QColor(200, 200, 210))
            painter.drawText(content_rect, Qt.AlignmentFlag.AlignCenter, "No GPS history yet")
            return

        map_half_range_m = GPS_MAP_RANGE_KM * 1000.0

        def latlon_to_local_m(lat: float, lon: float):
            earth_radius_m = 6371000.0
            dlat = math.radians(lat - center_lat)
            dlon = math.radians(lon - center_lon)
            x = dlon * math.cos(math.radians(center_lat)) * earth_radius_m
            y = dlat * earth_radius_m
            return x, y

        def map_point(lat: float, lon: float):
            x_m, y_m = latlon_to_local_m(lat, lon)
            nx = (x_m + map_half_range_m) / (2.0 * map_half_range_m)
            ny = (y_m + map_half_range_m) / (2.0 * map_half_range_m)
            x = content_rect.left() + nx * content_rect.width()
            y = content_rect.bottom() - ny * content_rect.height()
            return QPointF(x, y)

        # Grid and center crosshair for a fixed map frame.
        painter.setPen(QPen(QColor(70, 80, 95), 1))
        grid_steps = 6
        for step in range(1, grid_steps):
            frac = step / grid_steps
            x = content_rect.left() + frac * content_rect.width()
            y = content_rect.top() + frac * content_rect.height()
            painter.drawLine(QPointF(x, content_rect.top()), QPointF(x, content_rect.bottom()))
            painter.drawLine(QPointF(content_rect.left(), y), QPointF(content_rect.right(), y))

        center_x = content_rect.left() + (content_rect.width() / 2.0)
        center_y = content_rect.top() + (content_rect.height() / 2.0)
        painter.setPen(QPen(QColor(255, 200, 80, 170), 1.5))
        painter.drawLine(QPointF(center_x - 14, center_y), QPointF(center_x + 14, center_y))
        painter.drawLine(QPointF(center_x, center_y - 14), QPointF(center_x, center_y + 14))

        painter.setPen(QPen(QColor(90, 255, 120, 120), 2))
        if len(history) > 1:
            for index in range(1, len(history)):
                painter.drawLine(map_point(*history[index - 1]), map_point(*history[index]))

        current_lat = snapshot.get("latitude")
        current_lon = snapshot.get("longitude")
        if current_lat is not None and current_lon is not None:
            current_point = map_point(current_lat, current_lon)
            painter.setBrush(QColor(80, 220, 110))
            painter.drawEllipse(current_point, 6, 6)
            painter.setPen(QPen(QColor(220, 255, 240, 170), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(current_point, 11, 11)

        meta_font = QFont("Arial", 10)
        painter.setFont(meta_font)
        painter.setPen(QColor(210, 210, 220))
        speed_mps = snapshot.get("speed_mps")
        speed_kmh = snapshot.get("speed_kmh")
        accel_mps2 = snapshot.get("accel_mps2")
        provider_label = provider or "none"
        provider_state = "stale" if provider_stale and provider_label != "simulation" else "live"
        meta_lines = [
            f"Provider: {provider_label} ({provider_state})",
            f"Map: {(GPS_MAP_RANGE_KM * 2.0):.0f}km x {(GPS_MAP_RANGE_KM * 2.0):.0f}km",
        ]
        if speed_mps is not None:
            meta_lines.append(f"Speed: {speed_mps:.2f} m/s")
        if speed_kmh is not None:
            meta_lines.append(f"Speed: {speed_kmh:.2f} km/h")
        if accel_mps2 is not None:
            meta_lines.append(f"Accel: {accel_mps2:.2f} m/s²")

        y = content_rect.top() + 20
        for line in meta_lines:
            painter.drawText(content_rect.left() + 10, y, line)
            y += 16


class HeartRateGraphWidget(BodyTrackerCard):
    def __init__(self, runtime, parent=None):
        super().__init__("Heart Rate", parent)
        self.runtime = runtime
        self.history = deque()
        self.history_window_sec = 10.0
        self.setMinimumHeight(180)

    def push_sample(self):
        now = time.time()
        hr = self.runtime.app_state.get_hr_snapshot()
        bpm = hr["bpm"] if hr["connected"] and hr["bpm"] is not None else None
        self.history.append((now, bpm))

        cutoff = now - self.history_window_sec
        while self.history and self.history[0][0] < cutoff:
            self.history.popleft()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(24, 28, 34))
        self._draw_title(painter)

        content = self.rect().adjusted(14, 34, -14, -14)
        painter.setPen(QPen(QColor(110, 120, 140), 1))
        painter.setBrush(QColor(20, 24, 30))
        painter.drawRoundedRect(content, 10, 10)

        hr = self.runtime.app_state.get_hr_snapshot()
        now = time.time()
        stale = (now - hr["last_seen"]) > HR_STALE_TIMEOUT_SEC if hr["last_seen"] else True
        self.push_sample()

        if len(self.history) < 2:
            painter.setPen(QColor(200, 200, 210))
            painter.drawText(content, Qt.AlignmentFlag.AlignCenter, "Waiting for heart-rate data")
            return

        bpm_values = [value for _, value in self.history if value is not None]
        if not bpm_values:
            painter.setPen(QColor(200, 200, 210))
            painter.drawText(content, Qt.AlignmentFlag.AlignCenter, "Heart rate not connected")
            return

        bpm_min = 45.0
        bpm_max = 180.0

        def bpm_to_y(bpm):
            clamped = max(bpm_min, min(bpm_max, bpm))
            frac = (clamped - bpm_min) / (bpm_max - bpm_min)
            return content.bottom() - frac * content.height()

        t0 = self.history[0][0]
        t1 = self.history[-1][0]
        span = max(1e-6, t1 - t0)

        painter.setPen(QPen(QColor(90, 255, 140, 220), 2))
        last_point = None
        for ts, bpm in self.history:
            if bpm is None:
                last_point = None
                continue
            x = content.left() + ((ts - t0) / span) * content.width()
            y = bpm_to_y(float(bpm))
            point = QPointF(x, y)
            if last_point is not None:
                painter.drawLine(last_point, point)
            last_point = point

        painter.setFont(QFont("Arial", 18, QFont.Weight.Bold))
        painter.setPen(QColor(240, 240, 240))
        label = str(hr["bpm"]) if hr["bpm"] is not None and hr["connected"] and not stale else "--"
        painter.drawText(content.adjusted(16, 12, -16, -12), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, label)
