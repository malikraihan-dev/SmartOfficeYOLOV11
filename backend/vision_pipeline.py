"""Vision pipeline primitives: Soft Frosted privacy blur, YOLO-Pose parsing, posture & hand ROI helpers, and dual-cadence caching."""
from __future__ import annotations

from dataclasses import dataclass
import logging
import math
import queue
import threading
from typing import Iterable, Sequence

import cv2
import numpy as np

# COCO 17-keypoint indices used by YOLO-Pose.
KP_NOSE = 0
KP_LEFT_EYE = 1
KP_RIGHT_EYE = 2
KP_LEFT_EAR = 3
KP_RIGHT_EAR = 4
KP_LEFT_SHOULDER = 5
KP_RIGHT_SHOULDER = 6
KP_LEFT_ELBOW = 7
KP_RIGHT_ELBOW = 8
KP_LEFT_WRIST = 9
KP_RIGHT_WRIST = 10
KP_LEFT_HIP = 11
KP_RIGHT_HIP = 12
KP_LEFT_KNEE = 13
KP_RIGHT_KNEE = 14
KP_LEFT_ANKLE = 15
KP_RIGHT_ANKLE = 16

HEAD_KEYPOINTS = (KP_NOSE, KP_LEFT_EYE, KP_RIGHT_EYE, KP_LEFT_EAR, KP_RIGHT_EAR)

# Non-face body skeleton edges so overlays never clutter the privacy-blurred face.
BODY_SKELETON_EDGES = (
    (KP_LEFT_SHOULDER, KP_RIGHT_SHOULDER),
    (KP_LEFT_SHOULDER, KP_LEFT_ELBOW),
    (KP_LEFT_ELBOW, KP_LEFT_WRIST),
    (KP_RIGHT_SHOULDER, KP_RIGHT_ELBOW),
    (KP_RIGHT_ELBOW, KP_RIGHT_WRIST),
    (KP_LEFT_SHOULDER, KP_LEFT_HIP),
    (KP_RIGHT_SHOULDER, KP_RIGHT_HIP),
    (KP_LEFT_HIP, KP_RIGHT_HIP),
    (KP_LEFT_HIP, KP_LEFT_KNEE),
    (KP_LEFT_KNEE, KP_LEFT_ANKLE),
    (KP_RIGHT_HIP, KP_RIGHT_KNEE),
    (KP_RIGHT_KNEE, KP_RIGHT_ANKLE),
)


@dataclass
class FaceDetection:
    """Detected face bounding box and head roll angle in frame coordinates."""

    x1: int
    y1: int
    x2: int
    y2: int
    score: float
    angle: float = 0.0


@dataclass
class FaceOval:
    """Oriented ellipse representing the privacy-blur region in full-frame coordinates."""

    cx: float
    cy: float
    rx: float
    ry: float
    angle: float = 0.0
    source: str = "yunet"


def _to_numpy(value) -> np.ndarray:
    """Convert a torch tensor or array-like value into a NumPy array."""
    if value is None:
        return np.empty((0,), dtype=np.float32)
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "numpy"):
        return np.asarray(value.numpy())
    return np.asarray(value)


def _clamp_angle(dx: float, dy: float) -> float:
    """Compute bounded roll angle in degrees from a horizontal pair (right->left in image space)."""
    if dx < 0:
        dx, dy = -dx, -dy
    if dx < 2.0:
        return 0.0
    angle = math.degrees(math.atan2(dy, dx))
    return max(-45.0, min(45.0, angle))


def detect_face_observations(frame: np.ndarray, face_detector) -> list[FaceDetection]:
    """Run lightweight YuNet once per frame and return face boxes + eye-tilt angles."""
    if face_detector is None or frame is None or frame.size == 0:
        return []
    height, width = frame.shape[:2]
    if width <= 0 or height <= 0:
        return []

    scale = min(320.0 / width, 320.0 / height)
    resized_w = max(1, int(round(width * scale)))
    resized_h = max(1, int(round(height * scale)))
    resized = cv2.resize(frame, (resized_w, resized_h), interpolation=cv2.INTER_AREA)
    pad_x = (320 - resized_w) // 2
    pad_y = (320 - resized_h) // 2
    canvas = np.zeros((320, 320, 3), dtype=np.uint8)
    canvas[pad_y:pad_y + resized_h, pad_x:pad_x + resized_w] = resized
    try:
        face_detector.setInputSize((320, 320))
        _, detections = face_detector.detect(canvas)
    except cv2.error:
        return []
    if detections is None:
        return []

    results: list[FaceDetection] = []
    for detection in detections:
        fx = (float(detection[0]) - pad_x) / scale
        fy = (float(detection[1]) - pad_y) / scale
        fw = float(detection[2]) / scale
        fh = float(detection[3]) / scale
        score = float(detection[-1])
        x1 = max(0, int(fx))
        y1 = max(0, int(fy))
        x2 = min(width, int(fx + fw))
        y2 = min(height, int(fy + fh))
        if x2 <= x1 or y2 <= y1:
            continue

        angle = 0.0
        if len(detection) >= 8:
            right_eye_x = (float(detection[4]) - pad_x) / scale
            right_eye_y = (float(detection[5]) - pad_y) / scale
            left_eye_x = (float(detection[6]) - pad_x) / scale
            left_eye_y = (float(detection[7]) - pad_y) / scale
            angle = _clamp_angle(left_eye_x - right_eye_x, left_eye_y - right_eye_y)

        results.append(FaceDetection(x1=x1, y1=y1, x2=x2, y2=y2, score=score, angle=angle))
    return results


def _unpack_face(face) -> tuple[int, int, int, int, float, float]:
    if isinstance(face, FaceDetection):
        return face.x1, face.y1, face.x2, face.y2, face.score, face.angle
    if len(face) >= 6:
        return int(face[0]), int(face[1]), int(face[2]), int(face[3]), float(face[4]), float(face[5])
    return int(face[0]), int(face[1]), int(face[2]), int(face[3]), float(face[4]), 0.0


def face_oval_from_yunet(person_box: Sequence[int], detected_faces: Iterable | None) -> FaceOval | None:
    """Select the highest-scoring YuNet face matching a person box and convert it to a FaceOval."""
    if not detected_faces:
        return None
    x1, y1, x2, y2 = person_box
    candidates = []
    for raw_face in detected_faces:
        fx1, fy1, fx2, fy2, score, angle = _unpack_face(raw_face)
        fw = max(1, fx2 - fx1)
        fh = max(1, fy2 - fy1)
        pad_w = int(round(fw * 0.10))
        pad_h = int(round(fh * 0.10))
        if fx1 - pad_w < x2 and fx2 + pad_w > x1 and fy1 - pad_h < y2 and fy2 + pad_h > y1:
            candidates.append((score, fx1, fy1, fx2, fy2, angle))

    if not candidates:
        return None
    _, fx1, fy1, fx2, fy2, angle = max(candidates, key=lambda item: item[0])
    fw = float(fx2 - fx1)
    fh = float(fy2 - fy1)
    return FaceOval(
        cx=fx1 + fw * 0.5,
        cy=fy1 + fh * 0.47,
        rx=max(10.0, fw * 0.64),
        ry=max(12.0, fh * 0.78),
        angle=angle,
        source="yunet",
    )


def _valid_kp(keypoints: np.ndarray, idx: int, conf_threshold: float) -> tuple[float, float, float] | None:
    if idx >= len(keypoints):
        return None
    x, y, conf = float(keypoints[idx, 0]), float(keypoints[idx, 1]), float(keypoints[idx, 2])
    if conf < conf_threshold or (x <= 0.0 and y <= 0.0):
        return None
    return x, y, conf


def face_oval_from_pose_keypoints(
    keypoints,
    person_box: Sequence[int],
    conf_threshold: float = 0.30,
) -> FaceOval | None:
    """Estimate a head privacy oval from YOLO-Pose head keypoints (0..4) when YuNet misses."""
    if keypoints is None:
        return None
    kp = np.asarray(keypoints, dtype=np.float32)
    if kp.ndim != 2 or kp.shape[0] < 5 or kp.shape[1] < 3:
        return None

    weighted_points = []
    for idx in HEAD_KEYPOINTS:
        pt = _valid_kp(kp, idx, conf_threshold)
        if pt is not None:
            weight = 1.3 if idx in (KP_NOSE, KP_LEFT_EYE, KP_RIGHT_EYE) else 1.0
            weighted_points.append((pt[0], pt[1], weight))

    if not weighted_points:
        return None

    total_w = sum(item[2] for item in weighted_points)
    cx = sum(item[0] * item[2] for item in weighted_points) / total_w
    cy = sum(item[1] * item[2] for item in weighted_points) / total_w

    box_w = max(16.0, float(person_box[2] - person_box[0]))
    left_ear = _valid_kp(kp, KP_LEFT_EAR, conf_threshold)
    right_ear = _valid_kp(kp, KP_RIGHT_EAR, conf_threshold)
    left_eye = _valid_kp(kp, KP_LEFT_EYE, conf_threshold)
    right_eye = _valid_kp(kp, KP_RIGHT_EYE, conf_threshold)
    left_sh = _valid_kp(kp, KP_LEFT_SHOULDER, conf_threshold)
    right_sh = _valid_kp(kp, KP_RIGHT_SHOULDER, conf_threshold)

    if left_ear and right_ear:
        rx = math.hypot(left_ear[0] - right_ear[0], left_ear[1] - right_ear[1]) * 0.62
    elif left_eye and right_eye:
        rx = math.hypot(left_eye[0] - right_eye[0], left_eye[1] - right_eye[1]) * 1.48
    elif left_sh and right_sh:
        rx = math.hypot(left_sh[0] - right_sh[0], left_sh[1] - right_sh[1]) * 0.30
    else:
        rx = box_w * 0.22

    rx = min(max(10.0, rx), max(14.0, box_w * 0.42))
    ry = max(12.0, rx * 1.24)

    angle = 0.0
    if left_eye and right_eye:
        angle = _clamp_angle(left_eye[0] - right_eye[0], left_eye[1] - right_eye[1])
    elif left_ear and right_ear:
        angle = _clamp_angle(left_ear[0] - right_ear[0], left_ear[1] - right_ear[1])

    return FaceOval(cx=cx, cy=cy, rx=rx, ry=ry, angle=angle, source="pose")


def face_oval_from_box_fallback(person_box: Sequence[int]) -> FaceOval:
    """Fallback head approximation used only when both YuNet and pose head keypoints are unavailable."""
    x1, y1, x2, y2 = person_box
    width = max(16.0, float(x2 - x1))
    height = max(24.0, float(y2 - y1))
    return FaceOval(
        cx=x1 + width * 0.5,
        cy=y1 + height * 0.24,
        rx=max(10.0, width * 0.23),
        ry=max(12.0, height * 0.14),
        angle=0.0,
        source="fallback",
    )


class FaceBlurTracker:
    """Temporal EMA smoother + hold-frame cache per track_id to prevent face-blur flicker."""

    def __init__(self, ema_alpha: float = 0.42, max_hold_frames: int = 6):
        self.ema_alpha = float(np.clip(ema_alpha, 0.05, 1.0))
        self.max_hold_frames = max(0, int(max_hold_frames))
        self._state: dict[int, dict] = {}

    def resolve(
        self,
        track_id: int,
        observation: FaceOval | None,
        person_center: tuple[float, float] | None = None,
    ) -> tuple[FaceOval | None, float]:
        if observation is not None:
            entry = self._state.get(track_id)
            if entry is not None:
                prev: FaceOval = entry["oval"]
                jump = math.hypot(observation.cx - prev.cx, observation.cy - prev.cy)
                if jump <= max(observation.rx, observation.ry) * 2.8:
                    a = self.ema_alpha
                    b = 1.0 - a
                    observation = FaceOval(
                        cx=a * observation.cx + b * prev.cx,
                        cy=a * observation.cy + b * prev.cy,
                        rx=a * observation.rx + b * prev.rx,
                        ry=a * observation.ry + b * prev.ry,
                        angle=a * observation.angle + b * prev.angle,
                        source=observation.source,
                    )
            self._state[track_id] = {
                "oval": observation,
                "person_center": person_center,
                "missed": 0,
            }
            return observation, 1.0

        entry = self._state.get(track_id)
        if entry is None or entry["missed"] >= self.max_hold_frames:
            return None, 0.0

        entry["missed"] += 1
        held: FaceOval = entry["oval"]
        prev_center = entry["person_center"]
        if prev_center is not None and person_center is not None:
            dx = float(person_center[0] - prev_center[0])
            dy = float(person_center[1] - prev_center[1])
            held = FaceOval(
                cx=held.cx + dx,
                cy=held.cy + dy,
                rx=held.rx,
                ry=held.ry,
                angle=held.angle,
                source=f"{held.source}-hold",
            )
            entry["oval"] = held
            entry["person_center"] = person_center

        opacity = max(0.45, 1.0 - entry["missed"] / (self.max_hold_frames + 3))
        return held, opacity

    def prune(self, active_track_ids: set[int]) -> None:
        for track_id in list(self._state):
            if track_id not in active_track_ids:
                del self._state[track_id]

    def clear(self) -> None:
        self._state.clear()


def apply_soft_frosted_oval(
    frame: np.ndarray,
    source: np.ndarray | None,
    oval: FaceOval,
    opacity_scale: float = 1.0,
) -> np.ndarray | None:
    """Apply a smooth downscale-blur-upscale frosted oval directly in full-frame coordinates."""
    if frame is None or frame.size == 0 or oval.rx < 4 or oval.ry < 4:
        return None
    src = source if source is not None else frame
    height, width = frame.shape[:2]

    pad = int(max(oval.rx, oval.ry) * 1.8) + 16
    rx1 = max(0, int(math.floor(oval.cx - pad)))
    ry1 = max(0, int(math.floor(oval.cy - pad)))
    rx2 = min(width, int(math.ceil(oval.cx + pad)))
    ry2 = min(height, int(math.ceil(oval.cy + pad)))
    rw, rh = rx2 - rx1, ry2 - ry1
    if rw < 8 or rh < 8:
        return None

    roi_src = src[ry1:ry2, rx1:rx2]
    roi_dst = frame[ry1:ry2, rx1:rx2]

    mask = np.zeros((rh, rw), dtype=np.uint8)
    center_local = (int(round(oval.cx - rx1)), int(round(oval.cy - ry1)))
    axes_local = (max(4, int(round(oval.rx))), max(4, int(round(oval.ry))))
    cv2.ellipse(mask, center_local, axes_local, float(oval.angle), 0, 360, 255, -1, cv2.LINE_AA)

    feather_sigma = max(4.0, min(oval.rx, oval.ry) * 0.34)
    alpha = (cv2.GaussianBlur(mask, (0, 0), sigmaX=feather_sigma).astype(np.float32) / 255.0)
    alpha *= float(np.clip(opacity_scale, 0.0, 1.0))

    small = cv2.resize(roi_src, (max(6, rw // 4), max(6, rh // 4)), interpolation=cv2.INTER_AREA)
    small_blurred = cv2.GaussianBlur(small, (0, 0), sigmaX=2.2)
    frosted = cv2.resize(small_blurred, (rw, rh), interpolation=cv2.INTER_LINEAR)
    finish_sigma = max(2.5, min(oval.rx, oval.ry) * 0.14)
    frosted = cv2.GaussianBlur(frosted, (0, 0), sigmaX=finish_sigma)

    alpha_3 = alpha[:, :, None]
    blended = roi_dst.astype(np.float32) * (1.0 - alpha_3) + frosted.astype(np.float32) * alpha_3
    frame[ry1:ry2, rx1:rx2] = np.clip(blended, 0, 255).astype(np.uint8)
    return mask


def extract_pose_persons(
    result,
    frame_w: int,
    frame_h: int,
) -> tuple[list[tuple[int, int, int, int]], list[float], list[tuple[int, int]], list[np.ndarray | None]]:
    """Parse an Ultralytics YOLO-Pose result into boxes, confidences, centers, and (17, 3) keypoints."""
    people: list[tuple[int, int, int, int]] = []
    confidences: list[float] = []
    centers: list[tuple[int, int]] = []
    keypoints_list: list[np.ndarray | None] = []

    boxes = getattr(result, "boxes", None)
    if boxes is None:
        return people, confidences, centers, keypoints_list

    kps_obj = getattr(result, "keypoints", None)
    kps_data = _to_numpy(getattr(kps_obj, "data", None)) if kps_obj is not None else np.empty((0,), dtype=np.float32)

    for index, box in enumerate(boxes):
        conf_arr = _to_numpy(box.conf)
        conf = float(conf_arr.reshape(-1)[0])
        xyxy = _to_numpy(box.xyxy).reshape(-1)
        x1 = max(0, int(xyxy[0]))
        y1 = max(0, int(xyxy[1]))
        x2 = min(frame_w, int(xyxy[2]))
        y2 = min(frame_h, int(xyxy[3]))
        if x2 <= x1 or y2 <= y1:
            continue

        people.append((x1, y1, x2, y2))
        confidences.append(conf)
        centers.append(((x1 + x2) // 2, (y1 + y2) // 2))
        if kps_data.ndim == 3 and index < kps_data.shape[0]:
            keypoints_list.append(np.asarray(kps_data[index], dtype=np.float32))
        else:
            keypoints_list.append(None)

    return people, confidences, centers, keypoints_list


def classify_person_posture(
    keypoints,
    person_box: Sequence[int],
    conf_threshold: float = 0.30,
) -> str:
    """Classify person posture into 'Mengangkat tangan', 'Berdiri', 'Duduk', or 'Terdeteksi'."""
    if keypoints is None:
        return "Terdeteksi"
    kp = np.asarray(keypoints, dtype=np.float32)
    if kp.ndim != 2 or kp.shape[0] < 17 or kp.shape[1] < 3:
        return "Terdeteksi"

    x1, y1, x2, y2 = person_box
    box_w = max(1.0, float(x2 - x1))
    box_h = max(1.0, float(y2 - y1))

    nose = _valid_kp(kp, KP_NOSE, conf_threshold)
    left_sh = _valid_kp(kp, KP_LEFT_SHOULDER, conf_threshold)
    right_sh = _valid_kp(kp, KP_RIGHT_SHOULDER, conf_threshold)
    left_wr = _valid_kp(kp, KP_LEFT_WRIST, conf_threshold)
    right_wr = _valid_kp(kp, KP_RIGHT_WRIST, conf_threshold)

    raise_margin = max(12.0, box_h * 0.10)
    for wrist, shoulder in ((left_wr, left_sh), (right_wr, right_sh)):
        if wrist is None:
            continue
        if shoulder is not None and wrist[1] <= shoulder[1] - raise_margin:
            return "Mengangkat tangan"
        if nose is not None and wrist[1] < nose[1]:
            return "Mengangkat tangan"

    sh_ys = [pt[1] for pt in (left_sh, right_sh) if pt is not None]
    hip_ys = [pt[1] for pt in (_valid_kp(kp, KP_LEFT_HIP, conf_threshold), _valid_kp(kp, KP_RIGHT_HIP, conf_threshold)) if pt is not None]
    knee_ys = [pt[1] for pt in (_valid_kp(kp, KP_LEFT_KNEE, conf_threshold), _valid_kp(kp, KP_RIGHT_KNEE, conf_threshold)) if pt is not None]
    ankle_ys = [pt[1] for pt in (_valid_kp(kp, KP_LEFT_ANKLE, conf_threshold), _valid_kp(kp, KP_RIGHT_ANKLE, conf_threshold)) if pt is not None]

    if sh_ys and hip_ys:
        sh_y = float(np.mean(sh_ys))
        hip_y = float(np.mean(hip_ys))
        torso = abs(hip_y - sh_y)
        if knee_ys and ankle_ys and torso > 8.0:
            knee_y = float(np.mean(knee_ys))
            ankle_y = float(np.mean(ankle_ys))
            lower_leg = abs(ankle_y - hip_y)
            knee_drop = knee_y - hip_y
            if lower_leg / torso >= 1.15 and knee_drop >= torso * 0.55:
                return "Berdiri"
            return "Duduk"
        return "Duduk" if (box_h / box_w) < 1.75 else "Berdiri"

    if sh_ys or nose is not None:
        if (box_h / box_w) < 1.55:
            return "Duduk"

    return "Terdeteksi"


def extract_hand_rois(
    keypoints,
    frame_w: int,
    frame_h: int,
    conf_threshold: float = 0.30,
) -> list[tuple[int, int, int, int, str]]:
    """Estimate clamped (x1, y1, x2, y2, side) hand crop ROIs from elbow->wrist vectors (Stage 2 HaGRIDv2 hook)."""
    if keypoints is None:
        return []
    kp = np.asarray(keypoints, dtype=np.float32)
    if kp.ndim != 2 or kp.shape[0] < 11 or kp.shape[1] < 3:
        return []

    rois: list[tuple[int, int, int, int, str]] = []
    for side, elbow_idx, wrist_idx in (
        ("left", KP_LEFT_ELBOW, KP_LEFT_WRIST),
        ("right", KP_RIGHT_ELBOW, KP_RIGHT_WRIST),
    ):
        wrist = _valid_kp(kp, wrist_idx, conf_threshold)
        if wrist is None:
            continue
        elbow = _valid_kp(kp, elbow_idx, conf_threshold)
        if elbow is not None:
            dx = wrist[0] - elbow[0]
            dy = wrist[1] - elbow[1]
            forearm = max(24.0, math.hypot(dx, dy))
            cx = wrist[0] + dx * 0.25
            cy = wrist[1] + dy * 0.25
            half = max(28.0, min(140.0, forearm * 0.45))
        else:
            cx, cy = wrist[0], wrist[1]
            half = 36.0

        x1 = max(0, int(round(cx - half)))
        y1 = max(0, int(round(cy - half)))
        x2 = min(frame_w, int(round(cx + half)))
        y2 = min(frame_h, int(round(cy + half)))
        if x2 > x1 + 8 and y2 > y1 + 8:
            rois.append((x1, y1, x2, y2, side))
    return rois


def draw_subtle_pose_skeleton(
    frame: np.ndarray,
    keypoints,
    conf_threshold: float = 0.35,
    alpha: float = 0.45,
) -> None:
    """Draw subtle semi-transparent body pose edges & joints (excluding face keypoints 0..4)."""
    if frame is None or frame.size == 0 or keypoints is None:
        return
    kp = np.asarray(keypoints, dtype=np.float32)
    if kp.ndim != 2 or kp.shape[0] < 17 or kp.shape[1] < 3:
        return

    points: dict[int, tuple[int, int]] = {}
    for idx in range(KP_LEFT_SHOULDER, 17):
        pt = _valid_kp(kp, idx, conf_threshold)
        if pt is not None:
            points[idx] = (int(round(pt[0])), int(round(pt[1])))

    if not points:
        return

    overlay = frame.copy()
    line_color = (175, 232, 195)
    joint_color = (205, 245, 218)
    drew_any = False
    for a, b in BODY_SKELETON_EDGES:
        if a in points and b in points:
            cv2.line(overlay, points[a], points[b], line_color, 1, cv2.LINE_AA)
            drew_any = True
    for pt in points.values():
        cv2.circle(overlay, pt, 2, joint_color, -1, cv2.LINE_AA)
        drew_any = True

    if drew_any:
        blend = float(np.clip(alpha, 0.05, 1.0))
        cv2.addWeighted(overlay, blend, frame, 1.0 - blend, 0.0, dst=frame)


def resolve_inference_device(requested: str = "auto") -> tuple[str, bool, str]:
    """Resolve inference device, FP16 flag, and human-readable label (auto-prefers CUDA)."""
    req = (requested or "auto").strip().lower()
    if req == "cpu":
        return "cpu", False, "cpu"
    try:
        import torch
    except Exception:
        return "cpu", False, "cpu"

    try:
        if not torch.cuda.is_available():
            return "cpu", False, "cpu"
        device_count = torch.cuda.device_count()
        idx = 0
        if req.isdigit():
            idx = int(req)
        elif req.startswith("cuda:"):
            part = req.split(":", 1)[1].strip()
            if part.isdigit():
                idx = int(part)
        if idx < 0 or idx >= device_count:
            idx = 0
        name = torch.cuda.get_device_name(idx)
        return f"cuda:{idx}", True, f"cuda:{idx} ({name})"
    except Exception:
        return "cpu", False, "cpu"


class FaceDetectCadenceCache:
    """Skip YuNet when no people are present and run every N frames when people are tracked."""

    def __init__(self, interval: int = 3):
        self.interval = max(1, int(interval))
        self._frame_index = 0
        self._had_people = False

    def should_run(self, people_count: int) -> bool:
        if people_count <= 0:
            self._had_people = False
            self._frame_index = 0
            return False
        if not self._had_people:
            self._had_people = True
            self._frame_index = 1
            return True
        run_now = (self._frame_index % self.interval == 0)
        self._frame_index += 1
        return run_now

    def reset(self) -> None:
        self._frame_index = 0
        self._had_people = False


class AsyncPersistenceWorker:
    """Bounded background worker for DB writes and snapshot/sample image saves."""

    def __init__(self, maxsize: int = 64):
        self._queue: queue.Queue = queue.Queue(maxsize=max(1, int(maxsize)))
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _ensure_started(self) -> None:
        if self._stop_event.is_set():
            return
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run,
                    name="vision-persistence",
                    daemon=True,
                )
                self._thread.start()

    def submit(self, fn, *args, **kwargs) -> bool:
        if self._stop_event.is_set():
            return False
        self._ensure_started()
        try:
            self._queue.put_nowait((fn, args, kwargs))
            return True
        except queue.Full:
            logging.warning("Persistence queue is full; dropping background task %s", getattr(fn, "__name__", fn))
            return False

    def _run(self) -> None:
        while not self._stop_event.is_set() or not self._queue.empty():
            try:
                fn, args, kwargs = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                fn(*args, **kwargs)
            except Exception:
                logging.exception("Async persistence task failed")
            finally:
                self._queue.task_done()

    def flush(self, timeout: float = 2.0) -> bool:
        deadline = threading.Event()
        done_flag = False

        def _join():
            nonlocal done_flag
            self._queue.join()
            done_flag = True
            deadline.set()

        waiter = threading.Thread(target=_join, daemon=True)
        waiter.start()
        deadline.wait(timeout=timeout)
        return done_flag

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)


HAGRID_EXCLUDED_CLASSES = {"no_gesture", "middle_finger"}

HAGRID_LABELS: dict[str, str] = {
    "call": "Panggilan",
    "dislike": "Tidak setuju",
    "fist": "Kepalan",
    "four": "Empat jari",
    "grabbing": "Menggenggam",
    "grip": "Genggam",
    "hand_heart": "Hati",
    "hand_heart2": "Hati (2 tangan)",
    "holy": "Tangan menyatu",
    "like": "Setuju (Jempol)",
    "little_finger": "Kelingking",
    "mute": "Senyap (Mute)",
    "ok": "OK",
    "one": "Satu jari",
    "palm": "Telapak terbuka",
    "peace": "Damai (Peace)",
    "peace_inverted": "Damai",
    "point": "Menunjuk",
    "rock": "Rock",
    "stop": "Berhenti",
    "stop_inverted": "Berhenti",
    "take_picture": "Ambil foto",
    "take_photo": "Ambil foto",
    "three": "Tiga jari",
    "three2": "Tiga jari",
    "three3": "Tiga jari",
    "three_gun": "Tiga jari",
    "gun": "Tiga jari",
    "thumb_index": "Jempol-telunjuk",
    "thumb_index2": "Jempol-telunjuk",
    "timeout": "Jeda (Timeout)",
    "two_up": "Dua jari",
    "two_up_inverted": "Dua jari",
    "xsign": "Silang (X)",
}

SMART_OFFICE_GESTURE_PRESET: tuple[str, ...] = (
    "like",
    "dislike",
    "ok",
    "palm",
    "stop",
    "peace",
    "take_picture",
    "call",
    "mute",
    "timeout",
)
SNAPSHOT_ACTION_GESTURES: frozenset[str] = frozenset({"take_picture", "peace"})
ALL_SUPPORTED_GESTURES: tuple[str, ...] = (
    "call",
    "dislike",
    "fist",
    "four",
    "grabbing",
    "grip",
    "hand_heart",
    "hand_heart2",
    "holy",
    "like",
    "little_finger",
    "mute",
    "ok",
    "one",
    "palm",
    "peace",
    "peace_inverted",
    "point",
    "rock",
    "stop",
    "stop_inverted",
    "take_picture",
    "three",
    "three2",
    "three3",
    "three_gun",
    "thumb_index",
    "thumb_index2",
    "timeout",
    "two_up",
    "two_up_inverted",
    "xsign",
)


def format_hagrid_label(raw_name: str) -> str:
    """Normalize a HaGRIDv2 class name and return its Indonesian UI label."""
    normalized = raw_name.strip().lower().replace(" ", "_")
    if normalized in HAGRID_LABELS:
        return HAGRID_LABELS[normalized]
    return normalized.replace("_", " ").title()


@dataclass
class GestureDetection:
    """Detected hand gesture bounding box and optional linked person track ID."""

    x1: int
    y1: int
    x2: int
    y2: int
    gesture: str
    label: str
    confidence: float
    track_id: int | None = None


class GestureCadenceCache:
    """Skip HaGRIDv2 when no people are detected and run every N frames otherwise."""

    def __init__(self, interval: int = 2):
        self.interval = max(1, int(interval))
        self._frame_index = 0
        self._had_people = False

    def should_run(self, people_count: int) -> bool:
        if people_count <= 0:
            self._had_people = False
            self._frame_index = 0
            return False
        if not self._had_people:
            self._had_people = True
            self._frame_index = 1
            return True
        run_now = (self._frame_index % self.interval == 0)
        self._frame_index += 1
        return run_now

    def reset(self) -> None:
        self._frame_index = 0
        self._had_people = False


def extract_gesture_detections(
    result,
    frame_w: int,
    frame_h: int,
    conf_threshold: float = 0.55,
    excluded: set[str] | None = None,
    allowed: set[str] | None = None,
) -> list[GestureDetection]:
    """Parse YOLOv10n_gestures result into filtered GestureDetection objects sorted by confidence."""
    boxes = getattr(result, "boxes", None)
    if boxes is None:
        return []
    names = getattr(result, "names", None) or {}
    blocked = HAGRID_EXCLUDED_CLASSES if excluded is None else {item.strip().lower() for item in excluded}
    allowed_set = {item.strip().lower() for item in allowed} if allowed is not None else None

    detections: list[GestureDetection] = []
    for box in boxes:
        conf_arr = _to_numpy(box.conf)
        conf = float(conf_arr.reshape(-1)[0])
        if conf < conf_threshold:
            continue
        cls_arr = _to_numpy(box.cls)
        cls_id = int(cls_arr.reshape(-1)[0])
        if isinstance(names, dict):
            raw_name = str(names.get(cls_id, cls_id))
        elif isinstance(names, (list, tuple)) and 0 <= cls_id < len(names):
            raw_name = str(names[cls_id])
        else:
            raw_name = str(cls_id)

        normalized = raw_name.strip().lower().replace(" ", "_")
        if normalized in blocked:
            continue
        if allowed_set is not None and normalized not in allowed_set:
            continue

        xyxy = _to_numpy(box.xyxy).reshape(-1)
        x1 = max(0, int(xyxy[0]))
        y1 = max(0, int(xyxy[1]))
        x2 = min(frame_w, int(xyxy[2]))
        y2 = min(frame_h, int(xyxy[3]))
        if x2 <= x1 + 4 or y2 <= y1 + 4:
            continue

        detections.append(
            GestureDetection(
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                gesture=normalized,
                label=format_hagrid_label(normalized),
                confidence=conf,
            )
        )

    detections.sort(key=lambda item: item.confidence, reverse=True)
    return detections


def associate_gestures_to_people(
    gestures: Sequence[GestureDetection],
    people_boxes: Sequence[Sequence[int]],
    person_keypoints: Sequence,
    track_ids: Sequence[int],
    max_wrist_dist_ratio: float = 0.65,
) -> list[GestureDetection]:
    """Associate HaGRIDv2 hand detections to tracked people via wrists or expanded person boxes."""
    if not gestures or not people_boxes:
        return []

    linked: list[GestureDetection] = []
    per_track_centers: dict[int, list[tuple[float, float]]] = {}

    for det in gestures:
        hcx = (det.x1 + det.x2) * 0.5
        hcy = (det.y1 + det.y2) * 0.5

        best_track_id: int | None = None
        best_dist = float("inf")

        for idx, box in enumerate(people_boxes):
            track_id = track_ids[idx] if idx < len(track_ids) else idx + 1
            x1, y1, x2, y2 = box
            diag = math.hypot(max(1.0, float(x2 - x1)), max(1.0, float(y2 - y1)))
            max_dist = max(60.0, diag * max_wrist_dist_ratio)

            kp_raw = person_keypoints[idx] if idx < len(person_keypoints) else None
            matched_wrist = False
            if kp_raw is not None:
                kp = np.asarray(kp_raw, dtype=np.float32)
                if kp.ndim == 2 and kp.shape[0] >= 11 and kp.shape[1] >= 3:
                    for wrist_idx in (KP_LEFT_WRIST, KP_RIGHT_WRIST):
                        wrist = _valid_kp(kp, wrist_idx, conf_threshold=0.25)
                        if wrist is None:
                            continue
                        dist = math.hypot(hcx - wrist[0], hcy - wrist[1])
                        if dist <= max_dist and dist < best_dist:
                            best_dist = dist
                            best_track_id = track_id
                            matched_wrist = True

            if not matched_wrist:
                bw = max(16.0, float(x2 - x1))
                bh = max(24.0, float(y2 - y1))
                mx = bw * 0.25
                my = bh * 0.25
                if (x1 - mx) <= hcx <= (x2 + mx) and (y1 - my) <= hcy <= (y2 + my):
                    box_dist = math.hypot(hcx - (x1 + x2) * 0.5, hcy - (y1 + y2) * 0.5) + 1000.0
                    if box_dist < best_dist:
                        best_dist = box_dist
                        best_track_id = track_id

        if best_track_id is None:
            continue

        existing = per_track_centers.setdefault(best_track_id, [])
        if len(existing) >= 2:
            continue
        hand_diag = max(24.0, math.hypot(det.x2 - det.x1, det.y2 - det.y1))
        if any(math.hypot(hcx - cx, hcy - cy) < hand_diag * 0.45 for cx, cy in existing):
            continue
        existing.append((hcx, hcy))

        linked.append(
            GestureDetection(
                x1=det.x1,
                y1=det.y1,
                x2=det.x2,
                y2=det.y2,
                gesture=det.gesture,
                label=det.label,
                confidence=det.confidence,
                track_id=best_track_id,
            )
        )

    return linked


class GestureTracker:
    """Confirm hand gestures across consecutive frames, hold through brief drops, and log cooldown events."""

    def __init__(
        self,
        min_confirm_frames: int = 2,
        hold_frames: int = 6,
        event_cooldown_sec: float = 3.0,
        max_recent_events: int = 8,
    ):
        self.min_confirm_frames = max(1, int(min_confirm_frames))
        self.hold_frames = max(0, int(hold_frames))
        self.event_cooldown_sec = max(0.0, float(event_cooldown_sec))
        self.max_recent_events = max(1, int(max_recent_events))
        self._tracks: dict[int, dict] = {}
        self.recent_events: list[dict] = []
        self.last_new_events: list[dict] = []

    def configure(
        self,
        *,
        min_confirm_frames: int | None = None,
        hold_frames: int | None = None,
        event_cooldown_sec: float | None = None,
    ) -> None:
        if min_confirm_frames is not None:
            self.min_confirm_frames = max(1, int(min_confirm_frames))
        if hold_frames is not None:
            self.hold_frames = max(0, int(hold_frames))
        if event_cooldown_sec is not None:
            self.event_cooldown_sec = max(0.0, float(event_cooldown_sec))

    def update(
        self,
        detections: Sequence[GestureDetection] | None,
        active_track_ids: set[int],
        now: float,
        timestamp_iso: str,
        ran_inference: bool = True,
    ) -> list[GestureDetection]:
        self.last_new_events = []
        for tid in list(self._tracks):
            if tid not in active_track_ids:
                del self._tracks[tid]

        if ran_inference:
            best_by_track: dict[int, GestureDetection] = {}
            for det in detections or ():
                if det.track_id is None or det.track_id not in active_track_ids:
                    continue
                prev_best = best_by_track.get(det.track_id)
                if prev_best is None or det.confidence > prev_best.confidence:
                    best_by_track[det.track_id] = det

            for tid, det in best_by_track.items():
                entry = self._tracks.setdefault(
                    tid,
                    {
                        "candidate": None,
                        "streak": 0,
                        "confirmed": None,
                        "missed": 0,
                        "last_event_gesture": None,
                        "last_event_at": float("-inf"),
                    },
                )
                if entry["candidate"] == det.gesture:
                    entry["streak"] += 1
                else:
                    entry["candidate"] = det.gesture
                    entry["streak"] = 1

                if entry["streak"] >= self.min_confirm_frames:
                    entry["confirmed"] = det
                    entry["missed"] = 0
                    changed = entry["last_event_gesture"] != det.gesture
                    cooldown_ok = (now - entry["last_event_at"]) >= self.event_cooldown_sec
                    if changed or cooldown_ok:
                        entry["last_event_gesture"] = det.gesture
                        entry["last_event_at"] = now
                        event_item = {
                            "track_id": det.track_id,
                            "gesture": det.gesture,
                            "label": det.label,
                            "confidence": round(det.confidence * 100, 1),
                            "detected_at": timestamp_iso,
                        }
                        self.last_new_events.append(event_item)
                        self.recent_events = ([event_item] + self.recent_events)[: self.max_recent_events]

            for tid, entry in list(self._tracks.items()):
                if tid in best_by_track:
                    continue
                entry["candidate"] = None
                entry["streak"] = 0
                if entry["confirmed"] is not None:
                    entry["missed"] += 1
                    if entry["missed"] > self.hold_frames:
                        entry["confirmed"] = None

        confirmed: list[GestureDetection] = []
        for entry in self._tracks.values():
            if entry["confirmed"] is not None:
                confirmed.append(entry["confirmed"])
        confirmed.sort(key=lambda item: item.confidence, reverse=True)
        return confirmed

    def clear(self, clear_events: bool = False) -> None:
        self._tracks.clear()
        self.last_new_events.clear()
        if clear_events:
            self.recent_events.clear()


def draw_gesture_overlays(frame: np.ndarray, gestures: Sequence[GestureDetection]) -> None:
    """Draw sleek mint corner brackets and dark-teal label pills for confirmed hand gestures."""
    if frame is None or frame.size == 0 or not gestures:
        return
    height, width = frame.shape[:2]
    bracket_color = (204, 240, 145)
    pill_bg = (24, 52, 56)

    for item in gestures:
        x1 = max(0, min(width - 1, int(item.x1)))
        y1 = max(0, min(height - 1, int(item.y1)))
        x2 = max(0, min(width - 1, int(item.x2)))
        y2 = max(0, min(height - 1, int(item.y2)))
        if x2 <= x1 + 4 or y2 <= y1 + 4:
            continue

        arm = max(8, min(18, min(x2 - x1, y2 - y1) // 3))
        for cx, cy, sx, sy in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
            cv2.line(frame, (cx, cy), (cx + sx * arm, cy), bracket_color, 2, cv2.LINE_AA)
            cv2.line(frame, (cx, cy), (cx, cy + sy * arm), bracket_color, 2, cv2.LINE_AA)

        label = f"{item.label} {item.confidence * 100:.0f}%"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
        px1 = max(0, min(width - tw - 10, x1))
        py2 = max(th + 8, y1 - 2)
        py1 = max(0, py2 - th - 8)
        px2 = min(width - 1, px1 + tw + 10)
        cv2.rectangle(frame, (px1, py1), (px2, py2), pill_bg, -1)
        cv2.putText(
            frame,
            label,
            (px1 + 5, py2 - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            bracket_color,
            1,
            cv2.LINE_AA,
        )
