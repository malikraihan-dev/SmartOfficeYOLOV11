"""Record ingest diagnostics and warning episodes when real telemetry arrives."""

import json
from datetime import datetime, timezone
from statistics import fmean

from flask import g, jsonify

from room_insights import DEFAULT_THRESHOLDS, METRICS, STALE_SECONDS, analyze_readings, parse_time

BUCKET_SECONDS = 300
SENSOR_COLUMNS = 'timestamp, co2_ppm, temperature_c, humidity_percent'
REAL_SENSOR = 'timestamp NOT IN (SELECT timestamp FROM sensor_seed_examples)'


def init_room_history_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS room_ingest (
        id INTEGER PRIMARY KEY, last_seen REAL, transport TEXT, gap_seconds REAL, warning_started REAL
    )''')
    db.execute('INSERT INTO room_ingest (id) VALUES (1) ON CONFLICT (id) DO NOTHING')
    db.execute('''CREATE TABLE IF NOT EXISTS room_warnings (
        started_at REAL PRIMARY KEY, level INTEGER NOT NULL, ended_at REAL, end_reason TEXT
    )''')


def from_epoch(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='microseconds')


def read_sensor_window(db, start, end):
    return db.execute(f'''SELECT {SENSOR_COLUMNS} FROM sensor_readings
        WHERE julianday(timestamp) BETWEEN julianday(?) AND julianday(?) AND {REAL_SENSOR}
        ORDER BY julianday(timestamp), id''', (from_epoch(start), from_epoch(end))).fetchall()


def record_sensor_reading(db_connect, reading, transport, *, clock=None):
    db = db_connect()
    try:
        with db:
            # Serializes the state transition across both transports and database engines.
            previous = db.execute('UPDATE room_ingest SET id=1 WHERE id=1 RETURNING *').fetchone()
            now = clock() if clock else datetime.now(timezone.utc).timestamp()
            last_seen = previous['last_seen']
            if last_seen is not None:
                now = max(now, last_seen + .000001)
            sampled_at = from_epoch(now)
            db.execute(f'INSERT INTO sensor_readings ({SENSOR_COLUMNS},source) VALUES (?,?,?,?,?)',
                       (sampled_at, *(reading[key] for key in METRICS), 'scd40'))
            config = db.execute("SELECT value FROM runtime_settings WHERE name='thresholds'").fetchone()
            thresholds = json.loads(config[0]) if config else DEFAULT_THRESHOLDS
            rows = [dict(row) for row in read_sensor_window(db, now - 1800, now + .000001)]
            analysis = analyze_readings(rows, thresholds, live=True, include_forecast=False)
            warning_started = record_warning(db, previous, analysis['observed'], now)
            db.execute('UPDATE room_ingest SET last_seen=?, transport=?, gap_seconds=?, warning_started=? WHERE id=1',
                       (now, transport, now - last_seen if last_seen is not None else None, warning_started))
        return sampled_at
    finally:
        db.close()


def update_sensor_state(system_state, state_lock, reading, sampled_at, transport):
    with state_lock:
        if transport == 'MQTT':
            system_state['mqtt_last_message_at'] = max(sampled_at, system_state.get('mqtt_last_message_at') or '')
        if sampled_at >= (system_state.get('sensor_updated_at') or ''):
            system_state.update({key: round(reading[key], 1) for key in METRICS},
                                sensor_status='Data SCD40 diterima', sensor_updated_at=sampled_at)


def record_warning(db, previous, level, now):
    started = previous['warning_started']
    if started is not None:
        warning = db.execute('SELECT level FROM room_warnings WHERE started_at=?', (started,)).fetchone()
        expires = previous['last_seen'] + STALE_SECONDS
        if now <= expires and level == warning['level']:
            return started
        ended_at, reason = (expires, 'gap') if now > expires else (now, 'changed' if level else 'normal')
        db.execute('UPDATE room_warnings SET ended_at=?,end_reason=? WHERE started_at=?', (ended_at, reason, started))
    if level:
        db.execute('INSERT INTO room_warnings (started_at,level) VALUES (?,?)', (now, level))
        return now
    return None


def activity_timeline(db, now):
    end = int(now // BUCKET_SECONDS) * BUCKET_SECONDS
    start = end - 23 * BUCKET_SECONDS
    buckets = {at: {'at': at, 'co2_ppm': [], 'temperature_c': [], 'people': [], 'entries': 0}
               for at in range(start, end + 1, BUCKET_SECONDS)}
    for row in read_sensor_window(db, start, now):
        at = parse_time(row['timestamp'])
        if at is not None and start <= at <= now:
            bucket = buckets[int(at // BUCKET_SECONDS) * BUCKET_SECONDS]
            for key in ('co2_ppm', 'temperature_c'):
                bucket[key].append(row[key])
    bounds = (from_epoch(start), from_epoch(now), 'seed-%')
    for row in db.execute('''SELECT sampled_at, person_count FROM occupancy_samples
        WHERE julianday(sampled_at) BETWEEN julianday(?) AND julianday(?) AND session_id NOT LIKE ?''', bounds):
        at = parse_time(row['sampled_at'])
        if at is not None and start <= at <= now:
            buckets[int(at // BUCKET_SECONDS) * BUCKET_SECONDS]['people'].append(row['person_count'])
    for row in db.execute('''SELECT entered_at FROM zone_visits
        WHERE julianday(entered_at) BETWEEN julianday(?) AND julianday(?) AND session_id NOT LIKE ?''', bounds):
        at = parse_time(row['entered_at'])
        if at is not None and start <= at <= now:
            buckets[int(at // BUCKET_SECONDS) * BUCKET_SECONDS]['entries'] += 1
    for bucket in buckets.values():
        if not bucket['people'] and not bucket['entries']:
            bucket['entries'] = None
        for key in ('co2_ppm', 'temperature_c', 'people'):
            bucket[key] = round(fmean(bucket[key]), 1) if bucket[key] else None
    return list(buckets.values())


def register_room_history(app, db_connect, state_lock, system_state):
    @app.get('/api/sensors/history')
    def room_history():
        now = datetime.now(timezone.utc).timestamp()
        admin = g.admin_session['user']['role'] == 'admin'
        with state_lock:
            mqtt = system_state.get('mqtt_status') if admin else None
        db = db_connect()
        try:
            if db.is_postgres:
                db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            else:
                db.execute('BEGIN')
            ingest = dict(db.execute('SELECT last_seen, transport, gap_seconds FROM room_ingest WHERE id=1').fetchone())
            last_seen = ingest['last_seen']
            ingest['state'] = 'waiting' if last_seen is None else 'stale' if now - last_seen > STALE_SECONDS else 'live'
            warnings = [dict(row) for row in db.execute('SELECT * FROM room_warnings ORDER BY started_at DESC LIMIT 20')]
            for warning in warnings:
                if warning['ended_at'] is None and ingest['state'] == 'stale':
                    warning.update(ended_at=last_seen + STALE_SECONDS, end_reason='gap')
            return jsonify(ingest={**ingest, 'mqtt': mqtt}, warnings=warnings,
                           activity=activity_timeline(db, now) if admin else None, checked_at=now)
        finally:
            db.close()
