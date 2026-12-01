"""One producer per backend process; slow subscribers skip obsolete frames."""
import logging
import threading


class CameraWorker:
    def __init__(self, source, *, enabled=True):
        self.source = source
        self.condition = threading.Condition()
        self.stop_event = threading.Event()
        self.thread = None
        self.frame = None
        self.sequence = 0
        self.error = None
        self.enabled = enabled
        self.generation = 0
        self.running = False

    def power(self):
        with self.condition:
            return self.enabled, self.running

    def set_enabled(self, enabled):
        with self.condition:
            if self.enabled != enabled:
                self.enabled = enabled
                self.generation += 1
                self.frame = None
                self.condition.notify_all()

    def start(self):
        with self.condition:
            if self.stop_event.is_set():
                return
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="camera-inference", daemon=True)
                self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            with self.condition:
                self.condition.wait_for(lambda: self.enabled or self.stop_event.is_set())
                if self.stop_event.is_set():
                    return
                generation = self.generation
                self.running = True
            frames = self.source()
            try:
                for frame in frames:
                    with self.condition:
                        if self.stop_event.is_set() or generation != self.generation:
                            break
                        self.frame = frame
                        self.sequence += 1
                        self.error = None
                        self.condition.notify_all()
            except Exception as error:
                logging.exception("Camera worker failed; retrying")
                with self.condition:
                    self.error = str(error)
                    self.frame = None
                    self.condition.notify_all()
            finally:
                frames.close()
                with self.condition:
                    self.running = False
                    self.condition.notify_all()
            self.stop_event.wait(1)

    def subscribe(self):
        self.start()
        sequence = -1
        with self.condition:
            generation = self.generation
        while not self.stop_event.is_set():
            with self.condition:
                self.condition.wait_for(lambda: self.stop_event.is_set() or
                                        not self.enabled or generation != self.generation or
                                        (self.frame is not None and self.sequence != sequence))
                if self.stop_event.is_set() or not self.enabled or generation != self.generation:
                    return
                sequence, frame = self.sequence, self.frame
            yield frame

    def clear_frame(self):
        with self.condition:
            self.frame = None

    def stop(self):
        self.stop_event.set()
        with self.condition:
            self.condition.notify_all()
        if self.thread is not None:
            self.thread.join(timeout=5)
