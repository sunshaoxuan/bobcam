"""VCClient native CPU streaming for Intel Macs. No external voice server."""
import ctypes as ct
import os
from pathlib import Path
import subprocess

import numpy as np

from .voice import BLOCK, RATE, HOME


def supported():
    # Test before dlopen, since the engine uses AVX2 throughout.
    features = subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "machdep.cpu.features", "machdep.cpu.leaf7_features"],
        text=True).upper().split()
    flags = {key.split(".")[0] for key in features}
    return {"FMA", "AVX2", "F16C"}.issubset(flags)


class IntelVoice:
    def __enter__(self):
        if not supported():
            raise RuntimeError("Intel 实时变声需要 AVX2、FMA、F16C，可改用普通变调")
        self.stream = None
        lib = self.lib = ct.CDLL(str(HOME / "engine/libvoice.dylib"))
        pcm = np.ctypeslib.ndpointer(dtype=np.float32, ndim=1, flags="C_CONTIGUOUS")
        lib.voice_open.argtypes = [ct.c_char_p] * 3 + [
            ct.c_int, ct.c_int, ct.POINTER(ct.c_int), ct.POINTER(ct.c_double)]
        lib.voice_open.restype = ct.c_void_p
        lib.voice_close.argtypes = [ct.c_void_p]
        lib.voice_close.restype = None
        lib.voice_error.argtypes = []
        lib.voice_error.restype = ct.c_char_p
        lib.voice_process.argtypes = [ct.c_void_p, pcm, pcm, ct.c_int, ct.c_float]
        lib.voice_process.restype = ct.c_int
        return self

    def error(self):
        return RuntimeError((self.lib.voice_error() or b"VCClient RVC error").decode("utf8", "replace"))

    def start(self, path, pitch, stopped):
        if stopped.is_set():
            raise InterruptedError
        files = [Path(path), HOME / "data/shared/hubert_base.pt", HOME / "data/shared/rmvpe.pt"]
        for file in files:
            if not file.is_file():
                raise FileNotFoundError(file)
        f0, latency = ct.c_int(), ct.c_double()
        self.stream = self.lib.voice_open(*(os.fsencode(p) for p in files), RATE, BLOCK,
                                          ct.byref(f0), ct.byref(latency))
        if not self.stream:
            raise self.error()
        self.latency, self.has_f0 = latency.value, bool(f0.value)
        return "cpu"

    def convert(self, pcm, pitch):
        if pcm.shape != (BLOCK,) or not self.stream:
            raise ValueError("无效的 RVC 音频块或会话")
        out = np.empty(BLOCK, np.float32)
        data = np.ascontiguousarray(pcm, np.float32)
        if self.lib.voice_process(self.stream, data, out, BLOCK, pitch if self.has_f0 else 0) != BLOCK:
            raise self.error()
        return out

    def __exit__(self, *exc):
        if self.stream:
            self.lib.voice_close(self.stream)
            self.stream = None
