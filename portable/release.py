"""Prepare private distribution artifacts. Does not publish or contact a server."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from studio.updates import PUBLIC, canonical, https, select
from studio.version import VERSION

TARGETS = ("Windows-x64", "macOS-arm64", "macOS-x86_64")


def windows(folder, output):
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for file in sorted(folder.rglob("*")):
            rel = file.relative_to(folder)
            if not file.is_file() or rel.parts[0] not in {
                    "app", "BobCam.exe", "LICENSE", "BobCam_zh.md", "使用说明.txt"}:
                continue
            if rel.as_posix().startswith("app/models/voice/data/") and rel.as_posix() not in (
                    "app/models/voice/data/shared/hubert_base.pt", "app/models/voice/data/shared/rmvpe.pt"):
                continue
            if "__pycache__" in rel.parts or file.suffix in (".log", ".pyc"):
                continue
            z.write(file, "BobCam/" + rel.as_posix())


def sign(folder, base, key):
    signer = Ed25519PrivateKey.from_private_bytes(key.read_bytes())
    if signer.public_key().public_bytes_raw() != PUBLIC:
        raise ValueError("Signing key does not match installed clients")
    assets = {}
    for target in TARGETS:
        path = folder / f"BobCam-{VERSION}-{target}.zip"
        with zipfile.ZipFile(path) as z:
            root = "BobCam/app/"
            if target.startswith("macOS"):
                root = "BobCam.app/Contents/Resources/"
                info = plistlib.loads(z.read("BobCam.app/Contents/Info.plist"))
                if info["LSArchitecturePriority"] != [target.split("-")[1]]:
                    raise ValueError(target)
            else:
                z.getinfo("BobCam/BobCam.exe")
            if z.read(root + "VERSION").decode().strip() != VERSION:
                raise ValueError(path)
            z.getinfo(root + "studio/updates.py")
        with path.open("rb") as f:
            assets[target] = dict(url=https(base.rstrip("/") + "/" + path.name),
                                  size=path.stat().st_size,
                                  sha256=hashlib.file_digest(f, "sha256").hexdigest())
    release = dict(product="BobCam", version=VERSION, assets=assets)
    doc = json.dumps(dict(release=release, signature=signer.sign(canonical(release)).hex()), indent=2)
    for target in TARGETS:
        if not select(doc, target, "0.0.0"):
            raise ValueError(target)
    with (folder / "stable.json").open("x", encoding="utf8") as out:
        out.write(doc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--windows", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--key", type=Path)
    args = parser.parse_args()
    if args.windows:
        windows(args.windows, args.folder / f"BobCam-{VERSION}-Windows-x64.zip")
    if args.base and args.key:
        sign(args.folder, args.base, args.key)
    elif args.base or args.key or not args.windows:
        parser.error("Use --windows and/or both --base and --key")
