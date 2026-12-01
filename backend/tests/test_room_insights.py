import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, g

from database import Database
from room_history import from_epoch, record_sensor_reading, register_room_history
from room_insights import DEFAULT_THRESHOLDS, analyze_readings, register_room_insights
from settings_store import SettingsStore


class RoomInsightsTests(unittest.TestCase):
    def make_rows(self, values):
        base = datetime.now(timezone.utc)
        return [dict(timestamp=(base - timedelta(minutes=len(values) - index - 1)).isoformat(),
                     co2_ppm=value, temperature_c=25, humidity_percent=50)
                for index, value in enumerate(values)]

    def test_one_spike_is_not_sustained_and_forecast_stays_distinct(self):
        spike = analyze_readings(self.make_rows([700, 720, 730, 750, 780, 1600]), DEFAULT_THRESHOLDS, live=True)
        self.assertEqual(spike['observed'], 1)
        self.assertTrue(spike['pending_high'])
        self.assertEqual(spike['forecast']['level'], 2)
        sustained = analyze_readings(self.make_rows([1520, 1600, 1590]), DEFAULT_THRESHOLDS, live=True)
        self.assertEqual(sustained['observed'], 2)
        self.assertIsNone(sustained['forecast'])
        stale = analyze_readings(self.make_rows([700] * 6), DEFAULT_THRESHOLDS, live=False)
        self.assertIsNone(stale['observed'])
        self.assertIsNone(stale['forecast'])

    def test_summary_excludes_seeded_data_and_forecast_uses_live_readings(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / 'test.db')
            database.initialize()
            rows = self.make_rows([700, 720, 740, 760, 780, 800])
            for row in rows:
                database.write('INSERT INTO sensor_readings(timestamp,co2_ppm,temperature_c,humidity_percent) VALUES (?,?,?,?)',
                               tuple(row.values()))
            seed_at = (datetime.now(timezone.utc) - timedelta(minutes=2, seconds=30)).isoformat()
            database.write('INSERT INTO sensor_readings(timestamp,co2_ppm,temperature_c,humidity_percent) VALUES (?,3000,40,90)', (seed_at,))
            database.write('INSERT INTO sensor_seed_examples VALUES (?)', (seed_at,))
            state = dict(sensor_updated_at=rows[-1]['timestamp'], last_frame_at=None, camera_status='Kamera mati', person_count=0)
            app = Flask(__name__)

            @app.before_request
            def authenticated_member():
                g.admin_session = {'user': {'role': 'user'}}

            register_room_insights(app, database.connect, SettingsStore(database.path), state, threading.Lock())
            client = app.test_client()
            data = client.get('/api/sensors/insights').json
            self.assertEqual(data['summary']['count'], 6)
            self.assertEqual(data['summary']['co2_ppm_at'], rows[-1]['timestamp'])
            self.assertEqual(data['summary']['co2_ppm'], 800)
            self.assertEqual(data['forecast']['values']['co2_ppm'], 1100)
            self.assertIsNone(data['occupancy'])
            state['sensor_updated_at'] = None
            self.assertIsNone(client.get('/api/sensors/insights').json['forecast'])

    def test_ingestion_records_warning_episodes_and_aligns_camera_events(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / 'test.db')
            database.initialize()
            base = int(datetime.now(timezone.utc).timestamp() // 300) * 300 - 1800

            def ingest(seconds, co2, transport='HTTP'):
                return record_sensor_reading(database.connect,
                                             dict(co2_ppm=co2, temperature_c=25, humidity_percent=50),
                                             transport, clock=lambda: base + seconds)

            for seconds in range(0, 301, 15):
                ingest(seconds, 700)
            for seconds in range(315, 481, 15):
                ingest(seconds, 1600)
            ingest(495, 750)
            ingest(1210, 1600, 'MQTT')
            ingest(1250, 1600)
            database.write('INSERT INTO occupancy_samples(sampled_at,session_id,person_count,mean_confidence,activity) VALUES (?,?,?,?,?)',
                           (from_epoch(base + 1215), 'live-test', 4, .9, 'Aktif'))
            database.write('INSERT INTO occupancy_samples(sampled_at,session_id,person_count,mean_confidence,activity) VALUES (?,?,?,?,?)',
                           (from_epoch(base + 1216), 'seed-test', 99, .9, 'Aktif'))
            database.write('INSERT INTO zone_visits(session_id,track_id,entered_at) VALUES (?,?,?)',
                           ('live-test', 1, from_epoch(base + 1217)))

            app = Flask(__name__)
            role = 'admin'

            @app.before_request
            def authenticated_user():
                g.admin_session = {'user': {'role': role}}

            register_room_history(app, database.connect, threading.Lock(), {'mqtt_status': 'MQTT aktif'})
            client = app.test_client()
            response = client.get('/api/sensors/history')
            self.assertEqual(response.status_code, 200)
            data = response.json
            self.assertEqual(data['ingest'], dict(last_seen=base + 1250, transport='HTTP', gap_seconds=40,
                                                   state='stale', mqtt='MQTT aktif'))
            warnings = data['warnings']
            self.assertEqual([item['level'] for item in warnings], [1, 1, 2, 1])
            self.assertEqual([item['end_reason'] for item in warnings], ['gap', 'gap', 'normal', 'changed'])
            self.assertEqual(warnings[1]['ended_at'], base + 1240)
            self.assertEqual(warnings[2]['ended_at'], base + 495)
            self.assertNotIn('forecast', data)
            bucket = next(item for item in data['activity'] if item['at'] == base + 1200)
            self.assertEqual((bucket['co2_ppm'], bucket['temperature_c'], bucket['people'], bucket['entries']), (1600, 25, 4, 1))
            role = 'user'
            member = client.get('/api/sensors/history').json
            self.assertIsNone(member['activity'])
            self.assertIsNone(member['ingest']['mqtt'])
