"""Cross-host structural checks only. Requires macholib. Run Mac self-test separately."""
from pathlib import Path, PurePosixPath
import plistlib
import sys
import tempfile
import zipfile
from macholib.MachO import MachO

BASE = "BobCam.app/Contents/"
RES = BASE + "Resources/"


def validate(package, arch):
    cpu = {"arm64": 16777228, "x86_64": 16777223}[arch]
    with zipfile.ZipFile(package) as z, tempfile.TemporaryDirectory() as tmp:
        meta = plistlib.loads(z.read(BASE + "Info.plist"))
        assert meta["LSArchitecturePriority"] == [arch]
        assert meta["CFBundleShortVersionString"] == z.read(RES + "VERSION").decode().strip()
        assert meta["NSCameraUsageDescription"] and meta["NSMicrophoneUsageDescription"]
        must = [BASE + "MacOS/BobCam", RES + "ffmpeg", RES + "models/libstretch.dylib",
                RES + "models/voice/engine/" + ("vcclient-server" if arch == "arm64" else "libvoice.dylib")]
        for file in must:
            assert (z.getinfo(file).external_attr >> 16) & 0o111, file
        assert (RES + "models/voice/JVNV_F1.pth" in z.namelist()) == (arch == "arm64")
        for name in ["python/lib/libpython3.11.dylib", "python/lib/python3.11/encodings/__init__.py",
                     "packages/PySide6/Qt/plugins/platforms/libqcocoa.dylib",
                     "packages/AVFoundation/__init__.py", "packages/_sounddevice_data/portaudio-binaries/libportaudio.dylib",
                     "packages/onnxruntime/capi/onnxruntime_pybind11_state.so",
                     "models/voice/data/shared/hubert_base.pt", "models/voice/data/shared/rmvpe.pt",
                     "models/buffalo_l/det_10g.onnx", "models/buffalo_l/w600k_r50.onnx",
                     "models/inswapper_128_fp16.onnx", "studio/portable.py"]:
            assert z.getinfo(RES + name).file_size, name
        stage = Path(tmp) / "mach"
        binaries = 0
        names = {PurePosixPath(n).name for n in z.namelist()}
        issues = set()
        for file in z.namelist():
            assert file.startswith(BASE) and ".." not in PurePosixPath(file).parts
            with z.open(file) as f:
                magic = f.read(4)
                if magic not in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
                    while f.read(1024*1024):
                        pass
                    continue
                stage.write_bytes(magic + f.read())
            headers = [h for h in MachO(str(stage)).headers if h.header.cputype == cpu]
            assert headers, file
            binaries += 1
            for h in headers:
                if file == BASE + "MacOS/BobCam":
                    assert any(cmd.get_cmd_name() == "LC_RPATH" and value.rstrip(b"\0") == b"/usr/lib/swift"
                               for cmd, _, value in h.commands), file
                for cmd, info, _ in h.commands:
                    if hasattr(info, "minos"):
                        assert info.minos <= (14 << 16), file
                for _, _, dep in h.walkRelocatables():
                    if dep.startswith(("/usr/lib/", "/System/")):
                        continue
                    if dep == "@rpath/libswiftCoreMedia.dylib":
                        continue  # System Swift overlay, resolved by the launcher rpath.
                    if not dep.startswith("@") or PurePosixPath(dep).name not in names:
                        issues.add((file, dep))
        assert not issues, sorted(issues)[:10]
        print(arch, meta["CFBundleShortVersionString"], binaries, "Mach-O files,", len(z.namelist()), "ZIP entries")


if __name__ == "__main__":
    validate(sys.argv[1], sys.argv[2])
