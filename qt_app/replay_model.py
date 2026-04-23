import json
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from brain import compute_target_angle, get_source_device_id_for_limb
from config import (
    ALL_LIMBS,
    DEFAULT_ANGLES_DEG,
    GPS_ACCEL_EMA_ALPHA,
    GPS_HISTORY_MAX_POINTS,
    GPS_METRICS_MAX_DT_SEC,
    GPS_METRICS_MIN_DT_SEC,
    GPS_PROVIDER_STALE_TIMEOUT_SEC,
    GPS_SPEED_EMA_ALPHA,
)


@dataclass
class ReplayDeviceSample:
    device_id: str
    pitch_rad: float
    last_seen: float
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accel_abs_avg: Optional[float] = None


class ReplaySession:
    def __init__(self):
        self.file_path: str = ""
        self.events: List[Dict] = []
        self.first_ts: float = 0.0
        self.last_ts: float = 0.0
        self.duration_sec: float = 0.0
        self.current_elapsed_sec: float = 0.0
        self.playing: bool = False

        self.latest_by_device: Dict[str, ReplayDeviceSample] = {}
        self.smoothed_angles_deg: Dict[str, float] = {
            limb: DEFAULT_ANGLES_DEG[limb] for limb in ALL_LIMBS
        }
        self.hr_bpm: Optional[int] = None
        self.hr_last_seen: float = 0.0
        self.hr_connected: bool = False
        self.gps_history: List[Tuple[float, float]] = []
        self.gps_provider_device: Optional[str] = None
        self.gps_provider_last_seen: float = 0.0
        self.gps_speed_mps: Optional[float] = None
        self.gps_accel_mps2: Optional[float] = None
        self._gps_last_calc_ts: Optional[float] = None
        self._gps_last_calc_coord: Optional[Tuple[float, float]] = None

    @staticmethod
    def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        r = 6371000.0
        p1 = math.radians(lat1)
        p2 = math.radians(lat2)
        dp = math.radians(lat2 - lat1)
        dl = math.radians(lon2 - lon1)
        a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return r * c

    @staticmethod
    def _safe_float(value) -> Optional[float]:
        try:
            parsed = float(value)
            if not math.isfinite(parsed):
                return None
            return parsed
        except (TypeError, ValueError):
            return None

    def _normalize_event(self, raw: Dict) -> Optional[Dict]:
        if not isinstance(raw, dict):
            return None

        ts = self._safe_float(raw.get("ts"))
        event_type = raw.get("type")
        if ts is None or event_type not in {"sensor", "hr"}:
            return None

        normalized = {"ts": ts, "type": event_type}

        if event_type == "sensor":
            device_id = raw.get("device_id")
            pitch = self._safe_float(raw.get("pitch_rad"))
            if not isinstance(device_id, str) or pitch is None:
                return None
            normalized["device_id"] = device_id
            normalized["pitch_rad"] = pitch
            normalized["latitude"] = self._safe_float(raw.get("latitude"))
            normalized["longitude"] = self._safe_float(raw.get("longitude"))
            normalized["accel_abs_avg"] = self._safe_float(raw.get("accel_abs_avg"))
            return normalized

        if event_type == "hr":
            bpm = self._safe_float(raw.get("bpm"))
            if bpm is None:
                return None
            normalized["bpm"] = int(round(bpm))
            return normalized

    def load_file(self, path: str):
        parsed: List[Dict] = []
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError:
                    continue
                event = self._normalize_event(raw)
                if event is not None:
                    parsed.append(event)

        parsed.sort(key=lambda event: event["ts"])
        self.file_path = path
        self.events = parsed

        if not parsed:
            self.first_ts = 0.0
            self.last_ts = 0.0
            self.duration_sec = 0.0
        else:
            self.first_ts = parsed[0]["ts"]
            self.last_ts = parsed[-1]["ts"]
            self.duration_sec = max(0.0, self.last_ts - self.first_ts)

        self.current_elapsed_sec = 0.0
        self.playing = False
        self.seek(0.0)

    def _reset_replay_state(self):
        self.latest_by_device = {}
        self.smoothed_angles_deg = {limb: DEFAULT_ANGLES_DEG[limb] for limb in ALL_LIMBS}
        self.hr_bpm = None
        self.hr_last_seen = 0.0
        self.hr_connected = False
        self.gps_history = []
        self.gps_provider_device = None
        self.gps_provider_last_seen = 0.0
        self.gps_speed_mps = None
        self.gps_accel_mps2 = None
        self._gps_last_calc_ts = None
        self._gps_last_calc_coord = None

    def _append_gps_history(self, latitude: float, longitude: float):
        coordinate = (latitude, longitude)
        if self.gps_history and self.gps_history[-1] == coordinate:
            return
        self.gps_history.append(coordinate)
        if len(self.gps_history) > GPS_HISTORY_MAX_POINTS:
            del self.gps_history[:-GPS_HISTORY_MAX_POINTS]

    def _update_gps_metrics(self, ts: float, latitude: float, longitude: float):
        if self._gps_last_calc_ts is None or self._gps_last_calc_coord is None:
            self._gps_last_calc_ts = ts
            self._gps_last_calc_coord = (latitude, longitude)
            return

        dt = ts - self._gps_last_calc_ts
        if dt < GPS_METRICS_MIN_DT_SEC:
            return
        if dt > GPS_METRICS_MAX_DT_SEC:
            self._gps_last_calc_ts = ts
            self._gps_last_calc_coord = (latitude, longitude)
            return

        prev_lat, prev_lon = self._gps_last_calc_coord
        distance = self._haversine_m(prev_lat, prev_lon, latitude, longitude)
        inst_speed = distance / max(dt, 1e-6)

        prev_speed = self.gps_speed_mps if self.gps_speed_mps is not None else inst_speed
        smoothed_speed = prev_speed + (inst_speed - prev_speed) * GPS_SPEED_EMA_ALPHA

        inst_accel = (smoothed_speed - prev_speed) / max(dt, 1e-6)
        prev_accel = self.gps_accel_mps2 if self.gps_accel_mps2 is not None else inst_accel
        smoothed_accel = prev_accel + (inst_accel - prev_accel) * GPS_ACCEL_EMA_ALPHA

        self.gps_speed_mps = smoothed_speed
        self.gps_accel_mps2 = smoothed_accel
        self._gps_last_calc_ts = ts
        self._gps_last_calc_coord = (latitude, longitude)

    def _recompute_angles(self):
        for limb in ALL_LIMBS:
            device_id = get_source_device_id_for_limb(limb)
            if device_id is None:
                continue
            sample = self.latest_by_device.get(device_id)
            if sample is None:
                continue
            self.smoothed_angles_deg[limb] = compute_target_angle(limb, sample.pitch_rad)

    def _recompute_provider(self):
        newest_device_id = None
        newest_seen = 0.0
        for device_id, sample in self.latest_by_device.items():
            if sample.latitude is None or sample.longitude is None:
                continue
            if newest_device_id is None or sample.last_seen > newest_seen:
                newest_device_id = device_id
                newest_seen = sample.last_seen
        self.gps_provider_device = newest_device_id
        self.gps_provider_last_seen = newest_seen

    def _apply_event(self, event: Dict):
        event_type = event["type"]
        if event_type == "sensor":
            device_id = event["device_id"]
            sample = ReplayDeviceSample(
                device_id=device_id,
                pitch_rad=event["pitch_rad"],
                last_seen=event["ts"],
                latitude=event.get("latitude"),
                longitude=event.get("longitude"),
                accel_abs_avg=event.get("accel_abs_avg"),
            )
            self.latest_by_device[device_id] = sample
            self._recompute_provider()
            if self.gps_provider_device == device_id and sample.latitude is not None and sample.longitude is not None:
                self._append_gps_history(sample.latitude, sample.longitude)
                self._update_gps_metrics(event["ts"], sample.latitude, sample.longitude)
            self._recompute_angles()
            return

        if event_type == "hr":
            self.hr_bpm = event["bpm"]
            self.hr_connected = True
            self.hr_last_seen = event["ts"]
            return

    def seek(self, elapsed_sec: float):
        if self.duration_sec <= 0.0:
            self.current_elapsed_sec = 0.0
            self._reset_replay_state()
            return

        clamped_elapsed = max(0.0, min(self.duration_sec, elapsed_sec))
        target_ts = self.first_ts + clamped_elapsed

        self._reset_replay_state()
        for event in self.events:
            if event["ts"] > target_ts:
                break
            self._apply_event(event)

        self.current_elapsed_sec = clamped_elapsed

    def step(self, delta_sec: float):
        if not self.playing:
            return
        next_elapsed = self.current_elapsed_sec + max(0.0, delta_sec)
        if next_elapsed >= self.duration_sec:
            self.seek(self.duration_sec)
            self.playing = False
            return
        self.seek(next_elapsed)

    def get_hr_snapshot(self):
        return {
            "connected": self.hr_connected,
            "bpm": self.hr_bpm,
            "last_seen": self.hr_last_seen,
            "status_text": "connected" if self.hr_connected else "not connected",
        }

    def get_gps_snapshot(self):
        latitude = None
        longitude = None
        if self.gps_provider_device is not None:
            sample = self.latest_by_device.get(self.gps_provider_device)
            if sample is not None:
                latitude = sample.latitude
                longitude = sample.longitude

        current_ts = self.first_ts + self.current_elapsed_sec if self.first_ts else 0.0
        stale = True
        if self.gps_provider_last_seen > 0.0:
            stale = (current_ts - self.gps_provider_last_seen) > GPS_PROVIDER_STALE_TIMEOUT_SEC

        return {
            "provider": self.gps_provider_device,
            "provider_stale": stale,
            "latitude": latitude,
            "longitude": longitude,
            "history": list(self.gps_history),
            "markers": [],
            "speed_mps": self.gps_speed_mps,
            "speed_kmh": self.gps_speed_mps * 3.6 if self.gps_speed_mps is not None else None,
            "accel_mps2": self.gps_accel_mps2,
        }

    def snapshot_devices(self):
        return dict(self.latest_by_device)

    def get_smoothed_angles_copy(self):
        return dict(self.smoothed_angles_deg)

    def get_duration_label(self) -> str:
        return f"{self._format_mmss(self.current_elapsed_sec)} / {self._format_mmss(self.duration_sec)}"

    @staticmethod
    def _format_mmss(total_seconds: float) -> str:
        seconds = max(0, int(round(total_seconds)))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"
