---
name: visiair-spec
description: Authoritative technical specification for VisiAir (SmartOffice_YOLOv11): architecture, hybrid YOLO-Pose & desk-object vision pipeline, soft frosted privacy blur, HaGRIDv2 roadmap hooks, REST/MQTT/DB contracts, frontend design system, and verification commands.
---

# VisiAir (`SmartOffice_YOLOv11`) Technical Specification

Use this specification alongside `AGENTS.md` and `.agents/skills/visiair-website/SKILL.md` whenever modifying backend vision logic, API routes, database schema, or frontend pages.

## 1. Architecture & Runtime Stack

- **Frontend (`frontend/`):** Next.js 16 (React 19, TypeScript), Geist font (`geist/font/sans`), `motion/react`, `@number-flow/react`, `lucide-react`, `sonner`.
- **Backend (`backend/`):** Flask (`app.py`), modular vision & privacy helpers (`vision_pipeline.py`), camera worker (`camera_worker.py`, `camera_sources.py`), Ultralytics YOLO + OpenCV (`cv2`), YuNet ONNX (`face_detection_yunet_2023mar.onnx`), audio energy monitor (`sounddevice`).
- **Database (`backend/database.py`):** Dual-engine adapter supporting PostgreSQL (`DATABASE_URL` / `SMARTOFFICE_DATABASE_URL`) and SQLite fallback (`smartoffice.db` + `instance/admin_auth.db`).
- **Telemetry (`SCD40_ESP32.ino`, `backend/mqtt_listener.py`):** ESP32 + SCD40 CO2/temperature/humidity via MQTT (Mosquitto) or HTTP `POST /api/scd40`.
- **Deployment (`docker-compose.yml`) & Hybrid Mode (Opsi A):** Services `postgres`, `mosquitto`, `backend` (port `5000`), `frontend` (port `3000`). Recommended GPU setup on Windows: keep `postgres` (`127.0.0.1:5433`) and `mosquitto` (`127.0.0.1:1883`) in Docker (`npm run infra:up`), and run `backend/app.py` (with PyTorch CUDA + FP16) and `frontend` locally (`npm run dev`) using `backend/.env`.

## 2. Vision & Privacy Pipeline

- **Single-Model Pose Detection (`backend/vision_pipeline.py`, `backend/app.py`):**
  - **Device & Acceleration:** `resolve_inference_device(SMARTOFFICE_DEVICE=auto)` auto-selects `cuda:0` with FP16 (`half=True`) when available, falling back to CPU. OpenCV uses `cv2.setUseOptimized(True)` (multi-core by default; override via `SMARTOFFICE_CV_THREADS`).
  - **Every frame (`model`):** `yolo11s-pose.pt` (configured via `SMARTOFFICE_MODEL` / `SMARTOFFICE_POSE_MODEL`) runs at `imgsz=320` to detect `person` bounding boxes, 17 COCO keypoints, posture (`Duduk`, `Berdiri`, `Mengangkat tangan`, `Terdeteksi`), head keypoints (`0..4`), and Stage-2-ready wrist/elbow hand ROIs (`7..10`). Desk-object detection is removed; `evaluation_samples.objects_json` stores `"[]"` for schema compatibility.
- **Frame Resolution, Stream & Async Persistence:**
  - `latest_clean_frame` is capped at max width `960px` (unblurred, no overlays) for `/api/training/capture` and future HaGRIDv2 hand crops.
  - Working display/inference frame is capped at max width `640px` (direct webcam opened at `640x480 @ 30 FPS` via `camera_sources.py`) and MJPEG stream encodes at `SMARTOFFICE_JPEG_QUALITY=75`.
  - DB/disk writes (`save_quality_event`, auto `save_snapshot`, `save_evaluation_sample`, `save_spatiotemporal_data`) are offloaded off the camera loop via `AsyncPersistenceWorker`.
- **Soft Frosted Privacy Blur (`apply_soft_frosted_oval`, `FaceBlurTracker`, `FaceDetectCadenceCache`):**
  - **Smart YuNet cadence:** `FaceDetectCadenceCache` skips YuNet when `person_count == 0` and runs YuNet every `SMARTOFFICE_YUNET_INTERVAL` frames (default `3`), while YOLO-Pose head keypoints + `FaceBlurTracker` EMA keep blur smooth on intermediate frames.
  - **Detection priority:** YuNet primary face detection (with eye-line tilt angle) -> YOLO-Pose 5 head keypoints (`0..4`) fallback for side profiles / downward gaze -> person-box head fallback only when both YuNet and pose head keypoints are unavailable.
  - **Temporal smoothing:** Per-`track_id` EMA smoothing (`ema_alpha=0.42`) + hold-frames (`max_hold_frames=6`) with center-motion compensation to eliminate flicker.
  - **Rendering:** Full-frame ROI coordinates (never clipped inside person box), downscale-blur-upscale frosted effect, wide Gaussian alpha feathering (`sigma = min(rx, ry) * 0.34`), and **no** hard contour outline.
  - **Skeleton safety:** `draw_subtle_pose_skeleton` draws only body limbs/joints (`5..16`, excluding `0..4`) so landmarks never overlap the blurred face.
- **Stage 2 HaGRIDv2 Hand Gesture (`YOLOv10n_gestures.pt`):**
  - Loaded via `SMARTOFFICE_GESTURE_MODEL` (toggleable at runtime via `POST /api/gesture/settings` & `SettingsStore` `"gesture"`), runs at `imgsz=512` every `SMARTOFFICE_GESTURE_INTERVAL=2` frames via `GestureCadenceCache` (skipped automatically when `person_count == 0`).
  - Defaults to `SMART_OFFICE_GESTURE_PRESET` (10 clear classes: `like`, `dislike`, `ok`, `palm`, `stop`, `peace`, `take_picture`, `call`, `mute`, `timeout`), switchable to all 32 supported classes (`ALL_SUPPORTED_GESTURES`) or custom selection in `/settings`, with configurable `confidence` (`0.25..0.95`), `confirm_frames` (`1..6`), and `action_cooldown_sec` (`2..60s`).
  - Automated actions: `take_picture` / `peace` trigger auto-snapshot (`save_snapshot` via `persistence_worker`, respecting `action_cooldown_sec`); confirmed gesture events publish JSON to MQTT topic `MQTT_GESTURE_TOPIC` (`smartoffice/gesture/events`). `associate_gestures_to_people` links hands to tracked people via wrist keypoints (`KP_LEFT_WRIST=9`, `KP_RIGHT_WRIST=10`), and `draw_gesture_overlays` renders mint corner brackets + dark-teal label pills.

## 3. API & Data Contracts

- **Health & Status:** `GET /api/health` (service, DB engine, MQTT config, active model, pose & HaGRIDv2 gesture info, inference device), `GET /api/status` (admin full telemetry, `postures`, `dominant_posture`, `pose_enabled`, `gesture_enabled`, `gesture_model_name`, `active_gestures`, `dominant_gesture`, `recent_gestures`, `gesture_settings`, `gesture_catalog`, `gesture_preset_smart_office`, `gesture_mqtt_topic`, `privacy_blur_mode`, `snapshots`, `zone_*`), `GET /api/member/status` (member sensor subset).
- **Camera & Vision:** `GET /video_feed`, `GET /api/camera/devices`, `POST /api/camera/power`, `POST /api/camera/source`, `POST /api/camera/scan`, `POST /api/camera/reconnect`, `POST /api/detection/settings`, `POST /api/gesture/settings`, `POST /api/snapshot`, `POST /api/training/capture`, `GET /api/training/export`, `GET /api/evaluation`, `POST /api/evaluation/<id>/review`, `GET /api/export/colab`.
- **Sensors & Audio:** `POST /api/scd40`, `GET /api/sensors/dataset`, `GET /api/sensors/export`, `GET /api/sensors/insights`, `POST /api/sensors/thresholds`, `GET /api/audio/evaluation`, `POST /api/audio/review/<id>`, `POST /api/audio/threshold`, `POST /api/audio/calibrate`, `POST /api/data/clear`.
- **Auth & Users:** `/api/auth/login`, `/api/auth/register`, `/api/auth/logout`, `/api/auth/session`, `/api/auth/providers`, `/api/auth/google/start`, `/api/auth/users*`, `/api/auth/registrations/*`.
- **SQLite / PostgreSQL Tables:** `sensor_readings`, `evaluation_samples`, `occupancy_samples`, `tracking_points`, `quality_events`, `audio_samples`, `zone_visits`, `runtime_settings`, plus auth/room-history tables initialized by `admin_auth.py` and `room_history.py`.

## 4. Frontend Routes & Design System

- **Routes:**
  - Public/Auth: `/` (`LandingPage`), `/login`, `/register`, `/account`.
  - Authenticated (`(office)` via `OfficeShell`): `/monitoring` (admin `Monitoring` or member `MemberMonitoring`), `/datasets/sensors`, `/datasets/vision`, `/models`, `/users`, `/settings`.
- **Design Tokens (`frontend/src/styles/visiair.css`):**
  - `--background: #f1f5f3`, `--surface-muted: #f4f8f6`, `--foreground: #102d32`, `--muted: #4b6264`, `--border: #d5e3df`, `--primary: #12614e`, `--accent: #91f0cc`, `--sidebar: #102d32`, `--dark-panel: #15383d`, `--radius-card: 14px`.
  - Follow `design-taste-frontend` guardrails: real UI previews over generic marketing copy, equal edges, zero violet/lavender, accessible focus rings, and `prefers-reduced-motion` compliance.

## 5. Verification Commands

- **Backend unit tests (Windows PowerShell):**
  `Set-Location SmartOffice_YOLOv11\backend; $env:YOLO_CONFIG_DIR="$env:TEMP\Ultralytics"; python -m unittest discover -s tests -v`
- **Frontend typecheck & compat build:**
  `Set-Location SmartOffice_YOLOv11\frontend; npm.cmd run typecheck` (or `npm.cmd run build:compat`, `npm.cmd run test:e2e`)
- **Knowledge graph refresh:**
  `Set-Location SmartOffice_YOLOv11; .\graphify.cmd update .`
