"""Build the local Windows x64 distribution using the validated studio venv."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp/portable"
OUT = TMP / "BobCam"
APP = OUT / "app"
SITE = Path(sys.prefix) / "Lib/site-packages"
PY = Path(sys.base_prefix)
ZIG = TMP / "compiler/ziglang/zig.exe"


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "*.pdb", "test", "tests", "*.whl", "site-packages",
            "_virtualenv*", "*.pth", "*.lib", "*.exp", ".git", "idlelib", "tkinter",
            "ensurepip", "turtledemo", "venv", "_pytest", "pytest"))
    else:
        shutil.copy2(src, dst)


def launcher():
    icon = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((4, 4, 252, 252), 65, fill="#68e5c2")
    for i, h in enumerate([31, 68, 39, 51]):
        x = 70 + i*39
        draw.rounded_rectangle((x-11, 128-h, x+11, 128+h), 11, fill="#10242a")
    icon.save(TMP / "studio.ico", sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256)])
    from studio.version import VERSION
    resource = (ROOT / "portable/BobCam.rc").read_text(encoding="ascii")
    quad = VERSION + ".0"
    result = resource.replace("@VERSION_COMMAS@", quad.replace(".", ",")).replace("@VERSION_DOTS@", quad)
    (TMP / "studio.rc").write_text(result, encoding="ascii")
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(TMP / "zigcache"))
    subprocess.run([ZIG, "rc", "/fo", "studio.res", "studio.rc"], cwd=TMP, check=True, env=env)
    subprocess.run([ZIG, "cc", "-Oz", "-s", "-municode", "-Wl,--subsystem,windows", ROOT / "portable/launcher.c",
                    "studio.res", "-luser32", "-o", OUT / "BobCam.exe"], cwd=TMP, check=True, env=env)


def build():
    assert sys.version_info[:2] == (3, 11) and Path(sys.prefix) == ROOT / ".venv"
    APP.mkdir(parents=True)
    launcher()
    for name in ("Lib", "DLLs", "python311.dll", "python3.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        copy(PY / name, APP / name)
    copy(SITE, APP / "packages")
    for dll in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll"):
        copy(SITE / "PySide6" / dll, APP / dll)
    (APP / "python311._pth").write_text(".\nLib\nDLLs\npackages\n", encoding="ascii")
    ffmpeg = Path(shutil.which("ffmpeg")).resolve()
    copy(ffmpeg, APP / "ffmpeg.exe")
    copy(ffmpeg.parents[1] / "LICENSE", APP / "FFmpeg-LICENSE.txt")
    for name in ("VERSION", "studio", "modules", "locales", "models/stretch.dll", "models/buffalo_l/det_10g.onnx",
                 "models/buffalo_l/w600k_r50.onnx", "models/inswapper_128_fp16.onnx",
                 "models/voice/engine", "models/voice/JVNV_F1.pth",
                 "models/voice/data/shared/hubert_base.pt", "models/voice/data/shared/rmvpe.pt"):
        copy(ROOT / name, APP / name)
    for name in ("BobCam_zh.md", "LICENSE"):
        copy(ROOT / name, OUT / name)
    copy(ROOT / "portable/使用说明.txt", OUT / "使用说明.txt")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    build()
