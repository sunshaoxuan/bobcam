import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import plistlib
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest
from studio import updates as u
from studio.apply_update import install
from portable.build_mac import metadata


def test_signature_and_order():
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw()
    data = dict(product="BobCam", version="1.10.0",
                assets={"macOS-arm64": dict(url="https://example.org/test", size=123)})
    doc = dict(release=data, signature=key.sign(u.canonical(data)).hex())
    raw = json.dumps(doc)
    assert u.select(raw, "macOS-arm64", "1.9.9", public)[0] == "1.10.0"
    assert u.select(raw, "macOS-arm64", "1.10.0", public) is None
    assert u.select(raw, "macOS-arm64", "2.0.0", public) is None
    with pytest.raises(KeyError):
        u.select(raw, "macOS-x86_64", "1.9.9", public)
    with pytest.raises(InvalidSignature):
        u.select(raw.replace("1.10.0", "2.0.0"), "macOS-arm64", "1.9.9", public)
    with pytest.raises(ValueError):
        u.https("http://example.org")


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_mac_install(tmp_path, arch, monkeypatch):
    if os.name == "nt":
        # NTFS chmod does not persist POSIX execute bits. Track the actual chmod call.
        permissions = {}
        stat = Path.stat

        def read_mode(file, *args, **kwargs):
            if file in permissions:
                return SimpleNamespace(st_mode=permissions[file])
            return stat(file, *args, **kwargs)

        monkeypatch.setattr(Path, "chmod", lambda file, mode: permissions.update({file: mode}))
        monkeypatch.setattr(Path, "stat", read_mode)
    bundle = tmp_path / "BobCam.app"
    bundle.mkdir()
    (bundle / "old").touch()
    stage = tmp_path / "stage"
    stage.mkdir()
    path = stage / "package.zip"
    prefix = "BobCam.app/Contents/"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(prefix + "Info.plist", plistlib.dumps(metadata("1.2.0", arch)))
        z.writestr(prefix + "Resources/VERSION", "1.2.0")
        z.writestr(prefix + "Resources/studio/portable.py", "")
        exe = zipfile.ZipInfo(prefix + "MacOS/BobCam")
        exe.external_attr = 0o100755 << 16
        z.writestr(exe, "exe")
    target = "macOS-" + arch
    with pytest.raises(ValueError):
        u.unpack(path, stage / "wrong", "macOS-other", "1.2.0")
    u.unpack(path, stage / "incoming", target, "1.2.0")
    install(tmp_path, stage, True)
    assert (tmp_path / prefix / "MacOS/BobCam").read_text() == "exe"
    assert (stage / "previous/BobCam.app/old").exists()


def test_rollback(tmp_path):
    (tmp_path / "BobCam.exe").write_text("old")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/test").touch()
    stage = tmp_path / "stage"
    (stage / "incoming/app").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        install(tmp_path, stage, False)
    assert (tmp_path / "app/test").is_file()
    assert (tmp_path / "BobCam.exe").read_text() == "old"


def test_corruption(tmp_path, monkeypatch):
    monkeypatch.setattr(u, "download", lambda url, limit, write: write(b"bad"))
    asset = dict(url="https://example.org", size=3, sha256=hashlib.sha256(b"abc").hexdigest())
    with pytest.raises(ValueError, match="checksum"):
        u.prepare(tmp_path, "Windows-x64", "1.2.0", asset)
    assert not (tmp_path / "incoming").exists()


@pytest.mark.parametrize("name", ["../outside", "BobCam/../outside", "/BobCam/test", "BobCam/C:/evil"])
def test_path_rejection(tmp_path, name):
    package = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(package, "w") as z:
        z.writestr(name, "payload")
    with pytest.raises(ValueError):
        u.unpack(package, tmp_path / "tmp", "Windows-x64", "1.2.0")
    assert not (tmp_path / "outside").exists()
