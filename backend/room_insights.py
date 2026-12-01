"""Summaries and short projections from timestamped SCD40 readings."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import fmean

from flask import g, jsonify, request

METRICS = {'co2_ppm': (0, 40000), 'temperature_c': (-40, 125), 'humidity_percent': (0, 100)}
HORIZON = 15
STALE_SECONDS = 30
DEFAULT_THRESHOLDS = {'co2_moderate': 1000, 'co2_high': 1500, 'temp_moderate': 29, 'temp_high': 33}


def parse_time(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.timestamp() if parsed.tzinfo is not None else None
    except (AttributeError, ValueError, OverflowError):
        return None


def minute_readings(rows):
    minutes = defaultdict(list)
    for row in rows:
        timestamp = parse_time(row['timestamp'])
        if timestamp is not None:
            minutes[int(timestamp // 60)].append(row)
    return [(minute, {metric: fmean(row[metric] for row in group) for metric in METRICS})
            for minute, group in sorted(minutes.items())]


def threshold_levels(reading, thresholds):
    return {metric: 2 if reading[metric] >= thresholds[prefix + '_high'] else
            1 if reading[metric] >= thresholds[prefix + '_moderate'] else 0
            for metric, prefix in (('co2_ppm', 'co2'), ('temperature_c', 'temp'))}


def analyze_readings(rows, thresholds, *, live, include_forecast=True):
    if not live or not rows:
        return {'observed': None, 'pending_high': False, 'forecast': None, 'samples': 0}
    buckets = minute_readings(rows)
    latest = rows[-1]
    levels = threshold_levels(latest, thresholds)
    recent = buckets[-3:]
    continuous = len(recent) == 3 and recent[-1][0] - recent[0][0] == 2
    sustained = continuous and any(level == 2 and all(threshold_levels(reading, thresholds)[metric] == 2
                              for _, reading in recent) for metric, level in levels.items())
    result = {'observed': 2 if sustained else min(1, max(levels.values())),
              'pending_high': 2 in levels.values() and not sustained, 'forecast': None, 'samples': len(buckets)}
    if not include_forecast or len(buckets) < 6 or any(b[0] - a[0] > 5 for a, b in zip(buckets, buckets[1:])):
        return result
    time_points = [minute - buckets[-1][0] for minute, _ in buckets]
    center = fmean(time_points)
    time_variance = sum((point - center) ** 2 for point in time_points)
    projected = {}
    for metric, (minimum, maximum) in METRICS.items():
        values = [reading[metric] for _, reading in buckets]
        slope = sum((point - center) * value for point, value in zip(time_points, values)) / time_variance
        projected[metric] = round(max(minimum, min(maximum, latest[metric] + HORIZON * slope)), 1)
    result['forecast'] = {'horizon_minutes': HORIZON, 'values': projected,
                          'level': max(threshold_levels(projected, thresholds).values())}
    return result


def register_room_insights(app, db_connect, settings_store, system_state, state_lock):
    @app.get('/api/sensors/insights')
    def room_insights():
        now = datetime.now(timezone.utc)
        thresholds = settings_store.load('thresholds', DEFAULT_THRESHOLDS)
        with state_lock:
            updated = parse_time(system_state['sensor_updated_at'])
            camera_at = parse_time(system_state['last_frame_at'])
            camera_live = system_state['camera_status'] == 'Kamera terhubung' and camera_at is not None and 0 <= now.timestamp() - camera_at < 15
            people = system_state['person_count']
        db = db_connect()
        try:
            params = ((now - timedelta(hours=24)).isoformat(), now.isoformat())
            summary = db.execute('''WITH day AS (
                SELECT * FROM sensor_readings WHERE julianday(timestamp) BETWEEN julianday(?) AND julianday(?)
                AND timestamp NOT IN (SELECT timestamp FROM sensor_seed_examples)
            ) SELECT COUNT(*) AS count, MAX(co2_ppm) AS co2_ppm, MAX(temperature_c) AS temperature_c,
                        MAX(humidity_percent) AS humidity_percent,
                        (SELECT timestamp FROM day ORDER BY co2_ppm DESC, julianday(timestamp) DESC LIMIT 1) AS co2_ppm_at,
                        (SELECT timestamp FROM day ORDER BY temperature_c DESC, julianday(timestamp) DESC LIMIT 1) AS temperature_c_at,
                        (SELECT timestamp FROM day ORDER BY humidity_percent DESC, julianday(timestamp) DESC LIMIT 1) AS humidity_percent_at
                FROM day''', params).fetchone()
            rows = [dict(row) for row in db.execute('''SELECT timestamp, co2_ppm, temperature_c, humidity_percent
                FROM sensor_readings WHERE julianday(timestamp) BETWEEN julianday(?) AND julianday(?)
                AND timestamp NOT IN (SELECT timestamp FROM sensor_seed_examples)
                ORDER BY julianday(timestamp), id''', ((now - timedelta(minutes=30)).isoformat(), params[1]))]
            latest = rows[-1] if rows else db.execute('''SELECT timestamp, co2_ppm, temperature_c, humidity_percent
                FROM sensor_readings WHERE julianday(timestamp) <= julianday(?)
                AND timestamp NOT IN (SELECT timestamp FROM sensor_seed_examples)
                ORDER BY julianday(timestamp) DESC, id DESC LIMIT 1''', (params[1],)).fetchone()
            occupancy = None
            if camera_live and g.admin_session['user']['role'] == 'admin':
                entries = db.execute('''SELECT COUNT(*) FROM zone_visits WHERE julianday(entered_at)
                    BETWEEN julianday(?) AND julianday(?)''', ((now - timedelta(minutes=5)).isoformat(), params[1])).fetchone()[0]
                occupancy = {'people': people, 'recent_entries': entries}
        finally:
            db.close()
        live = bool(rows) and updated is not None and 0 <= now.timestamp() - updated <= STALE_SECONDS
        latest_at = parse_time(latest['timestamp']) if latest else None
        live = live and latest_at is not None and now.timestamp() - latest_at <= STALE_SECONDS
        return jsonify(latest=dict(latest) if latest else None, summary=dict(summary), thresholds=thresholds,
                       sensor='live' if live else 'stale' if latest else 'waiting',
                       occupancy=occupancy, **analyze_readings(rows, thresholds, live=live))

    @app.post('/api/sensors/thresholds')
    def save_sensor_thresholds():
        try:
            return jsonify(settings_store.save('thresholds', request.get_json(silent=True)))
        except (ValueError, TypeError, KeyError, OverflowError):
            return jsonify(message='Isi ambang yang valid. Ambang Bahaya harus lebih tinggi dari Sedang.'), 400
