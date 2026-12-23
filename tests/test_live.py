"""Exercise the real Qt session and MP4 writer without using physical devices."""
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import cv2
import numpy as np

from studio import media


def test_live_controls(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    from studio.app import QApplication, Studio
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(media, "OUTPUT", tmp_path)
    full = "dlopen(" + "a" * 150 + "_CoreMedia.so) Symbol not found: test_symbol"
    cameras = SimpleNamespace(enumerate_cameras=lambda _: (_ for _ in ()).throw(ImportError(full)))
    monkeypatch.setitem(sys.modules, "cv2_enumerate_cameras", cameras)
    writes, closed, sent = [], [], []

    class Stream:
        def __init__(self, device, **kwargs):
            if device == 90:
                raise RuntimeError("simulated unavailable speaker")
            self.device = device

        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.append(self.device)

        def write(self, data):
            writes.append((self.device, data.shape))

    class Virtual(Stream):
        def __init__(self, *args, **kwargs):
            super().__init__("virtual")

        def send(self, data):
            sent.append(data.shape)

    monkeypatch.setitem(sys.modules, "pyvirtualcam", SimpleNamespace(
        Camera=Virtual, PixelFormat=SimpleNamespace(BGR=1)))
    sd = SimpleNamespace(query_devices=lambda *args: dict(default_samplerate=48000,
                         max_output_channels=2) if args else [],
                         query_hostapis=lambda: [], OutputStream=Stream)
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    clip = tmp_path / "sample.avi"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 30, (320, 180))
    for _ in range(180):
        writer.write(np.full((180, 320, 3), (0, 0, 240), np.uint8))
    writer.release()

    def wait(until, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if until():
                return
            time.sleep(.015)
        raise AssertionError((win.state.text(), win.note.text()))

    def snap(name):
        if os.environ.get("BOBCAM_TEST_IMAGES"):
            assert win.grab().save(str(Path(os.environ["BOBCAM_TEST_IMAGES"]) / name))

    win = Studio()
    win.show()
    try:
        app.processEvents()
        assert win.copy_error.isVisible()
        snap("load_error.png")
        win.copy_error.click()
        assert full in app.clipboard().text() and full in capsys.readouterr().err
        cameras.enumerate_cameras = lambda _: []
        win.devices()
        assert win.copy_error.isHidden()
        win.play.click()
        wait(lambda: win.preview.image is not None)
        win.resolution.setCurrentIndex(1)
        assert win.job.desired["size"] == (1920, 1080)
        win.play.click()
        wait(lambda: not win.job)
        win.resolution.setCurrentIndex(0)
        win.record.click()
        job = win.job
        wait(lambda: job.preview is not None)
        assert not win.resolution.isEnabled()
        assert all(w.isEnabled() for w in [win.camera, win.mic, win.sink, win.virtual,
                                          win.face, win.voice, win.gain, win.delay, win.pitch])
        win.sink.addItem("耳机", 21)
        win.sink.addItem("不可用", 90)
        win.sink.setCurrentIndex(1)
        wait(lambda: len(writes) >= 4)
        win.sink.setCurrentIndex(2)
        wait(lambda: win.sink.currentData() == 21 and win.copy_error.isVisible())
        assert "simulated unavailable" in win.note.toolTip()
        win.camera.addItem("短片", str(clip))
        win.camera.setCurrentIndex(1)
        win.virtual.setChecked(True)
        wait(lambda: sent and job.preview.pixelColor(0, 0).red() > 180)
        win.pitch.setValue(9)
        win.gain.setValue(-3)
        win.strength.setValue(42)
        win.delay.setValue(120)
        assert (job.o.pitch, job.o.gain, job.o.strength, job.o.delay) == (9, -3, 42, 120)
        win.devices()
        assert win.camera.currentData() == str(clip) and win.sink.currentData() == 21
        win.mic.setCurrentIndex(1)
        wait(lambda: win.bars[0].value() == 0)
        win.mic.setCurrentIndex(0)
        wait(lambda: win.bars[0].value() > 0)
        win.sink.setCurrentIndex(0)
        win.camera.setCurrentIndex(0)
        win.virtual.setChecked(False)
        wait(lambda: "virtual" in closed and 21 in closed and job.preview.pixelColor(0, 0).red() < 80)
        assert win.job is job
        snap("live.png")
        win.play.click()
        wait(lambda: not win.job, 30)
        result, = tmp_path.glob("*.mp4")
        assert job.failure is None and result.stat().st_size > 0
        pcm = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(result),
                                                    "-vn", "-f", "f32le", "-"]), "<f4")
        assert np.max(abs(pcm)) > .03
        cap = cv2.VideoCapture(str(result))
        try:
            red = []
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                red.append(frame[0, 0, 2] > 180)
            assert not red[0] and any(red) and not red[-1]
        finally:
            cap.release()
    finally:
        if win.job:
            win.job.stop.set()
            wait(lambda: not win.job, 30)
        win.close()

def test_hot_mic_and_model(monkeypatch):
    from threading import Thread
    from contextlib import ExitStack


    closed, peaks, converted = [], [], []

    class Input:
        def __init__(self, callback, device, **params):
            self.device = device
            self.callback = callback
            self.active = True

        def __enter__(self):
            for _ in range(5):
                self.callback(np.full((1920, 1), .6, np.float32), 1920,
                              SimpleNamespace(currentTime=.04, inputBufferAdcTime=0),
                              SimpleNamespace(input_overflow=False))
            return self

        def __exit__(self, *args):
            closed.append(self.device)

        def stop(self):
            self.active = False

    class Model:
        latency = .04
        has_f0 = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.append("model")

        def start(self, path, pitch, stop):
            assert path == "test.pth"

        def convert(self, data, pitch):
            converted.append((len(data), pitch))
            return data

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(
        InputStream=Input, query_devices=lambda *a: dict(default_samplerate=48000, max_input_channels=1)))
    monkeypatch.setattr(media, "voice_engine", Model)
    monkeypatch.setattr(media, "MAC", False)
    session = media.Session(media.Options(mic=None, pitch=2))
    from PySide6.QtCore import Qt
    session.meter.connect(lambda a, b: peaks.append(a), Qt.ConnectionType.DirectConnection)

    def wait(until):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if until():
                return
            time.sleep(.01)
        raise AssertionError(session.failure)

    with ExitStack() as stack:
        worker = Thread(target=session.sound_loop, args=(None, time.monotonic()))
        worker.start()
        stack.callback(worker.join)
        stack.callback(session.stop.set)
        session.choose("mic", 7)
        wait(lambda: peaks and max(peaks) > .5)
        session.choose("mic", -1)
        wait(lambda: 7 in closed)
        session.choose("model", "test.pth")
        wait(lambda: (media.BLOCK, 2) in converted)
        session.choose("model", "")
        wait(lambda: "model" in closed)
        session.choose("mic", None)
        wait(lambda: peaks[-1] == 0)
    assert session.failure is None
