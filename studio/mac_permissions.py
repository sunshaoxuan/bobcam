"""Request only the camera/microphone selected by the user."""
import threading


def authorize(camera, microphone, stopped):
    if not (camera or microphone):
        return
    import AVFoundation as av
    device = av.AVCaptureDevice
    for enabled, kind, name in ((camera, av.AVMediaTypeVideo, "摄像头"),
                                (microphone, av.AVMediaTypeAudio, "麦克风")):
        if not enabled:
            continue
        if device.authorizationStatusForMediaType_(kind) == av.AVAuthorizationStatusNotDetermined:
            event = threading.Event()
            device.requestAccessForMediaType_completionHandler_(kind, lambda granted: event.set())
            while not event.wait(.1):
                if stopped.is_set():
                    raise InterruptedError
        if device.authorizationStatusForMediaType_(kind) != av.AVAuthorizationStatusAuthorized:
            raise PermissionError(f"请在系统设置的隐私与安全性中允许 BobCam 使用{name}")
