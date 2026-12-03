"""Validated settings persisted independently of device state."""
import json
import math

from database import connect_database, resolve_database_target
from camera_sources import MAX_CAMERA_INDEX
from vision_pipeline import ALL_SUPPORTED_GESTURES, SMART_OFFICE_GESTURE_PRESET


def validate_detection(data):
    if not isinstance(data, dict):
        raise ValueError("Payload harus berupa objek JSON.")
    confidence = float(data["confidence"])
    zone = {key: float(data["zone"][key]) for key in ("x1", "y1", "x2", "y2")}
    if not math.isfinite(confidence) or not .1 <= confidence <= .9:
        raise ValueError("Confidence harus 10–90%.")
    if any(not math.isfinite(v) or not 0 <= v <= 1 for v in zone.values()):
        raise ValueError("Batas zona harus 0–100%.")
    if zone["x2"] - zone["x1"] < .1 or zone["y2"] - zone["y1"] < .1:
        raise ValueError("Lebar dan tinggi zona harus minimal 10%.")
    return {"confidence": confidence, "zone": zone}


def validate_audio(data):
    if not isinstance(data, dict):
        raise ValueError("Payload harus berupa objek JSON.")
    value = float(data["threshold_dbfs"])
    if not math.isfinite(value) or not -80 <= value <= -10:
        raise ValueError("Ambang harus antara -80 dan -10 dBFS.")
    return {"threshold_dbfs": value}


def validate_camera(data):
    if not isinstance(data, dict) or "index" not in data:
        raise ValueError("Pilih kamera atau opsi otomatis.")
    index = data["index"]
    if index is not None and (type(index) is not int or not 0 <= index <= MAX_CAMERA_INDEX):
        raise ValueError("Nomor kamera tidak valid.")
    return {"index": index}


def validate_thresholds(data):
    values = {name: float(data[name]) for name in ('co2_moderate', 'co2_high', 'temp_moderate', 'temp_high')}
    if not (0 < values['co2_moderate'] < values['co2_high'] <= 40000
            and -40 <= values['temp_moderate'] < values['temp_high'] <= 125):
        raise ValueError('Ambang tidak valid.')
    return values


def default_gesture_settings():
    return {
        "enabled": True,
        "confidence": 0.55,
        "confirm_frames": 2,
        "action_cooldown_sec": 10.0,
        "allowed_gestures": list(SMART_OFFICE_GESTURE_PRESET),
        "snapshot_action_enabled": True,
        "mqtt_publish_enabled": True,
    }


def validate_gesture(data):
    if not isinstance(data, dict):
        raise ValueError("Payload pengaturan gesture harus berupa objek JSON.")
    enabled = data.get("enabled")
    snapshot_action_enabled = data.get("snapshot_action_enabled")
    mqtt_publish_enabled = data.get("mqtt_publish_enabled")
    confirm_frames = data.get("confirm_frames")
    if type(enabled) is not bool:
        raise ValueError("Status aktif gesture harus berupa boolean.")
    if type(snapshot_action_enabled) is not bool or type(mqtt_publish_enabled) is not bool:
        raise ValueError("Pengaturan aksi gesture harus berupa boolean.")
    if type(confirm_frames) is not int or not 1 <= confirm_frames <= 6:
        raise ValueError("Konfirmasi gesture harus antara 1 dan 6 frame.")
    confidence = float(data["confidence"])
    if not math.isfinite(confidence) or not .25 <= confidence <= .95:
        raise ValueError("Confidence gesture harus 25–95%.")
    cooldown = float(data["action_cooldown_sec"])
    if not math.isfinite(cooldown) or not 2.0 <= cooldown <= 60.0:
        raise ValueError("Cooldown aksi gesture harus 2–60 detik.")
    raw_allowed = data.get("allowed_gestures")
    if not isinstance(raw_allowed, list):
        raise ValueError("Daftar kelas gesture harus berupa array.")
    supported = set(ALL_SUPPORTED_GESTURES)
    allowed = []
    seen = set()
    for item in raw_allowed:
        if not isinstance(item, str):
            raise ValueError("Nama kelas gesture harus berupa teks.")
        normalized = item.strip().lower().replace(" ", "_")
        if normalized not in supported:
            raise ValueError(f"Kelas gesture tidak dikenal: {item}")
        if normalized not in seen:
            seen.add(normalized)
            allowed.append(normalized)
    return {
        "enabled": enabled,
        "confidence": round(confidence, 4),
        "confirm_frames": confirm_frames,
        "action_cooldown_sec": round(cooldown, 1),
        "allowed_gestures": allowed,
        "snapshot_action_enabled": snapshot_action_enabled,
        "mqtt_publish_enabled": mqtt_publish_enabled,
    }


class SettingsStore:
    validators = {"detection": validate_detection, "audio": validate_audio, "camera": validate_camera,
                  "thresholds": validate_thresholds, "gesture": validate_gesture}

    def __init__(self, path):
        self.path = resolve_database_target(path)
        db = connect_database(self.path)
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS runtime_settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        finally:
            db.close()

    def save(self, name, value):
        value = self.validators[name](value)
        db = connect_database(self.path)
        try:
            with db:
                db.execute(
                    "INSERT INTO runtime_settings VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                    (name, json.dumps(value, allow_nan=False)),
                )
        finally:
            db.close()
        return value

    def load(self, name, default):
        db = connect_database(self.path)
        try:
            row = db.execute("SELECT value FROM runtime_settings WHERE name=?", (name,)).fetchone()
        finally:
            db.close()
        return self.validators[name](json.loads(row[0]) if row else default)

    def contains(self, name):
        db = connect_database(self.path)
        try:
            return db.execute("SELECT 1 FROM runtime_settings WHERE name=?", (name,)).fetchone() is not None
        finally:
            db.close()
