"""Unit tests for Soft Frosted privacy blur, YOLO-Pose parsing, posture, hand ROIs, and hybrid cadence."""
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from mqtt_listener import publish_gesture_event
from vision_pipeline import (
    ALL_SUPPORTED_GESTURES,
    AsyncPersistenceWorker,
    FaceBlurTracker,
    FaceDetection,
    FaceDetectCadenceCache,
    FaceOval,
    GestureCadenceCache,
    GestureDetection,
    GestureTracker,
    KP_LEFT_ANKLE,
    KP_LEFT_EAR,
    KP_LEFT_ELBOW,
    KP_LEFT_EYE,
    KP_LEFT_HIP,
    KP_LEFT_KNEE,
    KP_LEFT_SHOULDER,
    KP_LEFT_WRIST,
    KP_NOSE,
    KP_RIGHT_ANKLE,
    KP_RIGHT_EAR,
    KP_RIGHT_ELBOW,
    KP_RIGHT_EYE,
    KP_RIGHT_HIP,
    KP_RIGHT_KNEE,
    KP_RIGHT_SHOULDER,
    KP_RIGHT_WRIST,
    SMART_OFFICE_GESTURE_PRESET,
    apply_soft_frosted_oval,
    associate_gestures_to_people,
    classify_person_posture,
    draw_gesture_overlays,
    draw_subtle_pose_skeleton,
    extract_gesture_detections,
    extract_hand_rois,
    extract_pose_persons,
    face_oval_from_pose_keypoints,
    face_oval_from_yunet,
    resolve_inference_device,
)


def _blank_keypoints() -> np.ndarray:
    return np.zeros((17, 3), dtype=np.float32)


class VisionPipelineTests(unittest.TestCase):
    def test_face_blur_tracker_smooths_jitter_holds_dropouts_and_snaps_on_jumps(self):
        tracker = FaceBlurTracker(ema_alpha=0.5, max_hold_frames=3)
        first, op1 = tracker.resolve(1, FaceOval(100.0, 80.0, 20.0, 25.0, 0.0, "yunet"), person_center=(100, 150))
        self.assertEqual(op1, 1.0)
        self.assertAlmostEqual(first.cx, 100.0)

        smoothed, op2 = tracker.resolve(1, FaceOval(110.0, 84.0, 22.0, 27.0, 4.0, "yunet"), person_center=(105, 152))
        self.assertEqual(op2, 1.0)
        self.assertAlmostEqual(smoothed.cx, 105.0)
        self.assertAlmostEqual(smoothed.cy, 82.0)

        held, op_hold = tracker.resolve(1, None, person_center=(115, 156))
        self.assertIsNotNone(held)
        self.assertAlmostEqual(held.cx, 115.0)
        self.assertAlmostEqual(held.cy, 86.0)
        self.assertGreaterEqual(op_hold, 0.45)
        self.assertLess(op_hold, 1.0)

        tracker.resolve(1, None, person_center=(115, 156))
        tracker.resolve(1, None, person_center=(115, 156))
        expired, op_expired = tracker.resolve(1, None, person_center=(115, 156))
        self.assertIsNone(expired)
        self.assertEqual(op_expired, 0.0)

        snapped, _ = tracker.resolve(1, FaceOval(400.0, 200.0, 20.0, 25.0, 0.0, "yunet"), person_center=(400, 260))
        self.assertAlmostEqual(snapped.cx, 400.0)

        tracker.resolve(2, FaceOval(50.0, 50.0, 18.0, 22.0), person_center=(50, 90))
        tracker.prune({2})
        expired_pruned, _ = tracker.resolve(1, None)
        self.assertIsNone(expired_pruned)

    def test_yunet_angle_and_pose_head_keypoint_fallback(self):
        det = FaceDetection(x1=90, y1=40, x2=150, y2=110, score=0.92, angle=12.5)
        oval = face_oval_from_yunet((70, 30, 210, 320), [det])
        self.assertIsNotNone(oval)
        self.assertEqual(oval.source, "yunet")
        self.assertAlmostEqual(oval.angle, 12.5)
        self.assertGreater(oval.rx, 30.0)

        self.assertIsNone(face_oval_from_yunet((70, 30, 210, 320), []))

        kp = _blank_keypoints()
        kp[KP_NOSE] = [120.0, 70.0, 0.85]
        kp[KP_RIGHT_EYE] = [110.0, 62.0, 0.80]
        kp[KP_LEFT_EYE] = [130.0, 66.0, 0.80]
        kp[KP_RIGHT_EAR] = [100.0, 66.0, 0.70]
        kp[KP_LEFT_EAR] = [140.0, 70.0, 0.70]
        pose_oval = face_oval_from_pose_keypoints(kp, (70, 30, 210, 320))
        self.assertIsNotNone(pose_oval)
        self.assertEqual(pose_oval.source, "pose")
        self.assertGreater(pose_oval.angle, 0.0)

        side_kp = _blank_keypoints()
        side_kp[KP_LEFT_EAR] = [135.0, 72.0, 0.65]
        side_oval = face_oval_from_pose_keypoints(side_kp, (70, 30, 210, 320))
        self.assertIsNotNone(side_oval)
        self.assertAlmostEqual(side_oval.cx, 135.0)

        low_conf_kp = _blank_keypoints()
        low_conf_kp[KP_NOSE] = [120.0, 70.0, 0.10]
        self.assertIsNone(face_oval_from_pose_keypoints(low_conf_kp, (70, 30, 210, 320), conf_threshold=0.30))

    def test_soft_frosted_oval_blurs_inside_without_hard_orange_border(self):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        yy, xx = np.mgrid[0:240, 0:320]
        checker = ((xx // 4 + yy // 4) % 2) * 220 + 20
        frame[:, :, 0] = checker
        frame[:, :, 1] = checker
        frame[:, :, 2] = checker
        source = frame.copy()

        oval = FaceOval(cx=160.0, cy=100.0, rx=28.0, ry=34.0, angle=5.0)
        mask = apply_soft_frosted_oval(frame, source, oval, opacity_scale=1.0)
        self.assertIsNotNone(mask)

        # High-frequency contrast inside the oval must drop sharply after frosted blur.
        inside_before = float(np.std(source[85:115, 145:175]))
        inside_after = float(np.std(frame[85:115, 145:175]))
        self.assertLess(inside_after, inside_before * 0.4)

        # Far outside pixels must stay completely unchanged.
        self.assertTrue(np.array_equal(frame[0:25, 0:25], source[0:25, 0:25]))

        # No hard orange contour color (BGR 255, 190, 75) should be painted anywhere.
        orange_pixels = np.all(frame == np.array([255, 190, 75], dtype=np.uint8), axis=2)
        self.assertFalse(np.any(orange_pixels))

        # Ovals crossing frame boundaries should not crash.
        edge_mask = apply_soft_frosted_oval(frame, source, FaceOval(cx=4.0, cy=4.0, rx=22.0, ry=28.0))
        self.assertIsNotNone(edge_mask)

    def test_classify_person_posture_variants(self):
        self.assertEqual(classify_person_posture(None, (0, 0, 100, 200)), "Terdeteksi")

        raised = _blank_keypoints()
        raised[KP_LEFT_SHOULDER] = [100, 120, 0.9]
        raised[KP_LEFT_WRIST] = [105, 70, 0.9]
        self.assertEqual(classify_person_posture(raised, (60, 40, 160, 280)), "Mengangkat tangan")

        standing = _blank_keypoints()
        standing[KP_LEFT_SHOULDER] = [100, 80, 0.9]
        standing[KP_RIGHT_SHOULDER] = [140, 80, 0.9]
        standing[KP_LEFT_HIP] = [105, 160, 0.9]
        standing[KP_RIGHT_HIP] = [135, 160, 0.9]
        standing[KP_LEFT_KNEE] = [105, 230, 0.9]
        standing[KP_RIGHT_KNEE] = [135, 230, 0.9]
        standing[KP_LEFT_ANKLE] = [105, 300, 0.9]
        standing[KP_RIGHT_ANKLE] = [135, 300, 0.9]
        self.assertEqual(classify_person_posture(standing, (70, 40, 170, 320)), "Berdiri")

        seated = _blank_keypoints()
        seated[KP_LEFT_SHOULDER] = [100, 90, 0.9]
        seated[KP_RIGHT_SHOULDER] = [150, 90, 0.9]
        seated[KP_LEFT_HIP] = [105, 180, 0.9]
        seated[KP_RIGHT_HIP] = [145, 180, 0.9]
        self.assertEqual(classify_person_posture(seated, (70, 50, 210, 240)), "Duduk")

    def test_extract_hand_rois_and_pose_result_parsing(self):
        kp = _blank_keypoints()
        kp[KP_LEFT_ELBOW] = [120, 160, 0.8]
        kp[KP_LEFT_WRIST] = [150, 130, 0.85]
        kp[KP_RIGHT_WRIST] = [10, 15, 0.9]
        rois = extract_hand_rois(kp, frame_w=320, frame_h=240)
        self.assertEqual(len(rois), 2)
        for x1, y1, x2, y2, side in rois:
            self.assertIn(side, ("left", "right"))
            self.assertGreaterEqual(x1, 0)
            self.assertGreaterEqual(y1, 0)
            self.assertLessEqual(x2, 320)
            self.assertLessEqual(y2, 240)
            self.assertGreater(x2, x1)
            self.assertGreater(y2, y1)

        fake_box = SimpleNamespace(conf=np.array([0.88]), xyxy=np.array([[20, 30, 140, 220]]))
        fake_result = SimpleNamespace(
            boxes=[fake_box],
            keypoints=SimpleNamespace(data=np.expand_dims(kp, axis=0)),
        )
        people, confs, centers, kps = extract_pose_persons(fake_result, 320, 240)
        self.assertEqual(people, [(20, 30, 140, 220)])
        self.assertAlmostEqual(confs[0], 0.88, places=2)
        self.assertEqual(centers[0], (80, 125))
        self.assertEqual(kps[0].shape, (17, 3))

    def test_subtle_pose_skeleton_skips_face_keypoints(self):
        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        kp = _blank_keypoints()
        kp[KP_NOSE] = [100, 40, 0.95]
        kp[KP_LEFT_EYE] = [110, 35, 0.95]
        draw_subtle_pose_skeleton(frame, kp)
        self.assertEqual(int(frame.sum()), 0)

        kp[KP_LEFT_SHOULDER] = [80, 90, 0.95]
        kp[KP_RIGHT_SHOULDER] = [130, 90, 0.95]
        draw_subtle_pose_skeleton(frame, kp)
        self.assertGreater(int(frame.sum()), 0)

    def test_extract_gesture_detections_respects_allowed_preset_and_all_supported(self):
        self.assertEqual(len(SMART_OFFICE_GESTURE_PRESET), 10)
        self.assertEqual(len(ALL_SUPPORTED_GESTURES), 32)
        names = {0: "like", 1: "rock", 2: "take_picture"}
        boxes = [
            SimpleNamespace(conf=np.array([0.85]), cls=np.array([0]), xyxy=np.array([[10, 10, 60, 70]])),
            SimpleNamespace(conf=np.array([0.92]), cls=np.array([1]), xyxy=np.array([[70, 10, 120, 70]])),
            SimpleNamespace(conf=np.array([0.80]), cls=np.array([2]), xyxy=np.array([[130, 10, 180, 70]])),
        ]
        result = SimpleNamespace(boxes=boxes, names=names)
        preset_only = extract_gesture_detections(result, 320, 240, conf_threshold=0.55, allowed=set(SMART_OFFICE_GESTURE_PRESET))
        self.assertEqual([g.gesture for g in preset_only], ["like", "take_picture"])

    def test_gesture_tracker_configure_and_last_new_events(self):
        tracker = GestureTracker(min_confirm_frames=3, hold_frames=2, event_cooldown_sec=10.0)
        tracker.configure(min_confirm_frames=1, event_cooldown_sec=4.0)
        det = GestureDetection(20, 20, 80, 90, "take_picture", "Ambil foto", 0.91, track_id=2)
        confirmed = tracker.update([det], {2}, now=10.0, timestamp_iso="t1", ran_inference=True)
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(len(tracker.last_new_events), 1)
        self.assertEqual(tracker.last_new_events[0]["gesture"], "take_picture")

        # Next frame within cooldown should not emit a duplicate new event.
        tracker.update([det], {2}, now=11.0, timestamp_iso="t2", ran_inference=True)
        self.assertEqual(tracker.last_new_events, [])

        # After cooldown elapses, emit a new event.
        tracker.update([det], {2}, now=14.5, timestamp_iso="t3", ran_inference=True)
        self.assertEqual(len(tracker.last_new_events), 1)

    def test_publish_gesture_event_when_connected_and_disconnected(self):
        import mqtt_listener

        published = []

        class FakeClient:
            def publish(self, topic, payload, qos=0, retain=False):
                published.append((topic, payload, qos, retain))
                return SimpleNamespace(rc=0)

        with patch.object(mqtt_listener, "_active_client", None), patch.object(mqtt_listener, "_client_connected", False):
            self.assertFalse(publish_gesture_event({"gesture": "like"}))

        with patch.object(mqtt_listener, "_active_client", FakeClient()), patch.object(mqtt_listener, "_client_connected", True):
            self.assertTrue(publish_gesture_event({"gesture": "like", "label": "Setuju (Jempol)"}))
        self.assertEqual(len(published), 1)
        self.assertEqual(published[0][0], "smartoffice/gesture/events")
        self.assertIn("Setuju (Jempol)", published[0][1])

    def test_resolve_inference_device(self):
        self.assertEqual(resolve_inference_device("cpu"), ("cpu", False, "cpu"))

        fake_torch_cuda = SimpleNamespace(
            cuda=SimpleNamespace(
                is_available=lambda: True,
                device_count=lambda: 1,
                get_device_name=lambda idx: "NVIDIA RTX A3000 Laptop GPU",
            )
        )
        with patch.dict(sys.modules, {"torch": fake_torch_cuda}):
            self.assertEqual(
                resolve_inference_device("auto"),
                ("cuda:0", True, "cuda:0 (NVIDIA RTX A3000 Laptop GPU)"),
            )

        fake_torch_cpu = SimpleNamespace(
            cuda=SimpleNamespace(
                is_available=lambda: False,
                device_count=lambda: 0,
                get_device_name=lambda idx: "",
            )
        )
        with patch.dict(sys.modules, {"torch": fake_torch_cpu}):
            self.assertEqual(resolve_inference_device("auto"), ("cpu", False, "cpu"))

    def test_face_detect_cadence_cache(self):
        cache = FaceDetectCadenceCache(interval=3)
        self.assertFalse(cache.should_run(0))
        self.assertFalse(cache.should_run(0))
        # First frame with people triggers immediately.
        self.assertTrue(cache.should_run(2))
        self.assertFalse(cache.should_run(2))
        self.assertFalse(cache.should_run(2))
        self.assertTrue(cache.should_run(2))
        # Leaving and re-entering resets cleanly.
        self.assertFalse(cache.should_run(0))
        self.assertTrue(cache.should_run(1))

    def test_async_persistence_worker_executes_handles_errors_and_caps_queue(self):
        import threading

        worker = AsyncPersistenceWorker(maxsize=4)
        results = []
        try:
            self.assertTrue(worker.submit(results.append, "first"))
            self.assertTrue(worker.submit(lambda: (_ for _ in ()).throw(RuntimeError("boom"))))
            self.assertTrue(worker.submit(results.append, "second"))
            self.assertTrue(worker.flush(timeout=2.0))
            self.assertEqual(results, ["first", "second"])
        finally:
            worker.stop(timeout=2.0)

        capped = AsyncPersistenceWorker(maxsize=1)
        started = threading.Event()
        release = threading.Event()
        ran = []
        try:
            self.assertTrue(capped.submit(lambda: (started.set(), release.wait(2.0), ran.append("gate"))))
            self.assertTrue(started.wait(1.0))
            self.assertTrue(capped.submit(ran.append, "queued"))
            self.assertFalse(capped.submit(ran.append, "dropped"))
            release.set()
            self.assertTrue(capped.flush(timeout=2.0))
            self.assertEqual(ran, ["gate", "queued"])
        finally:
            release.set()
            capped.stop(timeout=2.0)

    def test_gesture_cadence_cache(self):
        cache = GestureCadenceCache(interval=2)
        self.assertFalse(cache.should_run(0))
        self.assertTrue(cache.should_run(1))
        self.assertFalse(cache.should_run(1))
        self.assertTrue(cache.should_run(1))
        self.assertFalse(cache.should_run(0))
        self.assertTrue(cache.should_run(2))

    def test_extract_gesture_detections_filters_and_maps_labels(self):
        names = {0: "like", 1: "no_gesture", 2: "middle_finger", 3: "peace"}
        boxes = [
            SimpleNamespace(conf=np.array([0.88]), cls=np.array([0]), xyxy=np.array([[20, 30, 90, 110]])),
            SimpleNamespace(conf=np.array([0.95]), cls=np.array([1]), xyxy=np.array([[100, 30, 160, 110]])),
            SimpleNamespace(conf=np.array([0.92]), cls=np.array([2]), xyxy=np.array([[180, 30, 240, 110]])),
            SimpleNamespace(conf=np.array([0.40]), cls=np.array([3]), xyxy=np.array([[10, 10, 50, 50]])),
            SimpleNamespace(conf=np.array([0.75]), cls=np.array([3]), xyxy=np.array([[120, 40, 190, 130]])),
        ]
        result = SimpleNamespace(boxes=boxes, names=names)
        parsed = extract_gesture_detections(result, 320, 240, conf_threshold=0.55)
        self.assertEqual([(g.gesture, g.label) for g in parsed], [("like", "Setuju (Jempol)"), ("peace", "Damai (Peace)")])

    def test_associate_gestures_to_people_and_reject_background(self):
        kp = _blank_keypoints()
        kp[KP_LEFT_WRIST] = [140, 130, 0.9]
        kp[KP_RIGHT_WRIST] = [70, 140, 0.9]
        people = [(50, 40, 160, 220)]
        track_ids = [7]
        near_hand = GestureDetection(120, 100, 165, 155, "ok", "OK", 0.91)
        far_bg = GestureDetection(270, 10, 310, 50, "palm", "Telapak terbuka", 0.89)
        linked = associate_gestures_to_people([near_hand, far_bg], people, [kp], track_ids)
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0].track_id, 7)

    def test_gesture_tracker_confirms_holds_and_deduplicates_events(self):
        tracker = GestureTracker(min_confirm_frames=2, hold_frames=2, event_cooldown_sec=5.0, max_recent_events=4)
        det = GestureDetection(100, 80, 150, 140, "like", "Setuju (Jempol)", 0.9, track_id=3)
        # First observation is unconfirmed.
        self.assertEqual(tracker.update([det], {3}, now=1.0, timestamp_iso="2026-12-03T10:00:01+07:00", ran_inference=True), [])
        # Second consecutive observation confirms and logs one recent event.
        confirmed = tracker.update([det], {3}, now=1.1, timestamp_iso="2026-12-03T10:00:02+07:00", ran_inference=True)
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(len(tracker.recent_events), 1)
        # Within cooldown, same gesture does not spam recent_events.
        tracker.update([det], {3}, now=2.0, timestamp_iso="2026-12-03T10:00:03+07:00", ran_inference=True)
        self.assertEqual(len(tracker.recent_events), 1)
        # Skipped cadence frame preserves confirmed gesture without incrementing missed.
        held_skip = tracker.update([], {3}, now=2.1, timestamp_iso="2026-12-03T10:00:03+07:00", ran_inference=False)
        self.assertEqual(len(held_skip), 1)
        # Two missed inference frames hold, third expires.
        self.assertEqual(len(tracker.update([], {3}, now=2.2, timestamp_iso="t", ran_inference=True)), 1)
        self.assertEqual(len(tracker.update([], {3}, now=2.3, timestamp_iso="t", ran_inference=True)), 1)
        self.assertEqual(len(tracker.update([], {3}, now=2.4, timestamp_iso="t", ran_inference=True)), 0)
        # Pruning departed track removes it cleanly.
        tracker.update([det], set(), now=3.0, timestamp_iso="t", ran_inference=True)
        self.assertEqual(tracker._tracks, {})

    def test_draw_gesture_overlays_handles_edges(self):
        frame = np.zeros((160, 200, 3), dtype=np.uint8)
        draw_gesture_overlays(
            frame,
            [
                GestureDetection(0, 0, 50, 60, "ok", "OK", 0.87, track_id=1),
                GestureDetection(150, 110, 199, 159, "stop", "Berhenti", 0.81, track_id=2),
            ],
        )
        self.assertGreater(int(frame.sum()), 0)

    def test_extract_gesture_detections_respects_allowed_preset_and_all_supported(self):
        self.assertEqual(len(SMART_OFFICE_GESTURE_PRESET), 10)
        self.assertEqual(len(ALL_SUPPORTED_GESTURES), 32)
        names = {0: "like", 1: "rock", 2: "take_picture"}
        boxes = [
            SimpleNamespace(conf=np.array([0.85]), cls=np.array([0]), xyxy=np.array([[10, 10, 60, 70]])),
            SimpleNamespace(conf=np.array([0.92]), cls=np.array([1]), xyxy=np.array([[70, 10, 120, 70]])),
            SimpleNamespace(conf=np.array([0.80]), cls=np.array([2]), xyxy=np.array([[130, 10, 180, 70]])),
        ]
        result = SimpleNamespace(boxes=boxes, names=names)
        preset_only = extract_gesture_detections(result, 320, 240, conf_threshold=0.55, allowed=set(SMART_OFFICE_GESTURE_PRESET))
        self.assertEqual([g.gesture for g in preset_only], ["like", "take_picture"])

    def test_gesture_tracker_configure_and_last_new_events(self):
        tracker = GestureTracker(min_confirm_frames=3, hold_frames=2, event_cooldown_sec=10.0)
        tracker.configure(min_confirm_frames=1, event_cooldown_sec=4.0)
        det = GestureDetection(20, 20, 80, 90, "take_picture", "Ambil foto", 0.91, track_id=2)
        confirmed = tracker.update([det], {2}, now=10.0, timestamp_iso="t1", ran_inference=True)
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(len(tracker.last_new_events), 1)
        self.assertEqual(tracker.last_new_events[0]["gesture"], "take_picture")

        # Next frame within cooldown should not emit a duplicate new event.
        tracker.update([det], {2}, now=11.0, timestamp_iso="t2", ran_inference=True)
        self.assertEqual(tracker.last_new_events, [])

        # After cooldown elapses, emit a new event.
        tracker.update([det], {2}, now=14.5, timestamp_iso="t3", ran_inference=True)
        self.assertEqual(len(tracker.last_new_events), 1)

    def test_publish_gesture_event_when_connected_and_disconnected(self):
        import mqtt_listener

        published = []

        class FakeClient:
            def publish(self, topic, payload, qos=0, retain=False):
                published.append((topic, payload, qos, retain))
                return SimpleNamespace(rc=0)

        with patch.object(mqtt_listener, "_active_client", None), patch.object(mqtt_listener, "_client_connected", False):
            self.assertFalse(publish_gesture_event({"gesture": "like"}))

        with patch.object(mqtt_listener, "_active_client", FakeClient()), patch.object(mqtt_listener, "_client_connected", True):
            self.assertTrue(publish_gesture_event({"gesture": "like", "label": "Setuju (Jempol)"}))
        self.assertEqual(len(published), 1)
        self.assertEqual(published[0][0], "smartoffice/gesture/events")
        self.assertIn("Setuju (Jempol)", published[0][1])


if __name__ == "__main__":
    unittest.main()
