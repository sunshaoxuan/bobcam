import sys
import threading
from types import SimpleNamespace

import pytest
from portable.build_mac import metadata
from studio import platforms, voice, intel_voice
from studio.mac_permissions import authorize


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_bundle_metadata(arch):
    info = metadata("1.1.0", arch)
    assert info["LSArchitecturePriority"] == [arch]
    assert info["CFBundleShortVersionString"] == "1.1.0"
    assert info["CFBundleExecutable"] == "BobCam"
    assert all(info[k] for k in ["NSCameraUsageDescription", "NSMicrophoneUsageDescription"])


@pytest.mark.parametrize("mac", [True, False])
def test_platforms(monkeypatch, mac):
    monkeypatch.setattr(platforms, "MAC", mac)
    cv = SimpleNamespace(CAP_AVFOUNDATION=1200, CAP_DSHOW=700)
    assert platforms.camera_backend(cv) == (1200 if mac else 700)
    assert platforms.providers(["CPUExecutionProvider"]) == ["CPUExecutionProvider"]
    choices = ["DmlExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"]
    assert platforms.providers(choices) == [choices[int(mac)], choices[-1]]
    assert platforms.hardware_encoder()[1] == ("h264_videotoolbox" if mac else "h264_nvenc")
    available = {"backends": [{"name": "metal", "available": True}]}
    assert platforms.voice_backend(available) == ("metal" if mac else "cpu")


def test_voice_selection(monkeypatch):
    monkeypatch.setattr(voice, "MAC_INTEL", True)
    assert isinstance(voice.voice_engine(), intel_voice.IntelVoice)
    monkeypatch.setattr(platforms, "MAC", True)
    with pytest.raises(RuntimeError):
        platforms.voice_backend({"backends": []})
    assert platforms.voice_backend({"backends": [{"name": "cpu", "available": True}]}) == "cpu"


@pytest.mark.parametrize("flags,ok", [("FMA F16C AVX2.0", True), ("FMA F16C", False)])
def test_intel_features(monkeypatch, flags, ok):
    monkeypatch.setattr(intel_voice.subprocess, "check_output", lambda *a, **kw: flags)
    assert intel_voice.supported() is ok


def test_request_selected_device_only(monkeypatch):
    asked = []
    state = {"camera": 0, "mic": 2}

    def request(kind, callback):
        asked.append(kind)
        state[kind] = 3
        callback(True)

    device = SimpleNamespace(authorizationStatusForMediaType_=state.get,
                             requestAccessForMediaType_completionHandler_=request)
    av = SimpleNamespace(AVCaptureDevice=device, AVMediaTypeVideo="camera", AVMediaTypeAudio="mic",
                         AVAuthorizationStatusNotDetermined=0, AVAuthorizationStatusAuthorized=3)
    monkeypatch.setitem(sys.modules, "AVFoundation", av)
    stop = threading.Event()
    authorize(False, False, stop)
    assert not asked
    authorize(True, False, stop)
    assert asked == ["camera"]
    with pytest.raises(PermissionError):
        authorize(False, True, stop)
    assert asked == ["camera"]


@pytest.mark.parametrize("ordinal", [1, 2, 0, 254])
def test_intel_coremedia_symbol_provider(ordinal):
    import struct
    from portable.verify_mac import check_core_media, CORE_MEDIA

    name = b"_CMVideoFormatDescriptionCreateFromH264ParameterSets"
    binary = b"FAT!" + struct.pack("<IBBHQ", 0, 1, 0, ordinal << 8, 0) + name + b"\0"
    cmd = SimpleNamespace(get_cmd_name=lambda: "LC_SYMTAB")
    table = SimpleNamespace(nsyms=1, symoff=0, stroff=16)
    swift = "@rpath/libswiftCoreMedia.dylib"
    header = SimpleNamespace(offset=4, commands=[(cmd, table, None)],
                             walkRelocatables=lambda: [(9, "load_dylib", CORE_MEDIA),
                                                        (10, "load_dylib", swift)])
    if ordinal == 1:
        assert check_core_media(header, binary, "_CoreMedia") == {name: CORE_MEDIA}
    else:
        with pytest.raises(ValueError, match="wrong library"):
            check_core_media(header, binary, "_CoreMedia")
    header.walkRelocatables = lambda: [(9, "load_dylib", swift)]
    with pytest.raises(ValueError, match="no direct"):
        check_core_media(header, binary, "_CoreMedia")
