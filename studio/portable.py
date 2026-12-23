"""Private entry point of the portable desktop builds."""
import os
from pathlib import Path
import sys
import traceback

from .platforms import ROOT as APP, MAC, MAC_INTEL, USER

BASE = USER if MAC else APP.parent


def verify(app, window):
    """Exercise packaged engines without opening capture devices."""
    import json
    import shutil
    import tempfile
    import threading
    import time

    import cv2
    import insightface
    import numpy as np
    import pyvirtualcam  # noqa: F401
    import sounddevice  # noqa: F401
    from .face import FaceEngine
    from .media import Recorder, Pitch, RATE
    from .voice import voice_engine, HOME, BLOCK

    assert Path(shutil.which("ffmpeg")).resolve() == APP / ("ffmpeg" if MAC else "ffmpeg.exe")
    assert all(Path(p).resolve().is_relative_to(APP) for p in sys.path), sys.path
    if MAC:
        # Studio.devices reports enumeration errors in the UI and leaves the
        # test input available. Fail self-test on loader errors even in that case.
        import AVFoundation as av
        from cv2_enumerate_cameras import enumerate_cameras
        assert av.AVCaptureDevice and av.AVMediaTypeAudio and av.AVMediaTypeVideo
        camera_count = len(list(enumerate_cameras(cv2.CAP_AVFOUNDATION)))
    assert window.camera.currentData() == -1 and window.mic.currentData() == -1
    window.play.click()
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and window.job:
        app.processEvents()
        if window.preview.image and window.bars[1].value() > 0:
            break
        time.sleep(.02)
    assert window.preview.image and window.bars[1].value() > 0, window.note.text()
    window.grab().save(str(BASE / "preview.png"))
    window.play.click()
    while window.job and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.02)
    assert window.job is None
    pic = Path(insightface.__file__).parent / "data/images/t1.jpg"
    engine = FaceEngine(pic)
    image = cv2.imdecode(np.fromfile(pic, np.uint8), cv2.IMREAD_COLOR)
    result, found = engine.apply(image.copy())
    assert found and np.any(image != result)
    effect = Pitch(RATE)
    outputs = []
    from contextlib import nullcontext
    model = USER / "verify.pth" if MAC_INTEL else HOME / "JVNV_F1.pth"
    backend = "not tested: no user model"
    with (voice_engine() if model.is_file() else nullcontext()) as v:
        if v:
            backend = v.start(model, 0, threading.Event())
        for i in range(12):
            x = (.2*np.sin(2*np.pi*220*(np.arange(BLOCK) + i*BLOCK)/RATE)).astype("f")
            pcm = effect.process(x, 2)
            outputs.append(v.convert(pcm, 1) if v else pcm)
    assert max(abs(outputs[-1])) > .0001
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        recorder = Recorder((640, 360), tmp)
        for i, data in enumerate(outputs):
            recorder.push(np.full((360,640,3), i*15, np.uint8), i*BLOCK/RATE)
            recorder.sound(data, i*BLOCK/RATE)
        path = recorder.finish(0)
        target = BASE / "check.mp4"
        if target.exists():
            raise FileExistsError(target)
        path.rename(target)
    report = dict(version=app.applicationVersion(), video=engine.device, rvc=backend, peak=float(max(abs(outputs[-1]))),
                  paths=sys.path, frames=recorder.count)
    if MAC:
        report["camera_count"] = camera_count
    (BASE / "check.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf8")
    window.close()


def main():
    if MAC:
        os.environ["PATH"] = os.pathsep.join([str(APP), "/usr/bin", "/bin", "/usr/sbin"])
    else:
        windows = Path(os.environ["SystemRoot"])
        os.environ["PATH"] = os.pathsep.join(map(str, (APP, windows / "System32", windows)))
    for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_PLATFORM"):
        os.environ.pop(key, None)
    if MAC:
        os.environ["QT_PLUGIN_PATH"] = str(APP / "packages/PySide6/Qt/plugins")
    os.environ["OMP_NUM_THREADS"] = "4"
    from . import media
    if not MAC:
        media.OUTPUT = BASE / "recordings"
    from .app import QApplication, Studio
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Studio()
    window.show()
    if "--verify" in sys.argv:
        verify(app, window)
        return 0
    from .updates import Updater
    updater = Updater()
    updater.start()
    result = app.exec()
    if result == 0:
        updater.finish()
    return result


if __name__ == "__main__":
    if MAC and "--verify" in sys.argv:
        import tempfile
        USER.mkdir(parents=True, exist_ok=True)
        BASE = Path(tempfile.mkdtemp(prefix="verify-", dir=USER))
    BASE.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = (BASE / "BobCam.log").open("w", encoding="utf8", buffering=1)
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
