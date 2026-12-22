"""Install after shutdown. This module also runs in an isolated Windows helper."""
import os
from pathlib import Path
import shutil
import time
import traceback


def install(root, stage, mac):
    names = ["BobCam.app"] if mac else ["app", "BobCam.exe"]
    backup = stage / "previous"
    backup.mkdir()
    incoming = stage / "incoming"
    if not mac:
        # Keep imported voices and settings. Shared weights belong to the release.
        data = Path("app/models/voice/data")
        for name in ("models", "settings.json"):
            src = root / data / name
            if src.exists():
                target = incoming / data / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, target)
                else:
                    shutil.copy2(src, target)
        names += [p.name for p in incoming.iterdir() if p.is_file() and p.suffix in (".md", ".txt")]
    moves = []
    try:
        for name in names:
            old = root / name
            new = incoming / name
            if old.exists():
                old.rename(backup / name)
                moves.append((backup / name, old))
            new.rename(old)
            moves.append((old, new))
    except Exception:
        for source, dest in reversed(moves):
            source.rename(dest)
        raise
    (stage / "installed").touch()


def run_windows():
    import ctypes
    # <root>/.bobcam-<random>/helper/app/studio/portable.py
    stage = Path(__file__).resolve().parents[3]
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        pid = int((stage / "pid").read_text())
        handle = kernel.OpenProcess(0x100000, False, pid)
        if handle:
            handle = ctypes.c_void_p(handle)
            try:
                if kernel.WaitForSingleObject(handle, 120000) != 0:
                    raise TimeoutError("BobCam still running")
            finally:
                kernel.CloseHandle(handle)
        elif ctypes.get_last_error() != 87:  # already exited
            raise ctypes.WinError(ctypes.get_last_error())
        for attempt in range(30):
            try:
                install(stage.parent, stage, False)
                return
            except PermissionError:
                (stage / "previous").rmdir()
                if attempt == 29:
                    raise
                time.sleep(.5)
    except Exception:
        (stage / "error.log").write_text(traceback.format_exc(), encoding="utf8")
        raise


def launch_helper(root, stage):
    import subprocess
    helper = stage / "helper"
    lib = helper / "app"
    (lib / "studio").mkdir(parents=True)
    shutil.copy2(root / "BobCam.exe", helper)
    for name in ("python311.dll", "python311._pth", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(root / "app" / name, lib)
    shutil.copytree(root / "app/Lib", lib / "Lib")
    shutil.copytree(root / "app/DLLs", lib / "DLLs")
    shutil.copy2(__file__, lib / "studio/portable.py")
    (stage / "pid").write_text(str(os.getpid()))
    subprocess.Popen([helper / "BobCam.exe"], cwd=helper, creationflags=subprocess.CREATE_NO_WINDOW)


if __name__ == "__main__":
    run_windows()
