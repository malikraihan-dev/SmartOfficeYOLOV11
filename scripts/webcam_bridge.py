"""Share the laptop webcam with the Docker backend as an MJPEG stream.

Docker Desktop on Windows cannot pass a webcam into a container. This script runs on
Windows, opens the webcam with OpenCV and serves it at http://<host>:<port>/video.
The backend container reads it through SMARTOFFICE_CAMERA_SOURCE=http://host.docker.internal:8081/video.

The webcam is opened only while at least one client is reading the stream, so turning
the camera off in the dashboard also releases the webcam (and its light) here.

    python scripts/webcam_bridge.py            # webcam 0 on port 8081
    python scripts/webcam_bridge.py --index 1  # another camera
"""

import argparse
import json
import logging
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

BOUNDARY = "frame"
IDLE_RELEASE_SECONDS = 5


class Webcam:
    """One capture thread; every client gets the newest JPEG, stale frames are skipped."""

    def __init__(self, index, width, height, fps, quality):
        self.index, self.width, self.height = index, width, height
        self.interval = 1.0 / fps
        self.encode = [cv2.IMWRITE_JPEG_QUALITY, quality]
        self.condition = threading.Condition()
        self.jpeg, self.sequence = None, 0
        self.clients, self.last_client_left = 0, float("-inf")
        self.is_open, self.error = False, None
        self.stopping = threading.Event()
        threading.Thread(target=self._run, name="webcam-capture", daemon=True).start()

    def _open(self):
        backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF) if os.name == "nt" else (cv2.CAP_ANY,)
        for backend in backends:
            cap = cv2.VideoCapture(self.index, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, _ = cap.read()
                if ok:
                    return cap
            cap.release()
        return None

    def _wanted(self):
        with self.condition:
            return self.clients > 0 or time.monotonic() - self.last_client_left < IDLE_RELEASE_SECONDS

    def _run(self):
        cap = None
        while not self.stopping.is_set():
            if not self._wanted():
                if cap is not None:
                    cap.release()
                    cap = None
                    self.is_open = False
                    logging.info("No viewers: webcam %s released", self.index)
                with self.condition:
                    self.condition.wait(timeout=0.5)
                continue
            if cap is None:
                cap = self._open()
                if cap is None:
                    self.error = f"Webcam {self.index} tidak dapat dibuka (dipakai aplikasi lain atau izin kamera Windows mati)"
                    logging.warning(self.error)
                    self.stopping.wait(2)
                    continue
                self.is_open, self.error = True, None
                logging.info("Webcam %s opened", self.index)
            started = time.monotonic()
            ok, frame = cap.read()
            if not ok or frame is None:
                logging.warning("Webcam %s stopped delivering frames; reopening", self.index)
                cap.release()
                cap, self.is_open = None, False
                continue
            ok, encoded = cv2.imencode(".jpg", frame, self.encode)
            if ok:
                with self.condition:
                    self.jpeg = encoded.tobytes()
                    self.sequence += 1
                    self.condition.notify_all()
            self.stopping.wait(max(0.0, self.interval - (time.monotonic() - started)))
        if cap is not None:
            cap.release()

    def frames(self):
        """Yield the newest JPEG each time a new one exists; counts this caller as a viewer."""
        with self.condition:
            self.clients += 1
            self.condition.notify_all()
        seen = -1
        try:
            while not self.stopping.is_set():
                with self.condition:
                    if not self.condition.wait_for(lambda: self.sequence != seen or self.stopping.is_set(), timeout=10):
                        continue
                    seen, jpeg = self.sequence, self.jpeg
                if jpeg is not None:
                    yield jpeg
        finally:
            with self.condition:
                self.clients -= 1
                self.last_client_left = time.monotonic()

    def status(self):
        with self.condition:
            return {"index": self.index, "camera_open": self.is_open, "clients": self.clients, "error": self.error}


def handler_for(webcam):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0] == "/video":
                return self._stream()
            if self.path == "/health":
                body = json.dumps(webcam.status()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404)

        def _stream(self):
            # A small send buffer keeps the reader close to live instead of queueing old frames.
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 64 * 1024)
            self.send_response(200)
            self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            logging.info("Viewer connected from %s", self.client_address[0])
            try:
                for jpeg in webcam.frames():
                    self.wfile.write(f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode())
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            logging.info("Viewer from %s left", self.client_address[0])

        def log_message(self, *_):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Serve the laptop webcam as MJPEG for the Docker backend.")
    parser.add_argument("--index", type=int, default=0, help="webcam index (default 0)")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1: this computer only)")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=float, default=15)
    parser.add_argument("--quality", type=int, default=80, help="JPEG quality 1-100")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    webcam = Webcam(args.index, args.width, args.height, args.fps, args.quality)
    server = ThreadingHTTPServer((args.host, args.port), handler_for(webcam))
    server.daemon_threads = True
    logging.info("Webcam bridge ready: http://%s:%s/video (Ctrl+C to stop)", args.host, args.port)
    logging.info("Docker backend reads it at http://host.docker.internal:%s/video", args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        webcam.stopping.set()
        server.server_close()


if __name__ == "__main__":
    main()
