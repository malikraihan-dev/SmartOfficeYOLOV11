"""Probe local video devices from the camera worker that owns the active capture."""

import os
from pathlib import Path

import cv2

MAX_CAMERA_INDEX = 63


def local_camera_indices():
    if os.name == 'nt':
        return range(8)
    indices = (path.name[5:] for path in Path('/dev').glob('video*'))
    return sorted(int(index) for index in indices if index.isdigit() and int(index) <= MAX_CAMERA_INDEX)


def camera_candidates(preference, configured_source):
    if preference is not None:
        return [preference]
    configured = int(configured_source) if configured_source.isdigit() else configured_source
    return list(dict.fromkeys(([configured] if configured_source else []) + list(local_camera_indices())))


def open_camera(source):
    backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF) if os.name == 'nt' and isinstance(source, int) else (cv2.CAP_ANY,)
    for backend in backends:
        try:
            cap = cv2.VideoCapture(source, backend)
        except cv2.error:
            continue
        opened = False
        try:
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                cap.set(cv2.CAP_PROP_FPS, 30)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, frame = cap.read()
                if ok and frame is not None:
                    opened = True
                    return cap, frame
        except cv2.error:
            continue
        finally:
            if not opened:
                cap.release()
    return None, None


def scan_local_cameras(active_index, should_continue=None):
    available = {active_index} if isinstance(active_index, int) else set()
    for index in local_camera_indices():
        if should_continue is not None and not should_continue():
            break
        if index in available:
            continue
        cap, _ = open_camera(index)
        if cap is not None:
            cap.release()
            available.add(index)
    return sorted(available)
