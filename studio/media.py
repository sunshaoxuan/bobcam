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
from .platforms import MAC, RECORDINGS, FLAGS, hardware_encoder
from .routes import Route, Microphone, VideoInput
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
        if missing < -round(.008 * RATE):
            pcm = pcm[-missing:]
        if missing > round(.008 * RATE):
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
    rejected = Signal(str, object, object, str)
    saved = Signal(str)
    meter = Signal(float, float)
    stats = Signal(float, str)

    def __init__(self, options):
        super().__init__()
        self.o = options
        self.change_lock = threading.Lock()
        self.desired = dict(source=options.video or options.camera, mic=options.mic,
                            monitor=options.monitor, model=options.model, portrait=options.portrait,
                            virtual=options.virtual, size=options.size)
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
                output = self.recorder.finish(0)
                if output:
                    self.saved.emit(str(output))
            except Exception as exc:
                self.failure = exc
        if self.failure:
            self.error.emit(str(self.failure))

    def choose(self, name, value):
        with self.change_lock:
            self.desired[name] = value

    def reject(self, name, requested, previous, error):
        with self.change_lock:
            if self.desired[name] != requested:
                return
            self.desired[name] = previous
        self.rejected.emit(name, requested, previous, str(error))

    def permission(self, camera, mic):
        if MAC and (camera or mic):
            from .mac_permissions import authorize
            try:
                authorize(camera, mic, self.stop, self.status.emit)
            finally:
                self.status.emit("录制中" if self.o.record else "预览中")

    def loop(self, stack):
        o = self.o

        def video(source, resources):
            if source == -1:
                return None
            self.permission(isinstance(source, int), False)
            return VideoInput(source, self.desired["size"], FPS, resources)

        def output(enabled, resources):
            if enabled:
                import pyvirtualcam
                size = self.desired["size"]
                device = resources.enter_context(pyvirtualcam.Camera(*size, fps=FPS,
                                                   fmt=pyvirtualcam.PixelFormat.BGR))
                return device, size

        def portrait(path, resources):
            return FaceEngine(path) if path else None

        if o.portrait:
            self.status.emit("加载人脸模型")
        face = Route(stack, self, "portrait", o.portrait, portrait, background=True)
        source = Route(stack, self, "source", o.video or o.camera, video)
        virtual = Route(stack, self, "virtual", o.virtual, output)
        if self.stop.is_set():
            return
        initial_voice = None
        if o.model and o.mic is not None:
            self.status.emit("正在加载 RVC 音色与共享模型")
            initial_voice = voice_engine()
            with ExitStack() as preparation:
                preparation.enter_context(initial_voice)
                initial_voice.start(o.model, o.pitch, self.stop)
                # Transfer lifetime to the audio route after startup.
                voice_resources = preparation.pop_all()
                stack.callback(voice_resources.close)
                initial_voice = (initial_voice, voice_resources)
        if self.stop.is_set():
            return
        if o.record:
            self.recorder = Recorder(o.size)
        origin = monotonic()
        worker = threading.Thread(target=self.sound_loop, args=(initial_voice, origin))
        worker.start()
        stack.callback(worker.join)
        stack.callback(self.stop.set)
        last, n = origin, 0
        self.status.emit("录制中" if o.record else "预览中")
        index = 0
        while not self.stop.is_set():
            if source.poll():
                origin, index = monotonic(), 0
            face.poll()
            virtual.poll()
            size = o.size if o.record else self.desired["size"]
            video_in = source.value
            if video_in is None:
                if self.stop.wait(max(0, origin + index / FPS - monotonic())):
                    break
                index += 1
                frame = test_card(size, monotonic() - origin)
            else:
                if video_in.file:
                    wait = origin + index / video_in.rate - monotonic()
                    if wait > 0:
                        self.stop.wait(min(wait, .04))
                        continue
                frame, index = video_in.read(monotonic() - origin, index)
                if frame is None:
                    break
            stamp = monotonic()
            if frame.shape[1::-1] != size:
                w, h = size
                scale = max(w / frame.shape[1], h / frame.shape[0])
                frame = cv2.resize(frame, None, fx=scale, fy=scale)
                x, y = (frame.shape[1]-w)//2, (frame.shape[0]-h)//2
                frame = np.ascontiguousarray(frame[y:y+h, x:x+w])
            state = "测试信号" if video_in is None else "原画"
            if face.value and video_in is not None:
                frame, found = face.value.apply(frame, o.strength/100)
                state = "换脸 · " + face.value.device if found else "未检测到脸 · 原画"
            if self.recorder:
                self.recorder.push(frame, stamp)
            if virtual.value:
                device, negotiated = virtual.value
                device.send(frame if negotiated == size else cv2.resize(frame, negotiated))
            thumb = cv2.resize(frame, (960, 540))
            self.preview = QImage(thumb.data, 960, 540, thumb.strides[0],
                                  QImage.Format.Format_BGR888).copy()
            n += 1
            if stamp - last >= .5:
                self.stats.emit(n / (stamp - last), state)
                last, n = stamp, 0

    def sound_loop(self, initial_voice, origin):
        try:
            with ExitStack() as stack:
                self.audio(stack, initial_voice, origin)
        except InterruptedError:
            pass
        except Exception as exc:
            self.failure = exc
            self.stop.set()

    def audio(self, stack, initial_voice, origin):
        o = self.o
        chunk = 1920
        step = chunk / RATE

        def microphone(index, resources):
            if index in (None, -1):
                return None
            self.permission(False, True)
            import sounddevice as sd
            return Microphone(sd, device_params(sd, index, "input", step), resources, self.stop)

        def monitor(index, resources):
            if index is not None:
                import sounddevice as sd
                params = device_params(sd, index, "output", step)
                return resources.enter_context(sd.OutputStream(**params)), params

        def tone(path, resources):
            if not path:
                return None
            nonlocal initial_voice
            if initial_voice is not None and path == o.model:
                voice, owner = initial_voice
                initial_voice = None
                resources.callback(owner.close)
                return voice
            engine = resources.enter_context(voice_engine())
            engine.start(path, o.pitch, self.stop)
            return engine

        mic = Route(stack, self, "mic", o.mic, microphone)
        speaker = Route(stack, self, "monitor", o.monitor, monitor)
        model = Route(stack, self, "model", o.model, tone, background=True)
        if o.mic == -1:
            origin = monotonic()
        effect = None
        index = 0
        end = None
        parts = []
        stamp = origin
        used = False

        def convert(pcm):
            voice = model.value
            if voice:
                pcm = voice.convert(pcm, o.pitch)
            if effect:
                pcm = effect.process(pcm, o.pitch)
            return np.clip(pcm * 10**(o.gain/20), -1, 1)

        def save(pcm, when):
            if self.recorder:
                self.recorder.sound(pcm, when + o.delay / 1000 - self.latency)

        def drain():
            if not self.recorder or not used:
                return
            remaining = round(self.latency * RATE)
            when = stamp + block / RATE
            while remaining > 0:
                tail = convert(np.zeros(block, np.float32))[:remaining]
                save(tail, when)
                when += len(tail) / RATE
                remaining -= len(tail)

        reset = True
        while True:
            if self.stop.is_set() and end is None:
                end = monotonic()
                if mic.value:
                    mic.value.stream.stop()
                if not self.recorder:
                    break
            if end is None:
                if mic.poll():
                    # Do not pass audio from the old device into a new connection.
                    parts.clear()
                    origin, index = monotonic(), 0
                    self.meter.emit(0, 0)
                    reset = True
                speaker.poll()
                if not parts and model.poll():
                    reset = True
            if reset:
                voice = model.value
                block = BLOCK if voice else chunk
                effect = None if voice and voice.has_f0 else Pitch(RATE)
                self.latency = (voice.latency if voice else 0) + (effect.latency if effect else 0)
                used = reset = False
            if mic.key is None:
                if end is not None:
                    break
                self.stop.wait(.025)
                continue
            if mic.value:
                inp = mic.value
                if end is not None and inp.pending.empty():
                    break
                try:
                    data, when = inp.pending.get(timeout=.08)
                except queue.Empty:
                    if end is None and not inp.stream.active:
                        raise RuntimeError("麦克风已断开")
                    continue
                if inp.dropped.is_set():
                    self.status.emit("音频输入丢块，请降低负载")
                    inp.dropped.clear()
                data = resample(data.mean(axis=1), chunk)
            else:
                when = origin + index * step
                if end is not None and when >= end:
                    break
                if self.stop.wait(max(0, when + step - monotonic())) and not self.recorder:
                    break
                t = (np.arange(chunk) + index * chunk) / RATE
                data = (.13*np.sin(2*np.pi*220*t)).astype(np.float32)
            index += 1
            if not parts:
                start = when
            parts.append(data)
            if len(parts) * chunk < block:
                continue
            stamp = start
            pcm = np.concatenate(parts)
            parts.clear()
            peak = float(np.max(np.abs(pcm)))
            pcm = convert(pcm)
            used = True
            self.meter.emit(peak, float(np.max(np.abs(pcm))))
            save(pcm, stamp)
            if speaker.value and end is None:
                stream, params = speaker.value
                output = resample(pcm, params["blocksize"] * (block // chunk))
                stream.write(np.repeat(output[:, None], params["channels"], axis=1))
        if self.recorder and parts:
            stamp = start
            tail = np.concatenate(parts)
            save(convert(np.pad(tail, (0, block - len(tail)))), stamp)
            used = True
        drain()
