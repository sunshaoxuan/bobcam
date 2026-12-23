"""Own capture resources in the worker. Commit a change only after it opens."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import queue
import threading
from time import monotonic

import cv2

from .platforms import camera_backend


class Route:
    def __init__(self, stack, session, name, initial, factory, *, background=False):
        self.session, self.name, self.factory = session, name, factory
        self.key = initial
        self.pending = None
        self.pool = ThreadPoolExecutor(1) if background else None
        self.resources, self.value = self.open(initial)
        stack.callback(self.close)

    def open(self, key):
        with ExitStack() as resources:
            value = self.factory(key, resources)
            return resources.pop_all(), value

    def poll(self):
        target = self.session.desired[self.name]
        if self.pending is None and target == self.key:
            return False
        requested = target
        try:
            if self.pool:
                if self.pending is None:
                    self.pending = target, self.pool.submit(self.open, target)
                requested, future = self.pending
                if not future.done():
                    return False
                self.pending = None
                resources, value = future.result()
            else:
                resources, value = self.open(target)
        except InterruptedError:
            raise
        except Exception as exc:
            self.session.reject(self.name, requested, self.key, exc)
            return False
        if requested != self.session.desired[self.name] or self.session.stop.is_set():
            resources.close()
            return False
        old = self.resources
        self.key, self.value, self.resources = requested, value, resources
        old.close()
        return True

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)
            if self.pending:
                future = self.pending[1]
                if not future.cancelled() and not future.exception():
                    future.result()[0].close()
        self.resources.close()


class VideoInput:
    def __init__(self, source, size, fps, resources):
        self.file = isinstance(source, str)
        self.cap = (cv2.VideoCapture(source) if self.file
                    else cv2.VideoCapture(source, camera_backend(cv2)))
        resources.callback(self.cap.release)
        if not self.cap.isOpened():
            raise RuntimeError("打不开视频源，请检查文件或设备权限")
        if self.file:
            self.rate = self.cap.get(cv2.CAP_PROP_FPS) or fps
        else:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
            self.cap.set(cv2.CAP_PROP_FPS, fps)
        ok, self.first = self.cap.read()
        if not ok or self.first is None:
            raise RuntimeError("视频源没有返回画面")

    def read(self, elapsed, index):
        if self.first is not None:
            frame, self.first = self.first, None
            return frame, 1
        if self.file:
            for _ in range(max(0, int(elapsed * self.rate) - index)):
                if not self.cap.grab():
                    break
                index += 1
        ok, frame = self.cap.read()
        if not ok and not self.file:
            raise RuntimeError("摄像头已断开")
        return frame if ok else None, index + 1


class Microphone:
    def __init__(self, sd, params, resources, stop):
        self.pending = queue.Queue(maxsize=24)
        self.dropped = threading.Event()
        self.stop = stop
        self.step = params["blocksize"] / params["samplerate"]
        self.stream = resources.enter_context(sd.InputStream(callback=self.capture, **params))

    def capture(self, data, frames, timing, status):
        if self.stop.is_set():
            return
        if status.input_overflow:
            self.dropped.set()
        if self.pending.full():
            try:
                self.pending.get_nowait()
                self.dropped.set()
            except queue.Empty:
                pass
        age = timing.currentTime - timing.inputBufferAdcTime
        stamp = monotonic() - (age if 0 < age < 2 else self.step)
        self.pending.put_nowait((data.copy(), stamp))
