"""Fixed-size streaming adapter to Signalsmith Stretch."""
import ctypes as ct
from pathlib import Path
import weakref

import numpy as np


class Pitch:
    def __init__(self, rate):
        lib = ct.CDLL(str(Path(__file__).resolve().parents[1] / "models/stretch.dll"))
        pcm = np.ctypeslib.ndpointer(dtype=np.float32, ndim=1, flags="C_CONTIGUOUS")
        lib.pitch_create.argtypes = [ct.c_int]
        lib.pitch_create.restype = ct.c_void_p
        lib.pitch_free.argtypes = lib.pitch_delay.argtypes = [ct.c_void_p]
        lib.pitch_free.restype = None
        lib.pitch_delay.restype = ct.c_int
        lib.pitch_run.argtypes = [ct.c_void_p, pcm, pcm, ct.c_int, ct.c_float]
        lib.pitch_run.restype = None
        self.obj = lib.pitch_create(rate)
        self.lib = lib
        self.latency = lib.pitch_delay(self.obj) / rate
        weakref.finalize(self, lib.pitch_free, self.obj)

    def process(self, data, semitones):
        data = np.ascontiguousarray(data, dtype=np.float32)
        result = np.empty_like(data)
        self.lib.pitch_run(self.obj, data, result, len(data), semitones)
        return result
