"""VCClient 3.0 local streaming adapter. Never opens a hardware device."""
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import time

import numpy as np
import requests
from websockets.sync.client import connect

from .platforms import ROOT, USER, FLAGS, MAC, MAC_INTEL, voice_backend

HOME = ROOT / "models/voice"
RATE = 48000
BLOCK = 7680


class Voice:
    def __init__(self):
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.headers["Authorization"] = "Bearer " + secrets.token_hex(24)
        self.ws = self.server = None

    def call(self, path, method="GET", **kwargs):
        response = self.http.request(method, f"http://{self.host}/api/v1/{path}",
                                     timeout=(2, 55), **kwargs)
        result = response.json()
        if not response.ok:
            raise RuntimeError(result["error"]["message"])
        return result

    def __enter__(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        self.host = "127.0.0.1:" + port
        program = HOME / ("engine/vcclient-server" if MAC else "engine/vcclient-server.exe")
        data = USER / "voice" if MAC else HOME / "data"
        extra = []
        if MAC:
            data.mkdir(parents=True, exist_ok=True)
            extra = ["--hubert", HOME / "data/shared/hubert_base.pt",
                     "--rmvpe", HOME / "data/shared/rmvpe.pt"]
        self.server = subprocess.Popen(
            [program, *extra, "--listen", "127.0.0.1",
             "--port", port, "--data-dir", data,
             "--token", self.http.headers["Authorization"].split()[1]],
            creationflags=FLAGS)
        try:
            for _ in range(80):
                if self.server.poll() is not None:
                    raise RuntimeError("VCClient 启动失败")
                try:
                    self.info = self.call("info")
                    return self
                except requests.ConnectionError:
                    time.sleep(.1)
            raise TimeoutError("VCClient 未响应")
        except Exception:
            self.close()
            raise

    def close(self):
        try:
            if self.ws:
                self.ws.close()
        finally:
            self.http.close()
            if self.server and self.server.poll() is None:
                self.server.terminate()
                self.server.wait(timeout=5)

    def __exit__(self, *exc):
        self.close()

    def start(self, path, pitch, stopped):
        path = Path(path)
        with path.open("rb") as f:
            key = hashlib.file_digest(f, "sha256").hexdigest()
        model = next((m for m in self.call("models")["models"] if m["name"] == key), None)
        if not model:
            with path.open("rb") as f:
                model = self.call("models/upload?name=" + key, "POST", data=f,
                                  headers={"Content-Type": "application/octet-stream"})["model"]
        self.call(f"models/{model['id']}/select", "POST")
        self.call("route", "PUT", json={"input": "ws", "output": "ws"})
        backend = voice_backend(self.info)
        self.has_f0 = model["has_f0"]
        self.pitch = pitch
        self.call("settings", "PATCH", json={"backend": backend, "pitch_shift": pitch,
                                             "context_sec": 0.12, "chunk_sec": BLOCK / RATE})
        for _ in range(600):
            status = self.call("shared-models")["shared_models"]["status"]
            files = [status["hubert"]] + ([status["rmvpe"]] if self.has_f0 else [])
            if any(f["state"] == "error" for f in files):
                raise RuntimeError(str(files))
            if all(f["state"] == "ready" for f in files):
                break
            if stopped.wait(.5):
                raise InterruptedError
        else:
            raise TimeoutError("请检查 HuBERT 和 RMVPE 下载")
        result = self.call("start?wait_ms=45000", "POST")["status"]
        if result["state"] != "running":
            raise RuntimeError(result["last_error"] or "RVC 加载超时")
        self.latency = result["engine"]["latency_sec"]
        self.ws = connect(f"ws://{self.host}/ws/audio", proxy=None, close_timeout=1,
                          additional_headers={"Authorization": self.http.headers["Authorization"]})
        self.ws.send(json.dumps(dict(type="hello", sample_rate=RATE, channels=1, format="f32")))
        ready = json.loads(self.ws.recv(timeout=5))
        if ready["type"] != "ready":
            raise RuntimeError(str(ready))
        return backend

    def convert(self, pcm, pitch):
        if self.pitch != pitch and self.has_f0:
            self.call("settings", "PATCH", json={"pitch_shift": pitch})
            self.pitch = pitch
        self.ws.send(pcm.astype("<f4", copy=False).tobytes())
        msg = self.ws.recv(timeout=3)
        if isinstance(msg, str):
            raise RuntimeError(msg)
        _, n, _, dropped = struct.unpack_from("<IIQQ", msg)
        if dropped or n != BLOCK or len(msg) != 24 + n * 4:
            raise ValueError("RVC 音频块丢失或长度错误")
        return np.frombuffer(msg, "<f4", offset=24).copy()


def voice_engine():
    if MAC_INTEL:
        from .intel_voice import IntelVoice
        return IntelVoice()
    return Voice()
