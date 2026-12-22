"""Realtime pipeline. All capture timestamps use the same monotonic clock."""
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
from time import monotonic
import wave

import cv2
import numpy as np
from .pitch import Pitch
from scipy.signal import resample_poly
from PySide6.QtCore import Signal, QThread
from PySide6.QtGui import QImage

from .face import FaceEngine
from .platforms import MAC, RECORDINGS, FLAGS, camera_backend, hardware_encoder
from .voice import voice_engine, BLOCK, RATE

OUTPUT = RECORDINGS
FPS = 30



@dataclass
class Options:
    camera: int = -1  # synthetic input
    video: str = ''
    mic: int | None = None
    monitor: int | None = None
    portrait: str = ""
    model: str = ""
    size: tuple = (1280, 720)
    virtual: bool = False
    record: bool = False
    pitch: int = 0
    gain: int = 0
    strength: int = 100
    delay: int = 0


def encoder_args(size):
    hardware = hardware_encoder()
    check = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=size=%dx%d" % size, "-frames:v", "1",
                            *hardware, "-f", "null", "-"], capture_output=True,
                           creationflags=FLAGS)
    return hardware if not check.returncode else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18"]


class Recorder:
    """Write CFR video from capture timestamps and align the PCM sample clock at mux."""
    def __init__(self, size, folder=None):
        codec = encoder_args(size)
        folder = Path(folder or OUTPUT)
        folder.mkdir(exist_ok=True, parents=True)
        self.tmp = tempfile.TemporaryDirectory(dir=folder)
        self.video = Path(self.tmp.name) / "frames.mp4"
        self.wav = Path(self.tmp.name) / "sound.wav"
        self.final = folder / datetime.now().strftime("BobCam_%Y%m%d_%H%M%S_%f.mp4")
        self.count = self.samples = 0
        self.last = None
        self.encoder = subprocess.Popen([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt",
            "yuv420p", "-s", "%dx%d" % size, "-r", str(FPS), "-i", "pipe:0",
            *codec, "-pix_fmt",
            "yuv420p", str(self.video)], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=FLAGS)

        self.audio = wave.open(str(self.wav), "wb")
        self.audio.setparams((1, 2, RATE, 0, 'NONE', ''))
        self.frames = queue.Queue(maxsize=4)
        self.failure = None
        self.worker = threading.Thread(target=self.encode)
        self.worker.start()

    def encode(self):
        try:
            while True:
                item = self.frames.get()
                if item is None:
                    break
                self.write_frame(*item)
        except Exception as exc:
            self.failure = exc

    def push(self, frame, stamp):
        if self.failure:
            raise self.failure
        try:
            self.frames.put((frame, stamp), timeout=.008)
        except queue.Full:
            # Keep capture responsive. Next timestamp accounts for skipped frames.
            pass

    def write_frame(self, frame, stamp):
        if self.last is None:
            self.start = stamp
        target = round((stamp - self.start) * FPS)
        while self.count < target:
            self.encoder.stdin.write(self.last)
            self.count += 1
        self.last = memoryview(cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420)).cast("B")

    def sound(self, pcm, stamp):
        if not self.samples:
            self.first_audio = stamp
        # Insert silence after missed capture blocks, never compress a long gap.
        missing = round((stamp - self.first_audio) * RATE) - self.samples
        if missing > len(pcm) // 2:
            self.audio.writeframesraw(bytes(missing * 2))
            self.samples += missing
        self.audio.writeframesraw((pcm * 32767).astype("<i2").tobytes())
        self.samples += len(pcm)

    def finish(self, delay, discard=False):
        try:
            while self.worker.is_alive():
                try:
                    self.frames.put(None, timeout=.2)
                    break
                except queue.Full:
                    continue
            self.worker.join()
            self.audio.close()
            if self.failure:
                raise self.failure
            try:
                if self.last:
                    self.encoder.stdin.write(self.last)
                    self.count += 1
            finally:
                self.encoder.stdin.close()
                code = self.encoder.wait(timeout=30)
            if discard or not self.last:
                return None
            if code:
                raise RuntimeError("视频编码失败")
            args = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(self.video)]
            if self.samples:
                offset = round((self.first_audio - self.start + delay) * RATE)
                audio_filter = (f"adelay={offset}S" if offset >= 0
                                else f"atrim=start_sample={-offset},asetpts=PTS-STARTPTS")
                args += ["-i", str(self.wav), "-af", audio_filter + ",apad", "-c:a", "aac"]
            args += ["-t", str(self.count / FPS), "-c:v", "copy", "-movflags", "+faststart"]
            staging = Path(self.tmp.name) / "output.mp4"
            subprocess.run(args + [str(staging)], check=True, capture_output=True,
                           stdin=subprocess.DEVNULL, creationflags=FLAGS)
            staging.rename(self.final)
            return self.final
        finally:
            if self.encoder.poll() is None:
                self.encoder.kill()
                self.encoder.wait()
            self.tmp.cleanup()


def test_card(size, t):
    w, h = size
    frame = np.full((h, w, 3), (41, 30, 22), np.uint8)
    for i in range(48):
        x = int(w * (.14 + i * .015))
        height = int(h * (.06 + .17 * np.sin(i * .26 + t * 3) ** 2))
        cv2.line(frame, (x, h//2 - height), (x, h//2 + height),
                 (215, 225 - i * 2, 75 + 3 * i), max(2, w//145), cv2.LINE_AA)
    cv2.putText(frame, f"BobCam   /   TEST SIGNAL     {t:05.1f} s", (w//7, int(h*.86)),
                cv2.FONT_HERSHEY_SIMPLEX, w/1650, (220, 214, 202), 2, cv2.LINE_AA)
    return frame


def device_params(sd, index, kind, step):
    info = sd.query_devices(index, kind)
    rate = int(info["default_samplerate"])
    channels = min(2, info["max_" + kind + "_channels"])
    return dict(device=index, samplerate=rate, channels=channels, dtype="float32",
                blocksize=round(rate * step))


def resample(data, count):
    if len(data) == count:
        return data
    return resample_poly(data, count, len(data)).astype(np.float32)


class Session(QThread):
    status = Signal(str)
    error = Signal(str)
    saved = Signal(str)
    meter = Signal(float, float)
    stats = Signal(float, str)

    def __init__(self, options):
        super().__init__()
        self.o = options
        cv2.setNumThreads(3)
        self.stop = threading.Event()
        self.preview = self.failure = self.recorder = None
        self.latency = 0

    def run(self):
        try:
            with ExitStack() as stack:
                self.loop(stack)
        except InterruptedError:
            pass
        except Exception as exc:
            self.failure = exc
        if self.recorder:
            self.status.emit("正在封装 MP4")
            try:
                output = self.recorder.finish(self.o.delay / 1000 - self.latency,
                                              discard=False)
                if output:
                    self.saved.emit(str(output))
            except Exception as exc:
                self.failure = exc
        if self.failure:
            self.error.emit(str(self.failure))

    def loop(self, stack):
        o = self.o
        demo = o.camera == -1 and not o.video
        face = voice = virtual = None
        if MAC:
            from .mac_permissions import authorize
            authorize(not demo and not o.video, o.mic not in (None, -1), self.stop)
        if o.portrait:
            self.status.emit("加载人脸模型")
            face = FaceEngine(o.portrait)
        audio = o.mic is not None
        if audio and o.model:
            self.status.emit("正在加载 RVC 音色与共享模型")
            voice = stack.enter_context(voice_engine())
            voice.start(o.model, o.pitch, self.stop)
            self.latency = voice.latency
        if self.stop.is_set():
            return
        if not demo:
            cap = cv2.VideoCapture(o.video) if o.video else cv2.VideoCapture(o.camera, camera_backend(cv2))
            stack.callback(cap.release)
            if not cap.isOpened():
                raise RuntimeError("打不开视频源，请检查文件或设备权限")
            if o.video:
                rate = cap.get(cv2.CAP_PROP_FPS) or FPS
            else:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, o.size[0])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, o.size[1])
                cap.set(cv2.CAP_PROP_FPS, FPS)
        if o.virtual:
            import pyvirtualcam
            virtual = stack.enter_context(pyvirtualcam.Camera(*o.size, fps=FPS,
                                          fmt=pyvirtualcam.PixelFormat.BGR))
        if o.record:
            self.recorder = Recorder(o.size)
        if audio:
            import sounddevice  # noqa: F401 (initialize PortAudio before the capture clock)
        origin = monotonic()
        if audio:
            worker = threading.Thread(target=self.sound_loop, args=(voice, origin))
            worker.start()
            stack.callback(worker.join)
            stack.callback(self.stop.set)
        last, n = origin, 0
        self.status.emit("录制中" if o.record else "预览中")
        index = 0
        while not self.stop.is_set():
            if demo:
                if self.stop.wait(max(0, origin + index / FPS - monotonic())):
                    break
                index += 1
                frame = test_card(o.size, monotonic() - origin)
            else:
                if o.video:
                    if self.stop.wait(max(0, origin + index / rate - monotonic())):
                        break
                    lag = int((monotonic() - origin) * rate) - index
                    for _ in range(max(0, lag)):
                        if not cap.grab():
                            break
                        index += 1
                    index += 1
                ok, frame = cap.read()
                if not ok and o.video and index > 1:
                    break
                if not ok:
                    raise RuntimeError("摄像头已断开")
            stamp = monotonic()
            if frame.shape[1::-1] != o.size:
                w, h = o.size
                scale = max(w / frame.shape[1], h / frame.shape[0])
                frame = cv2.resize(frame, None, fx=scale, fy=scale)
                x, y = (frame.shape[1]-w)//2, (frame.shape[0]-h)//2
                frame = np.ascontiguousarray(frame[y:y+h, x:x+w])
            state = "测试信号" if demo else "原画"
            if face:
                frame, found = face.apply(frame, o.strength/100)
                state = "换脸 · " + face.device if found else "未检测到脸 · 原画"
            if self.recorder:
                self.recorder.push(frame, stamp)
            if virtual:
                virtual.send(frame)
            thumb = cv2.resize(frame, (960, 540))
            self.preview = QImage(thumb.data, 960, 540, thumb.strides[0],
                                  QImage.Format.Format_BGR888).copy()
            n += 1
            if stamp - last >= .5:
                self.stats.emit(n / (stamp - last), state)
                last, n = stamp, 0

    def sound_loop(self, voice, origin):
        try:
            with ExitStack() as stack:
                import sounddevice as sd
                o = self.o
                block = BLOCK if voice else 1920
                step = block / RATE
                mic = speaker = None
                if o.mic != -1:
                    inp = device_params(sd, o.mic, "input", step)
                    pending = queue.Queue(maxsize=6)
                    dropped = threading.Event()

                    def capture(data, frames, timing, status):
                        if self.stop.is_set():
                            return
                        if status.input_overflow:
                            dropped.set()
                        if pending.full():
                            try:
                                pending.get_nowait()
                                dropped.set()
                            except queue.Empty:
                                pass
                        age = timing.currentTime - timing.inputBufferAdcTime
                        stamp = monotonic() - (age if 0 < age < 2 else step)
                        pending.put_nowait((data.copy(), stamp))

                    mic = stack.enter_context(sd.InputStream(callback=capture, **inp))
                if o.monitor is not None:
                    out = device_params(sd, o.monitor, "output", step)
                    speaker = stack.enter_context(sd.OutputStream(**out))
                effect = None
                if not voice or not voice.has_f0:
                    effect = Pitch(RATE)
                    self.latency += effect.latency
                def convert(pcm):
                    if voice:
                        pcm = voice.convert(pcm, o.pitch)
                    if effect:
                        pcm = effect.process(pcm, o.pitch)
                    return np.clip(pcm * 10**(o.gain/20), -1, 1)

                index = 0
                end = None
                while True:
                    if self.stop.is_set() and end is None:
                        end = monotonic()
                        if mic:
                            mic.stop()
                        if not self.recorder:
                            break
                    if mic:
                        if end is not None and pending.empty():
                            break
                        try:
                            data, stamp = pending.get(timeout=.1)
                        except queue.Empty:
                            if end is None and not mic.active:
                                raise RuntimeError("麦克风已断开")
                            continue
                        if dropped.is_set():
                            self.status.emit("音频输入丢块，请降低负载")
                            dropped.clear()
                        pcm = resample(data.mean(axis=1), block)
                    else:
                        stamp = origin + index * step
                        if end is not None and stamp >= end:
                            break
                        if self.stop.wait(max(0, stamp + step - monotonic())) and not self.recorder:
                            break
                        t = (np.arange(block) + index * block) / RATE
                        pcm = (.13*np.sin(2*np.pi*220*t)).astype(np.float32)
                    index += 1
                    peak = float(np.max(np.abs(pcm)))
                    pcm = convert(pcm)
                    self.meter.emit(peak, float(np.max(np.abs(pcm))))
                    if self.recorder:
                        self.recorder.sound(pcm, stamp)
                    if speaker and end is None:
                        output = resample(pcm, out["blocksize"])
                        speaker.write(np.repeat(output[:, None], out["channels"], axis=1))
                # Drain the algorithmic delay without collecting additional live audio.
                if self.recorder and index:
                    remaining = round(self.latency * RATE)
                    while remaining > 0:
                        stamp += step
                        tail = convert(np.zeros(block, np.float32))[:remaining]
                        self.recorder.sound(tail, stamp)
                        remaining -= len(tail)
        except Exception as exc:
            self.failure = exc
            self.stop.set()
