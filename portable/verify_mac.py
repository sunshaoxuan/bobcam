"""Cross-host structural checks only. Requires macholib. Run Mac self-test separately."""
from pathlib import Path, PurePosixPath
import plistlib
import struct
import sys
import tempfile
import zipfile


BASE = "BobCam.app/Contents/"
RES = BASE + "Resources/"


CORE_MEDIA = "/System/Library/Frameworks/CoreMedia.framework/Versions/A/CoreMedia"


def check_core_media(header, binary, module):
    """Verify the library ordinal for each CoreMedia C import on Intel."""
    libraries = [name for _, _, name in header.walkRelocatables()]
    if CORE_MEDIA not in libraries:
        raise ValueError(f"{module}: no direct CoreMedia framework dependency: {libraries}")
    table = next(info for cmd, info, _ in header.commands if cmd.get_cmd_name() == "LC_SYMTAB")
    imports = {}
    for idx in range(table.nsyms):
        # The x86_64 slice uses little-endian Mach-O nlist_64 entries.
        offset = header.offset + table.symoff + idx * 16
        string, kind, _, desc, _ = struct.unpack_from("<IBBHQ", binary, offset)
        if kind & 0x0e:  # N_TYPE != N_UNDF
            continue
        start = header.offset + table.stroff + string
        name = binary[start:binary.index(b"\0", start)]
        if name.startswith(b"_CM"):
            ordinal = desc >> 8
            if not 1 <= ordinal <= len(libraries) or libraries[ordinal - 1] != CORE_MEDIA:
                raise ValueError(f"{module}: wrong library for {name!r}")
            imports[name] = libraries[ordinal - 1]
    if not imports:
        raise ValueError(f"{module}: missing CoreMedia imports")
    return imports


def validate(package, arch):
    from macholib.MachO import MachO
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
        if arch == "x86_64":
            for module in ("_CoreMedia", "_inlines"):
                z.getinfo(RES + f"packages/CoreMedia/{module}.cpython-311-darwin.so")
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
                if arch == "x86_64" and file.startswith(RES + "packages/CoreMedia/") and file.endswith(".so"):
                    imports = check_core_media(h, stage.read_bytes(), file)
                    print(PurePosixPath(file).name, sorted(imports), CORE_MEDIA)
                if file == BASE + "MacOS/BobCam":
                    assert any(cmd.get_cmd_name() == "LC_RPATH" and value.rstrip(b"\0") == b"/usr/lib/swift"
                               for cmd, _, value in h.commands), file
                for cmd, info, _ in h.commands:
                    if hasattr(info, "minos"):
                        assert info.minos <= (14 << 16), file
                for _, _, dep in h.walkRelocatables():
                    if dep.startswith(("/usr/lib/", "/System/")):
                        continue
                    if not dep.startswith("@") or PurePosixPath(dep).name not in names:
                        issues.add((file, dep))
        assert not issues, sorted(issues)[:10]
        print(arch, meta["CFBundleShortVersionString"], binaries, "Mach-O files,", len(z.namelist()), "ZIP entries")


if __name__ == "__main__":
    validate(sys.argv[1], sys.argv[2])
