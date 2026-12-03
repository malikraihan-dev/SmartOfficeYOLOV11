import tempfile
import threading
import time
import unittest
import ast
from unittest.mock import Mock, patch
from flask import Flask, request, jsonify
from pathlib import Path

from camera_worker import CameraWorker
from camera_sources import camera_candidates, scan_local_cameras
from database import Database
from settings_store import (
    SettingsStore,
    default_gesture_settings,
    validate_audio,
    validate_camera,
    validate_detection,
    validate_gesture,
)


class RuntimeServicesTests(unittest.TestCase):
    def test_camera_scan_keeps_active_capture_and_filters_unreadable_devices(self):
        other_camera = Mock()
        with patch('camera_sources.local_camera_indices', return_value=[0, 1, 2]), \
             patch('camera_sources.open_camera', side_effect=[(other_camera, object()), (None, None)]) as open_camera:
            self.assertEqual(camera_candidates(None, ''), [0, 1, 2])
            self.assertEqual(camera_candidates(2, ''), [2])
            self.assertEqual(scan_local_cameras(0), [0, 1])
            self.assertEqual([call.args for call in open_camera.call_args_list], [(1,), (2,)])
        other_camera.release.assert_called_once()

    def test_camera_choice_persists_and_reconnect_discards_previous_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__)
            store = SettingsStore(Path(directory) / 'test.db')
            worker = Mock()
            worker.power.return_value = (True, True)
            state = {'camera_index': 0, 'available_camera_indices': [0, 1], 'camera_scanning': False}
            namespace = dict(app=app, request=request, jsonify=jsonify, settings_store=store,
                             settings_lock=threading.Lock(), state_lock=threading.Lock(), system_state=state,
                             validate_camera=validate_camera, camera_worker=worker, camera_preference=None,
                             latest_frame=object(), latest_clean_frame=object())
            tree = ast.parse((Path(__file__).resolve().parents[1] / 'app.py').read_text(encoding='utf-8'))
            names = {'schedule_camera_retry', 'set_camera_source', 'camera_devices', 'scan_cameras'}
            nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
            exec(compile(ast.Module(body=nodes, type_ignores=[]), 'camera_routes', 'exec'), namespace)
            client = app.test_client()
            self.assertEqual(client.post('/api/camera/source', json={'index': True}).status_code, 400)
            self.assertEqual(client.post('/api/camera/source', json={'index': 1}).status_code, 200)
            self.assertEqual(store.load('camera', {}), {'index': 1})
            self.assertIsNone(namespace['latest_clean_frame'])
            self.assertIsNone(namespace['latest_frame'])
            worker.clear_frame.assert_called_once()
            self.assertEqual(client.get('/api/camera/devices').json['selected'], 1)
            self.assertEqual(client.post('/api/camera/scan').status_code, 202)
            self.assertTrue(client.get('/api/camera/devices').json['scanning'])
            self.assertEqual(client.post('/api/camera/source', json={'index': None}).status_code, 200)
            self.assertEqual(store.load('camera', {}), {'index': None})

    def test_actual_settings_routes_persist_and_keep_state_on_write_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__)
            store = SettingsStore(str(Path(directory) / "settings.db"))
            namespace = dict(app=app, request=request, jsonify=jsonify, settings_store=store,
                             settings_lock=threading.Lock(), state_lock=threading.Lock(),
                             system_state={}, ZONE_CONFIG={}, validate_detection=validate_detection,
                             validate_audio=validate_audio)
            tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8"))
            nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and
                     node.name in {"set_detection_settings", "set_audio_threshold"}]
            exec(compile(ast.Module(body=nodes, type_ignores=[]), "settings_routes", "exec"), namespace)
            client = app.test_client()
            detection = {"confidence": .55, "zone": {"x1": .1, "y1": .1, "x2": .9, "y2": .9}}
            self.assertEqual(client.post("/api/detection/settings", json=detection).status_code, 200)
            self.assertEqual(client.post("/api/audio/threshold", json={"threshold_dbfs": -36}).status_code, 200)
            self.assertEqual(SettingsStore(store.path).load("detection", {}), detection)
            self.assertEqual(SettingsStore(store.path).load("audio", {}), {"threshold_dbfs": -36})
            self.assertEqual(client.post("/api/detection/settings", json=[1]).status_code, 400)
            with patch.object(store, "save", side_effect=OSError("disk unavailable")):
                self.assertEqual(client.post("/api/audio/threshold", json={"threshold_dbfs": -40}).status_code, 503)
            self.assertEqual(namespace["AUDIO_THRESHOLD_DBFS"], -36)

    def test_subscribers_share_producer_and_disconnect_does_not_stop_capture(self):
        starts, closed = [], threading.Event()
        def source():
            starts.append(1)
            try:
                while True:
                    yield b"frame"
                    time.sleep(.01)
            finally:
                closed.set()
        worker = CameraWorker(source)
        try:
            clients = [worker.subscribe() for _ in range(5)]
            threads = [threading.Thread(target=lambda client=c: self.assertEqual(next(client), b"frame")) for c in clients]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(2)
                self.assertFalse(thread.is_alive())
            self.assertEqual(len(starts), 1)
            for client in clients:
                client.close()
            previous = worker.sequence
            deadline = time.monotonic() + 2
            while worker.sequence <= previous and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertGreater(worker.sequence, previous)
        finally:
            worker.stop()
        self.assertTrue(closed.is_set())
        self.assertFalse(worker.thread.is_alive())

    def test_camera_power_off_closes_capture_and_ends_active_stream(self):
        opened, released = threading.Event(), threading.Event()

        def frames():
            opened.set()
            try:
                while True:
                    yield b'frame'
                    time.sleep(.01)
            finally:
                released.set()

        worker = CameraWorker(frames, enabled=False)
        try:
            worker.start()
            self.assertFalse(opened.wait(.05))
            self.assertEqual(list(worker.subscribe()), [])
            worker.set_enabled(True)
            stream = worker.subscribe()
            self.assertEqual(next(stream), b'frame')
            worker.set_enabled(False)
            self.assertEqual(list(stream), [])
            self.assertTrue(released.wait(2))
            self.assertFalse(worker.power()[0])
            self.assertIsNone(worker.frame)
        finally:
            worker.stop()

    def test_settings_survive_new_instance_and_invalid_values_do_not_replace_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "test.db")
            store = SettingsStore(path)
            detection = {"confidence": .6, "zone": {"x1": .1, "y1": .2, "x2": .9, "y2": .8}}
            store.save("detection", detection)
            store.save("audio", {"threshold_dbfs": -38})
            restarted = SettingsStore(path)
            self.assertEqual(restarted.load("detection", {}), detection)
            self.assertEqual(restarted.load("audio", {}), {"threshold_dbfs": -38})
            for value in (float("nan"), float("inf"), -81, 0):
                with self.assertRaises(ValueError):
                    store.save("audio", {"threshold_dbfs": value})
            for value in ([], None, {"confidence": .5, "zone": {"x1": float("nan"), "y1": 0, "x2": 1, "y2": 1}}):
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    store.save("detection", value)
            self.assertEqual(restarted.load("detection", {}), detection)
            self.assertEqual(restarted.load("audio", {}), {"threshold_dbfs": -38})

    def test_extracted_database_initialization_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(str(Path(directory) / "test.db"))
            db.initialize()
            db.initialize()
            db.write("INSERT INTO sensor_readings (timestamp,co2_ppm,temperature_c,humidity_percent,source) VALUES (?,?,?,?,?)",
                     ("2026-11-13T00:00:00Z", 700, 25, 50, "scd40"))
            self.assertEqual(db.read("SELECT COUNT(*) n FROM sensor_readings")[0]["n"], 1)

    def test_gesture_settings_route_validates_persists_and_preserves_state_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__)
            store = SettingsStore(str(Path(directory) / "settings.db"))
            initial = default_gesture_settings()
            namespace = dict(
                app=app,
                request=request,
                jsonify=jsonify,
                settings_store=store,
                settings_lock=threading.Lock(),
                state_lock=threading.Lock(),
                GESTURE_SETTINGS=dict(initial),
                gesture_model=object(),
                system_state={"gesture_enabled": True, "gesture_settings": dict(initial)},
                validate_gesture=validate_gesture,
            )
            tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8"))
            nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "set_gesture_settings"]
            exec(compile(ast.Module(body=nodes, type_ignores=[]), "gesture_routes", "exec"), namespace)
            client = app.test_client()

            updated = {
                "enabled": True,
                "confidence": 0.45,
                "confirm_frames": 3,
                "action_cooldown_sec": 15.0,
                "allowed_gestures": ["like", "take_picture"],
                "snapshot_action_enabled": True,
                "mqtt_publish_enabled": False,
            }
            res = client.post("/api/gesture/settings", json=updated)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(SettingsStore(store.path).load("gesture", {}), updated)
            self.assertEqual(namespace["GESTURE_SETTINGS"], updated)

            # Unknown gesture class or out-of-range confidence returns 400.
            self.assertEqual(client.post("/api/gesture/settings", json={**updated, "allowed_gestures": ["bogus"]}).status_code, 400)
            self.assertEqual(client.post("/api/gesture/settings", json={**updated, "confidence": 0.1}).status_code, 400)
            self.assertEqual(client.post("/api/gesture/settings", json={**updated, "confirm_frames": 9}).status_code, 400)

            with patch.object(store, "save", side_effect=OSError("disk unavailable")):
                self.assertEqual(client.post("/api/gesture/settings", json={**updated, "enabled": False}).status_code, 503)
            self.assertTrue(namespace["GESTURE_SETTINGS"]["enabled"])
