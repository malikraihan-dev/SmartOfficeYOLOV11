"""Validated settings persisted independently of device state."""
import json
import math

from database import connect_database, resolve_database_target
from camera_sources import MAX_CAMERA_INDEX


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


class SettingsStore:
    validators = {"detection": validate_detection, "audio": validate_audio, "camera": validate_camera,
                  "thresholds": validate_thresholds}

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
