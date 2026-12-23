# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["pillow", "macholib==1.16.4"]
# ///
"""Run with uv run portable/macos.py on the target Mac."""
import argparse
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portable.build_mac import ROOT, WORK, build
from portable.verify_mac import validate
from studio.version import VERSION

IDENT = "com.github.sunshaoxuan.bobcam"
DEPS = (
    ("stretch", "Signalsmith-Audio/signalsmith-stretch", "88061fd4eda56a2353c5d65c74aa3f4ccf76f9da"),
    ("stretch/signalsmith-linear", "Signalsmith-Audio/linear", "7bb1c8f36794d6980080ce817c91f8da8fe56a66"),
    ("voice-src", "w-okada/voice-changer", "ee3b8796e049c75ad103cf1e02cbfef99710f723"),
)


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def checkout(folder, repo, revision):
    path = WORK / folder
    if not path.exists():
        run("git", "init", path)
        run("git", "-C", path, "fetch", "--depth=1", f"https://github.com/{repo}.git", revision)
        run("git", "-C", path, "checkout", "--detach", revision)
    if subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip() != revision:
        raise RuntimeError(f"Expected {revision} at {path}")
    run("git", "-C", path, "diff", "--exit-code", "--quiet", "HEAD")


def model_root(arch, override=None):
    candidates = [override] if override else [
        ROOT / "models",
        *(p / "BobCam.app/Contents/Resources/models" for p in
          (Path.home() / "Applications", Path("/Applications")))]
    files = ["buffalo_l/det_10g.onnx", "buffalo_l/w600k_r50.onnx", "inswapper_128_fp16.onnx",
             "voice/data/shared/hubert_base.pt", "voice/data/shared/rmvpe.pt"]
    if arch == "arm64":
        files.append("voice/JVNV_F1.pth")
    for directory in candidates:
        if all((directory / f).is_file() for f in files):
            print("Model directory:", directory)
            return directory
    raise FileNotFoundError("Specify --models with a complete authorized model directory: " + ", ".join(files))


def restore_frameworks(app):
    # Wheel archives flatten Qt's versioned framework links. Recreate only
    # known framework links inside the fresh, private staging directory.
    for framework in app.rglob("*.framework"):
        version = framework / "Versions/A"
        if not (version / framework.stem).is_file():
            raise ValueError(framework)
        for path, target in [(framework / "Versions/Current", "A"),
                             (framework / framework.stem, "Versions/Current/" + framework.stem),
                             (framework / "Resources", "Versions/Current/Resources")]:
            if path.is_dir() and not path.is_symlink():
                if path.name != "Resources" or not (version / "Resources").is_dir():
                    raise ValueError(path)
                for item in path.rglob("*"):
                    if item.is_file():
                        other = version / "Resources" / item.relative_to(path)
                        if not other.exists() or item.read_bytes() != other.read_bytes():
                            raise ValueError(f"Conflicting framework metadata: {item}")
                shutil.rmtree(path)
            path.symlink_to(target)


def sign_app(app, identity, scratch):
    ent = scratch / "permissions.plist"
    ent.write_bytes(plistlib.dumps({"com.apple.security.device.camera": True,
                                    "com.apple.security.device.audio-input": True}))
    command = ["codesign", "--force", "--sign", identity, "--options", "runtime", "--timestamp"]
    resources = app / "Contents/Resources"
    for path in sorted(resources.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as f:
            magic = f.read(4)
        if magic not in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
            continue
        if path.parent.parent.name == "Versions" and path.parent.parent.parent.stem == path.name:
            continue
        run(*command, path)
    for framework in sorted(resources.rglob("*.framework"), key=lambda p: -len(p.parts)):
        run(*command, framework)
    run(*command, "--entitlements", ent, app)
    run("codesign", "--verify", "--deep", "--strict", "--verbose=2", app)


def notarize(file, target, profile):
    result = subprocess.check_output(["xcrun", "notarytool", "submit", file, "--keychain-profile",
                                      profile, "--wait", "--output-format", "json"], text=True)
    report = json.loads(result)
    print("Apple notary:", report.get("id"), report.get("status"))
    if report.get("status") != "Accepted":
        raise RuntimeError("Notarization failed. Inspect this submission with xcrun notarytool log.")
    run("xcrun", "stapler", "staple", target)
    run("xcrun", "stapler", "validate", target)


def package(app, arch, folder, scratch, installer=None, profile=None):
    stem = f"BobCam-{VERSION}-macOS-{arch}"
    zipped = folder / (stem + ".zip")
    pkg = folder / (stem + ".pkg")

    def archive(path):
        run("ditto", "-c", "-k", "--norsrc", "--keepParent", app, path)

    if profile:
        upload = scratch / "notary.zip"
        archive(upload)
        notarize(upload, app, profile)
        run("spctl", "--assess", "--type", "execute", "--verbose", app)
    archive(zipped)
    component = scratch / "BobCam.pkg"
    run("pkgbuild", "--root", app.parent, "--identifier", IDENT, "--version", VERSION,
        "--install-location", "/Applications", "--ownership", "recommended", component)
    distribution = scratch / "Distribution.xml"
    distribution.write_text(f"""<installer-gui-script minSpecVersion="2">
<title>BobCam {VERSION}</title>
<domains enable_anywhere="false" enable_currentUserHome="true" enable_localSystem="false"/>
<options customize="never" require-scripts="false" hostArchitectures="{arch}"/>
<volume-check><allowed-os-versions><os-version min="14.0"/></allowed-os-versions></volume-check>
<choices-outline><line choice="main"/></choices-outline>
<choice id="main" visible="false"><pkg-ref id="{IDENT}"/></choice>
<pkg-ref id="{IDENT}" version="{VERSION}">BobCam.pkg</pkg-ref>
</installer-gui-script>""", encoding="utf8")
    signing = ["--sign", installer, "--timestamp"] if installer else []
    run("productbuild", "--distribution", distribution, "--package-path", scratch, *signing, pkg)
    if installer:
        run("pkgutil", "--check-signature", pkg)
    if profile:
        notarize(pkg, pkg, profile)
        run("spctl", "--assess", "--type", "install", "--verbose", pkg)
    print(zipped, pkg, sep="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--sign", action="store_true", help="Use Developer ID identities in the environment")
    parser.add_argument("--notary-profile", help="Submit app and installer to Apple using this keychain profile")
    parser.add_argument("--verify", action="store_true", help="Run local self-test before packaging")
    args = parser.parse_args()
    arch = platform.machine()
    if sys.platform != "darwin" or arch not in ("x86_64", "arm64"):
        parser.error("Run natively on macOS 14+ with Xcode and uv")
    if args.notary_profile and not args.sign:
        parser.error("--notary-profile requires --sign")
    if args.sign:
        app_id = os.environ.get("BOBCAM_APPLICATION_ID", "")
        installer = os.environ.get("BOBCAM_INSTALLER_ID", "")
        if not app_id.startswith("Developer ID Application:") or not installer.startswith("Developer ID Installer:"):
            parser.error("Set BOBCAM_APPLICATION_ID and BOBCAM_INSTALLER_ID to the Keychain certificate names")
    models = model_root(arch, args.models)
    WORK.mkdir(parents=True, exist_ok=True)
    for dep in DEPS:
        if dep[0] != "voice-src" or arch == "x86_64":
            checkout(*dep)
    archive = build(arch, models)
    validate(archive, arch)
    output = ROOT / "dist" / VERSION / arch
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="signed-" if args.sign else "test-", dir=output))
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        scratch = Path(tmp)
        app = scratch / "root/BobCam.app"
        run("ditto", "-x", "-k", archive, app.parent)
        restore_frameworks(app)
        if args.sign:
            sign_app(app, app_id, scratch)
        if args.verify:
            run(app / "Contents/MacOS/BobCam", "--verify")
        package(app, arch, folder, scratch, installer if args.sign else None, args.notary_profile)


if __name__ == "__main__":
    main()
