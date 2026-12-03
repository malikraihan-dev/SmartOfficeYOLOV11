"""Browser fixtures + REAL admin auth, all in a temporary database; no devices."""
import sys
from pathlib import Path
import tempfile
import logging
from datetime import datetime, timezone, timedelta
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from flask import Flask, jsonify, request, Response
from admin_auth import AdminStore, register_admin_auth

temp = tempfile.TemporaryDirectory()
store = AdminStore(Path(temp.name) / 'auth.db')
store.set_admin('admin', 'test-admin-password-2026')
app = Flask(__name__, static_folder=None)
logging.getLogger('werkzeug').setLevel(logging.ERROR)
app.config['ADMIN_WEB_ORIGINS'] = ['http://127.0.0.1:3100']
register_admin_auth(app, store)
mode, calls = {}, []


@app.get('/health')
def health():
    return jsonify(ok=True)


@app.post('/test/control')
def control():
    mode.clear()
    mode.update(request.get_json() or {})
    calls.clear()
    return jsonify(ok=True)


@app.get('/test/calls')
def call_log():
    return jsonify(calls)


@app.route('/api/<path:rest>', methods=['GET', 'POST'])
def fixture(rest):
    path = '/api/' + rest
    calls.append(dict(path=path, method=request.method, body=request.get_json(silent=True)))
    if mode.get('offline'):
        return jsonify(message='Server uji tidak tersedia.'), 503
    now = datetime.now(timezone.utc)
    if rest == 'member/status':
        return jsonify(co2_ppm=720, temperature_c=25.4, humidity_percent=52.3,
                       sensor_updated_at=None, sensor_status='Mode demo (data dummy)')
    if rest == 'camera/devices':
        return jsonify(indices=mode.get('camera_indices', [0] if mode.get('live') else []),
                       selected=mode.get('camera_selected'), scanning=False, enabled=mode.get('camera_enabled', True), stopping=False)
    if rest == 'camera/power':
        mode['camera_enabled'] = request.json['enabled']
        return jsonify(enabled=mode['camera_enabled'])
    if rest == 'sensors/insights':
        sample = dict(co2_ppm=1250, temperature_c=29.4, humidity_percent=53)
        has_forecast = mode.get('forecast')
        return jsonify(latest=dict(timestamp=now.isoformat(), **sample) if has_forecast else None,
                       summary=dict(count=10, **sample) if has_forecast else dict(count=0),
                       thresholds=dict(co2_moderate=1000, co2_high=1500, temp_moderate=29, temp_high=33),
                       sensor='live' if has_forecast else 'waiting', observed=1 if has_forecast else None,
                       pending_high=False, samples=10 if has_forecast else 0,
                       forecast=dict(level=2, horizon_minutes=15, values=dict(co2_ppm=1620, temperature_c=30, humidity_percent=54)) if has_forecast else None,
                       occupancy=dict(people=4, recent_entries=2) if has_forecast else None)
    if rest == 'sensors/history':
        at = now.timestamp()
        if not mode.get('forecast'):
            return jsonify(checked_at=at, ingest=dict(state='waiting', last_seen=None, transport=None, gap_seconds=None, mqtt=None),
                           warnings=[], activity=[])
        return jsonify(checked_at=at, ingest=dict(state='live', last_seen=at - 2, transport='MQTT', gap_seconds=5, mqtt='MQTT aktif'),
                       warnings=[dict(started_at=at - 120, ended_at=at - 60, level=2, end_reason='normal')],
                       activity=[dict(at=int(at // 300) * 300, co2_ppm=1520, temperature_c=29, people=4, entries=2)])
    if rest == 'camera/scan':
        mode['camera_indices'] = [0, 1]
        return jsonify(scanning=True), 202
    if rest == 'camera/source':
        mode['camera_selected'] = request.json['index']
        return jsonify(index=mode['camera_selected'])
    if rest == 'status':
        return jsonify(person_count=3, person_confidence=87, visual_activity='Aktivitas di zona kerja',
            co2_ppm=720, temperature_c=25.4, humidity_percent=52.3,
            sensor_status='Data SCD40 diterima' if mode.get('live') else 'Mode demo (data dummy)',
            sensor_updated_at=('2020-01-01T00:00:00Z' if mode.get('stale') else now.isoformat()) if mode.get('live') else None,
            camera_status='Kamera terhubung' if mode.get('live') else 'Kamera belum tersedia', last_frame_at=now.isoformat() if mode.get('live') else None,
            camera_index=(mode.get('camera_selected') or 0) if mode.get('live') else None, camera_configured_stream=False,
            snapshots=[], camera_fps=24, inference_ms=22, inference_device='cuda:0 (NVIDIA RTX A3000 Laptop GPU)', inference_half=True,
            dark_frame=False, frame_brightness=90,
            final_validation='Orang terdeteksi pada area kerja', dark_frame_events=0,
            audio_available=True, audio_status='Mikrofon aktif', audio_label='quiet', audio_level_dbfs=-48,
            audio_threshold_dbfs=-42, audio_calibration_progress=0, detection_confidence_threshold=.35,
            zone_config=dict(x1=.12, y1=.15, x2=.88, y2=.92), model_name='yolo11s-pose.pt',
            pose_enabled=True, postures=['Duduk', 'Duduk', 'Berdiri'], dominant_posture='Duduk',
            gesture_enabled=True, gesture_model_name='YOLOv10n_gestures.pt',
            active_gestures=[dict(track_id=1, gesture='like', label='Setuju (Jempol)', confidence=91.2)],
            dominant_gesture='Setuju (Jempol)',
            recent_gestures=[dict(track_id=1, gesture='like', label='Setuju (Jempol)', confidence=91.2, detected_at=now.isoformat(), action=None)],
            gesture_settings=dict(
                enabled=True, confidence=0.55, confirm_frames=2, action_cooldown_sec=10.0,
                allowed_gestures=['like', 'dislike', 'ok', 'palm', 'stop', 'peace', 'take_picture', 'call', 'mute', 'timeout'],
                snapshot_action_enabled=True, mqtt_publish_enabled=True,
            ),
            gesture_catalog=[
                dict(key='like', label='Setuju (Jempol)'),
                dict(key='dislike', label='Tidak setuju'),
                dict(key='ok', label='OK'),
                dict(key='palm', label='Telapak terbuka'),
                dict(key='stop', label='Berhenti'),
                dict(key='peace', label='Damai (Peace)'),
                dict(key='take_picture', label='Ambil foto'),
                dict(key='call', label='Panggilan'),
                dict(key='mute', label='Senyap (Mute)'),
                dict(key='timeout', label='Jeda (Timeout)'),
            ],
            gesture_preset_smart_office=['like', 'dislike', 'ok', 'palm', 'stop', 'peace', 'take_picture', 'call', 'mute', 'timeout'],
            gesture_mqtt_topic='smartoffice/gesture/events',
            privacy_blur_mode='soft_frosted',
            zone_duration_sec=120, zone_entries_today=4, zone_exits_today=1)
    if rest == 'sensors/dataset':
        return jsonify(total_rows=100 if mode.get('populated') else 0, first_at=now.isoformat() if mode.get('populated') else None,
            last_at=now.isoformat() if mode.get('populated') else None, source='scd40',
            rows=[dict(id=100-i, timestamp=(now-timedelta(minutes=i)).isoformat(), co2_ppm=720+i,
                       temperature_c=25.4, humidity_percent=52.3, source='scd40') for i in range(12)] if mode.get('populated') else [],
            forecast_status='not_connected', horizon_minutes=5, note='Jumlah baris bukan jaminan kesiapan training.')
    if rest == 'evaluation':
        count = 23 if mode.get('many_samples') else 1 if mode.get('populated') else 0
        page_size = int(request.args.get('per_page', 10))
        pages = max((count + page_size - 1) // page_size, 1)
        page = min(max(int(request.args.get('page', 1)), 1), pages)
        ids = list(range(count, 0, -1))[(page - 1) * page_size:page * page_size]
        return jsonify(reviewed_samples=0, pending_count=count, status=request.args.get('status', 'pending'),
            page=page, per_page=page_size, total=count, pages=pages,
            samples=[dict(id=i, captured_at=now.isoformat(), predicted_count=2, confidence=0.86,
                          activity='Aktif', image_url='/training_data/missing.jpg' if i == 21 and mode.get('many_samples') else '/training_data/test.svg', actual_count=None) for i in ids])
    if rest == 'audio/evaluation':
        return jsonify(available=True, accuracy_percent=None, reviewed_samples=0, class_metrics={},
            samples=[dict(id=1, sampled_at=now.isoformat(), level_dbfs=-48, predicted_label='quiet', actual_label=None)] if mode.get('populated') else [])
    if rest == 'training/export' and not mode.get('populated'):
        return jsonify(message='Belum ada foto dataset. Ambil foto terlebih dahulu.'), 404
    if rest in ('sensors/export', 'training/export', 'export/colab') or rest.startswith('sensors/assets/'):
        return Response('timestamp,co2_ppm,temperature_c,humidity_percent,source\n', mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename="test.csv"'})
    if request.method == 'POST':
        return jsonify(status='ok', image_count=1)
    return jsonify(message='Not found'), 404


@app.get('/video_feed')
@app.get('/training_data/<path:filename>')
def picture(filename=None):
    if request.path == '/video_feed' and not mode.get('live'):
        return Response('Test camera unavailable', status=503)
    if filename == 'missing.jpg':
        return Response('Not found', status=404)
    return Response('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect width="640" height="360" fill="#284e38"/><text x="220" y="180" fill="white">TEST CAMERA FIXTURE</text></svg>', mimetype='image/svg+xml')


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5051, threaded=True, use_reloader=False)
