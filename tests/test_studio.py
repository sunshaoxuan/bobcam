"""Studio integration tests. No microphones, webcams or network access."""
import json
import shutil
import struct
import subprocess

import numpy as np
import pytest

from studio.face import ROOT
from studio.media import Recorder, resample
from studio.pitch import Pitch
from studio.voice import BLOCK, RATE, Voice


@pytest.mark.skipif(not (ROOT / "models/stretch.dll").exists(), reason="build stretch first")
@pytest.mark.parametrize("note,target", [(-12, 110), (0, 220), (12, 440)])
def test_pitch(note, target):
    effect = Pitch(RATE)
    src = .2 * np.sin(np.arange(25*BLOCK) * 220 * 2*np.pi/RATE)
    out = np.concatenate([effect.process(block, note) for block in np.split(src, 25)])
    assert out.shape == src.shape
    assert np.isfinite(out).all()
    assert abs(np.argmax(abs(np.fft.rfft(out[-RATE:]))) - target) <= 2


def test_device_rate_conversion():
    src = np.sin(np.arange(3528) * 500 * 2*np.pi/44100).astype("f")
    out = resample(src, 3840)
    assert len(out) == 3840
    assert np.max(abs(resample(out, 3528)[100:-100]-src[100:-100])) < .01


def test_audio_protocol():
    pcm = np.linspace(-.5, .5, BLOCK, dtype="f")
    class MockSocket:
        dropped = 0

        def send(self, msg):
            assert msg == pcm.tobytes()

        def recv(self, timeout):
            return struct.pack("<IIQQ", 0, BLOCK, BLOCK, self.dropped) + pcm.tobytes()

    voice = Voice()
    voice.pitch = 0
    voice.ws = MockSocket()
    assert np.array_equal(voice.convert(pcm, 0), pcm)
    voice.ws.dropped = BLOCK
    with pytest.raises(ValueError):
        voice.convert(pcm, 0)


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="requires ffmpeg")
def test_recording_timing(tmp_path):
    rec = Recorder((320, 180), tmp_path)
    frame = np.zeros((180, 320, 3), np.uint8)
    for i in (0, 2, 3, 9, 17, 29):
        rec.push(frame, 20 + i/30)
    for i in range(12):
        rec.sound(np.ones(BLOCK, dtype="f")*.2, 20+i*BLOCK/RATE)
    out = rec.finish(.1)
    assert out.name.startswith("BobCam_")
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", out])
    video, audio = json.loads(raw)["streams"]
    assert video["codec_name"] == "h264" and int(video["nb_frames"]) == 30
    assert audio["codec_name"] == "aac" and abs(float(audio["duration"]) - 1) < .025
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", out, "-f", "f32le", "-"])
    pcm = np.frombuffer(raw, "<f4")
    assert np.max(abs(pcm[:3500])) < .005 and np.mean(abs(pcm[6000:9000])) > .1
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.skipif(not (ROOT / "models/stretch.dll").exists(), reason="build stretch first")
def test_stopping_drains_microphone_queue(monkeypatch):
    from types import SimpleNamespace
    from time import monotonic
    import sounddevice as sd
    from studio.media import Session, Options

    session = Session(Options(mic=0))
    written = []
    session.recorder = SimpleNamespace(sound=lambda samples, stamp: written.append(samples))

    class FakeMic:
        def __init__(self, callback, **kwargs):
            self.callback = callback

        def __enter__(self):
            for i in range(4):
                self.callback(np.full((1764, 2), .1, np.float32), 1764,
                              SimpleNamespace(currentTime=.16, inputBufferAdcTime=.04*i),
                              SimpleNamespace(input_overflow=False))
            session.stop.set()
            return self

        def stop(self):
            pass

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(sd, "query_devices", lambda *args: {
        "default_samplerate": 44100, "max_input_channels": 2})
    monkeypatch.setattr(sd, "InputStream", FakeMic)
    session.sound_loop(None, monotonic())
    assert session.failure is None
    assert sum(map(len, written)) == 4*1920 + round(session.latency * RATE)
    assert np.max(abs(written[-1])) > .01
