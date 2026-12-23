"""Request only the camera/microphone selected by the user."""
import threading


def authorize(camera, microphone, stopped, notify=None):
    if not (camera or microphone):
        return
    try:
        import AVFoundation as av
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"Mac 媒体组件加载失败，尚未检查权限。\n{exc}") from exc
    device = av.AVCaptureDevice
    for enabled, kind, name in ((camera, av.AVMediaTypeVideo, "摄像头"),
                                (microphone, av.AVMediaTypeAudio, "麦克风")):
        if not enabled:
            continue
        if device.authorizationStatusForMediaType_(kind) == av.AVAuthorizationStatusNotDetermined:
            if notify:
                notify(f"等待{name}授权")
            event = threading.Event()
            device.requestAccessForMediaType_completionHandler_(kind, lambda granted: event.set())
            while not event.wait(.1):
                if stopped.is_set():
                    raise InterruptedError
        status = device.authorizationStatusForMediaType_(kind)
        if status == av.AVAuthorizationStatusNotDetermined:
            raise PermissionError(f"{name}权限尚未确定，请检查系统授权弹窗")
        if status == getattr(av, "AVAuthorizationStatusRestricted", 1):
            raise PermissionError(f"{name}访问受系统策略限制，请检查屏幕使用时间或设备管理设置")
        if status != av.AVAuthorizationStatusAuthorized:
            raise PermissionError(f"请在系统设置的隐私与安全性中允许 BobCam 使用{name}")
