"""Build a relocatable, architecture-specific Mac ZIP without running target code."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tmp/mac"
PREFIX = "BobCam.app/Contents/"
RES = PREFIX + "Resources/"
PY_HASH = {
    "arm64": "76b27e15a5be9539b830fc698e2646d001b84a66500eeb5228cee46909d6f2cf",
    "x86_64": "c4c06e1f2ce49eba8159ae43fe3df6a741d93b826a3ba6b114ad34a4e393dac8",
}
VOICE_HASH = "8129300e75302cad24159f7544011894f6cabe5c20ba011038a8fea5a409e92b"


def metadata(version, arch):
    return dict(CFBundleIdentifier="com.github.sunshaoxuan.bobcam", CFBundleExecutable="BobCam",
                CFBundleName="BobCam", CFBundleDisplayName="BobCam", CFBundlePackageType="APPL",
                CFBundleShortVersionString=version, CFBundleVersion=version,
                CFBundleIconFile="BobCam.icns", LSMinimumSystemVersion="14.0",
                LSArchitecturePriority=[arch], NSHighResolutionCapable=True,
                NSCameraUsageDescription="BobCam 使用你选择的摄像头进行本地预览、换脸和录制。",
                NSMicrophoneUsageDescription="BobCam 使用你选择的麦克风进行本地变声、监听和录制。",
                NSCameraUseContinuityCameraDeviceType=True)


def fetch(path, url, digest):
    if not path.exists():
        subprocess.run(["curl", "-fsSL", "--retry", "2", url, "-o", path], check=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch: {path}")


def compile_native(cpu, arch, target):
    zig = WORK / "compiler/ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(WORK / "cache"))

    def compile(tool, *args):
        if sys.platform == "darwin":
            command = ["xcrun", "clang++" if tool == "c++" else "clang",
                       "-arch", arch, "-mmacosx-version-min=14.0"]
            args = ["-dynamiclib" if a == "-shared" else a for a in args]
        else:
            command = [zig, tool, "-target", cpu + "-macos.14.0"]
        subprocess.run([*command, *args], env=env, cwd=ROOT, check=True)

    compile("cc", "-O2", "-Wl,-rpath,/usr/lib/swift", "portable/mac_launcher.c", "-o", target / "BobCam")
    compile("c++", "-std=c++17", "-O2", "-shared", "-I.tmp/mac/stretch",
            "studio/stretch.cpp", "-o", target / "libstretch.dylib")
    if arch == "x86_64":
        rvc = ".tmp/mac/voice-src/src/engines/rvc"
        compile("c++", "-std=c++20", "-O3", "-DNDEBUG", "-mavx2", "-mfma", "-mf16c",
                "-ffp-contract=off", "-shared", "-I" + rvc + "/include", "-I" + rvc + "/src",
                "studio/rvcn.cpp", rvc + "/src/rvcn_c.cpp", rvc + "/src/rvcn_stream.cpp",
                "-o", target / "libvoice.dylib")


def add(z, name, data, executable=False):
    if name in z.NameToInfo or ".." in name.split("/") or name.startswith("/"):
        raise ValueError(name)
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=1)


def sources(z, directory, prefix, packages=False):
    for file in sorted(directory.rglob("*")):
        rel = file.relative_to(directory)
        if file.name == ".lock" or not file.is_file() or set(rel.parts) & {"__pycache__", ".git", "tests", "test", ".github"}:
            continue
        if file.suffix.lower() in {".pyc", ".exe", ".dll", ".pyd", ".whl", ".lib", ".bat"}:
            continue
        if packages and (rel.parts[0] in {"bin", "Scripts"} or
                         rel.as_posix().startswith(("imageio_ffmpeg/binaries/ffmpeg-",
                                                   "PySide6/Qt/plugins/designer/",
                                                   "PySide6/Qt/qml/", "PySide6/Qt/libexec/",
                                                   "PySide6/Qt/plugins/qmltooling/",
                                                   "PySide6/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.dylib",
                                                   "PySide6/Qt/plugins/imageformats/libqpdf.dylib",
                                                   "PySide6/Qt/plugins/sqldrivers/"))):
            continue
        if not packages and file.suffix not in {".py", ".qss", ".txt", ".json", ".cpp"}:
            continue
        add(z, prefix + rel.as_posix(), file.read_bytes(), file.suffix in {".dylib", ".so"})


def build(arch, models=ROOT / "models"):
    arm = arch == "arm64"
    cpu = "aarch64" if arm else "x86_64"
    target = WORK / arch
    target.mkdir(parents=True, exist_ok=True)
    packages = WORK / ("packages" if arm else "intel")
    if sys.platform == "darwin":
        # Fresh wheel tree on each native build. Keep other local builds intact.
        import tempfile
        with tempfile.TemporaryDirectory(dir=target) as scratch:
            return assemble(arch, models, cpu, target, Path(scratch) / "site")
    return assemble(arch, models, cpu, target, packages)


def assemble(arch, models, cpu, target, packages):
    from PIL import Image, ImageDraw
    from studio.version import VERSION
    arm = arch == "arm64"
    if not arm and (packages / "AVFAudio").exists():
        raise RuntimeError("Stale Intel PyObjC files. Use an empty .tmp/mac/intel directory.")
    env = dict(os.environ, MACOSX_DEPLOYMENT_TARGET="14.0")
    subprocess.run(["uv", "pip", "install", "--python-platform", cpu + "-apple-darwin",
                    "--python-version", "3.11", "--only-binary", ":all:", "--target", packages,
                    "-r", ROOT / f"requirements-macos-{arch}.txt"], check=True, env=env)
    python = WORK / ("python.tar.gz" if arm else "python-intel.tar.gz")
    fetch(python, "https://releases.astral.sh/github/python-build-standalone/releases/download/"
          f"20260807/cpython-3.11.15%2B20260807-{cpu}-apple-darwin-install_only_stripped.tar.gz",
          PY_HASH[arch])
    compile_native(cpu, arch, target)
    icon = Image.new("RGBA", (1024, 1024))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((70, 70, 954, 954), 192, fill="#68e5c2")
    for i, h in enumerate([120, 240, 140, 188]):
        x = 302 + i*140
        draw.rounded_rectangle((x-40, 512-h, x+40, 512+h), 40, fill="#10242a")
    icon.save(target / "BobCam.icns")
    output = target / f"BobCam-{VERSION}-macOS-{arch}.zip"
    with zipfile.ZipFile(output.with_suffix(".partial"), "w") as z:
        add(z, PREFIX + "Info.plist", plistlib.dumps(metadata(VERSION, arch)))
        add(z, PREFIX + "MacOS/BobCam", (target / "BobCam").read_bytes(), True)
        add(z, RES + "BobCam.icns", (target / "BobCam.icns").read_bytes())
        with tarfile.open(python) as tar:
            for item in tar:
                if not item.isfile() or not item.name.startswith(("python/lib/", "python/licenses/")):
                    continue
                if "/site-packages/" in item.name or "__pycache__" in item.name:
                    continue
                add(z, RES + item.name, tar.extractfile(item).read(), bool(item.mode & 0o111))
        sources(z, packages, RES + "packages/", packages=True)
        ffmpeg, = (packages / "imageio_ffmpeg/binaries").glob("ffmpeg-macos-*")
        add(z, RES + "ffmpeg", ffmpeg.read_bytes(), True)
        for folder in ("studio", "modules", "locales"):
            sources(z, ROOT / folder, RES + folder + "/")
        for name in ["VERSION", "LICENSE", "docs/macos.md", "docs/licenses.md",
                     "models/buffalo_l/det_10g.onnx", "models/buffalo_l/w600k_r50.onnx",
                     "models/inswapper_128_fp16.onnx", "models/voice/data/shared/hubert_base.pt",
                     "models/voice/data/shared/rmvpe.pt"]:
            file = models / name[7:] if name.startswith("models/") else ROOT / name
            add(z, RES + name, file.read_bytes())
        add(z, RES + "models/libstretch.dylib", (target / "libstretch.dylib").read_bytes(), True)
        engine = RES + "models/voice/engine/"
        if arm:
            fetch(WORK / "voice.zip", "https://github.com/w-okada/voice-changer/releases/download/"
                  "v.3.0.2/vcclient-3.0.2-macos-arm64.zip", VOICE_HASH)
            with zipfile.ZipFile(WORK / "voice.zip") as vc:
                for file in vc.namelist():
                    name = Path(file).name
                    if name in {"vcclient-server", "LICENSE.txt", "THIRD-PARTY-LICENSES.txt"}:
                        add(z, engine + name, vc.read(file), name == "vcclient-server")
            add(z, RES + "models/voice/JVNV_F1.pth", (models / "voice/JVNV_F1.pth").read_bytes())
        else:
            add(z, engine + "libvoice.dylib", (target / "libvoice.dylib").read_bytes(), True)
            add(z, engine + "LICENSE.txt", (WORK / "voice-src/LICENSE").read_bytes())
    output.with_suffix(".partial").replace(output)
    print(output)
    return output


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser()
    parser.add_argument("arch", choices=["arm64", "x86_64"])
    build(parser.parse_args().arch)
