"""Authenticated stable updates for the packaged app, never the source checkout."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import shutil
import stat
import subprocess
import tempfile
import threading
import traceback
from urllib.parse import urlsplit
import zipfile

from .platforms import MAC, MAC_INTEL, ROOT, USER
from .version import VERSION, parse_version
from .apply_update import install, launch_helper

PUBLIC = bytes.fromhex("fe3cd2b1b8469cd5d773df88b090fe8213e35893a9625c584b2f60b68d301d80")
FEED = "https://github.com/sunshaoxuan/bobcam/releases/latest/download/stable.json"
TARGET = ("macOS-x86_64" if MAC_INTEL else "macOS-arm64") if MAC else "Windows-x64"
LIMIT = 4 * 1024**3


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def https(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise ValueError("Expected HTTPS update URL")
    return url


def version(s):
    return tuple(map(int, parse_version(s).split(".")))


def select(raw, target, current, public=PUBLIC):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    doc = json.loads(raw)
    feed = doc["release"]
    Ed25519PublicKey.from_public_bytes(public).verify(bytes.fromhex(doc["signature"]), canonical(feed))
    if feed["product"] != "BobCam" or version(feed["version"]) <= version(current):
        return None
    item = feed["assets"][target]
    https(item["url"])
    if not 0 < item["size"] <= LIMIT:
        raise ValueError("Invalid size")
    return feed["version"], item


def download(url, limit, write):
    import requests
    with requests.Session() as session:
        session.trust_env = False
        for _ in range(6):
            with session.get(https(url), stream=True, timeout=(5, 25), allow_redirects=False) as response:
                if response.is_redirect:
                    from urllib.parse import urljoin
                    url = urljoin(url, response.headers["Location"])
                    continue
                response.raise_for_status()
                for chunk in response.iter_content(256 * 1024):
                    limit -= len(chunk)
                    if limit < 0:
                        raise ValueError("Oversized update")
                    write(chunk)
                return
        raise ValueError("Too many redirects")


def framework_link(file, link):
    # Only the three relative links created by portable.macos.restore_frameworks.
    if file.name == "Current" and file.parent.name == "Versions":
        valid = file.parent.parent.suffix == ".framework" and link == "A"
    else:
        valid = (file.parent.suffix == ".framework" and file.name in ("Resources", file.parent.stem)
                 and link == "Versions/Current/" + file.name)
    if not valid:
        raise ValueError("Unexpected framework link")
    file.symlink_to(link)


def unpack(package, dest, target, expected, stop=None):
    mac = target.startswith("macOS-")
    links = []
    with zipfile.ZipFile(package) as archive:
        if sum(i.file_size for i in archive.infolist()) > 3 * LIMIT:
            raise ValueError("Oversized archive")
        for entry in archive.infolist():
            if stop and stop.is_set():
                raise InterruptedError("Closing")
            path = PurePosixPath(entry.filename)
            if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename or
                    ":" in entry.filename or not path.parts or
                    any(p.rstrip(". ") != p for p in path.parts)):
                raise ValueError("Unsafe path")
            if path.parts[0] != ("BobCam.app" if mac else "BobCam"):
                raise ValueError("Incorrect package root")
            if entry.is_dir():
                continue
            file = dest.joinpath(*(path.parts if mac else path.parts[1:]))
            file.parent.mkdir(parents=True, exist_ok=True)
            if stat.S_ISLNK(entry.external_attr >> 16):
                if not mac or entry.file_size > 255:
                    raise ValueError("Unexpected link")
                links.append((file, archive.read(entry).decode()))
                continue
            with archive.open(entry) as src, file.open("xb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
            if mac and entry.external_attr >> 16 & 0o111:
                file.chmod(0o755)
    for file, link in links:
        framework_link(file, link)
    base = dest / ("BobCam.app/Contents/Resources" if mac else "app")
    if (base / "VERSION").read_text().strip() != expected:
        raise ValueError("Version mismatch")
    if mac:
        info = plistlib.loads((base.parent / "Info.plist").read_bytes())
        if (info["LSArchitecturePriority"] != [target.split("-")[1]] or
                info["CFBundleShortVersionString"] != expected or
                not (base.parent / "MacOS/BobCam").stat().st_mode & 0o111):
            raise ValueError("Mac package mismatch")
    elif not (dest / "BobCam.exe").is_file():
        raise ValueError("Missing launcher")
    if not (base / "studio/portable.py").is_file():
        raise ValueError("Missing app")


def prepare(stage, target, expected, asset, stop=None):
    path = stage / "download.zip"
    digest = hashlib.sha256()
    with path.open("xb") as f:
        def write(chunk):
            if stop and stop.is_set():
                raise InterruptedError("Closing")
            digest.update(chunk)
            f.write(chunk)
        download(asset["url"], asset["size"], write)
    if path.stat().st_size != asset["size"] or digest.hexdigest() != asset["sha256"]:
        raise ValueError("Update checksum mismatch")
    unpack(path, stage / "incoming", target, expected, stop)
    if MAC and (ROOT.parent / "_CodeSignature/CodeResources").is_file():
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict",
                        stage / "incoming/BobCam.app"], check=True)
    path.unlink()


class Updater:
    def __init__(self):
        self.root = ROOT.parents[2] if MAC else ROOT.parent
        self.config = USER if MAC else self.root
        self.ready = None
        self.closed = False
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def start(self):
        if not os.access(self.root, os.W_OK):
            print("Update skipped: installation directory is read-only")
            return
        if MAC and ROOT.parents[1].name != "BobCam.app":
            return
        self.worker = threading.Thread(target=self.check, daemon=True)
        self.worker.start()

    def check(self):
        stage = None
        try:
            file = self.config / "update-url.txt"
            url = file.read_text(encoding="utf-8-sig").strip() if file.exists() else FEED
            if url == "off":
                return
            raw = bytearray()
            download(url, 65536, raw.extend)
            result = select(raw, TARGET, VERSION)
            if result:
                expected, asset = result
                if self.stop.is_set():
                    return
                stage = Path(tempfile.mkdtemp(prefix=".bobcam-update-", dir=self.root))
                prepare(stage, TARGET, expected, asset, self.stop)
                with self.lock:
                    if not self.closed:
                        self.ready = stage
                        stage = None
                        print("Update staged", expected)
        except InterruptedError:
            print("Download interrupted, retry on next launch")
        except Exception:
            traceback.print_exc()
        finally:
            if stage:
                shutil.rmtree(stage, ignore_errors=True)

    def finish(self):
        self.stop.set()
        if hasattr(self, "worker"):
            self.worker.join(timeout=1)
        with self.lock:
            self.closed = True
            if self.ready:
                try:
                    if MAC:
                        install(self.root, self.ready, True)
                    else:
                        launch_helper(self.root, self.ready)
                except Exception:
                    traceback.print_exc()
