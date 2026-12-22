"""OS-dependent capture, acceleration and persistent paths."""
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MAC = sys.platform == "darwin"
MAC_INTEL = MAC and platform.machine() == "x86_64"
USER = Path.home() / "Library/Application Support/BobCam" if MAC else ROOT
RECORDINGS = Path.home() / "Movies/BobCam" if MAC else ROOT / "recordings"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STRETCH = ROOT / "models" / ("libstretch.dylib" if MAC else "stretch.dll")


def camera_backend(cv):
    return cv.CAP_AVFOUNDATION if MAC else cv.CAP_DSHOW


def providers(available):
    preferred = "CoreMLExecutionProvider" if MAC else "DmlExecutionProvider"
    return [p for p in (preferred, "CPUExecutionProvider") if p in available]


def voice_backend(info):
    if not MAC:
        return "cpu"
    for name in ("metal", "cpu"):
        if any(b["name"] == name and b["available"] for b in info["backends"]):
            return name
    raise RuntimeError("当前 Mac 没有可用的 VCClient 推理后端")


def hardware_encoder():
    if MAC:
        return ["-c:v", "h264_videotoolbox", "-b:v", "8M"]
    return ["-c:v", "h264_nvenc", "-preset", "p2", "-cq", "20", "-b:v", "0"]
