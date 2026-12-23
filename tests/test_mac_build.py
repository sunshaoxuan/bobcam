from pathlib import Path
import plistlib
import sys

import pytest
from portable import macos
from studio.updates import framework_link


def test_build_uses_native_compiler(monkeypatch, tmp_path):
    from portable import build_mac
    commands = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(build_mac.subprocess, "run", lambda command, **kw: commands.append(command))
    build_mac.compile_native("x86_64", "x86_64", tmp_path)
    assert [row[:2] for row in commands] == [["xcrun", "clang"], ["xcrun", "clang++"], ["xcrun", "clang++"]]
    assert all("-mmacosx-version-min=14.0" in cmd for cmd in commands)
    assert "-mavx2" in commands[-1] and "-dynamiclib" in commands[-1]


def test_signed_package_order(monkeypatch, tmp_path):
    events = []
    app = tmp_path / "root/BobCam.app"
    lib = app / "Contents/Resources/dummy.so"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"\xcf\xfa\xed\xfe")
    monkeypatch.setattr(macos, "run", lambda *args: events.append(args))
    monkeypatch.setattr(macos, "notarize", lambda f, t, p: events.append(("notarize", t)))
    macos.sign_app(app, "Developer ID Application: Test", tmp_path)
    macos.package(app, "x86_64", tmp_path, tmp_path, "Developer ID Installer: Test", "profile")
    assert events[0][-1] == lib and events[1][-1] == app
    assert "--timestamp" in events[0] and "runtime" in events[1]
    assert plistlib.loads((tmp_path / "permissions.plist").read_bytes()) == {
        "com.apple.security.device.camera": True, "com.apple.security.device.audio-input": True}
    names = [e[0] for e in events]
    assert names.index("notarize") < names.index("pkgbuild") < names.index("productbuild")
    assert events[-2][0] == "notarize" and events[-2][1].suffix == ".pkg"
    assert "--sign" in events[names.index("productbuild")]
    assert 'hostArchitectures="x86_64"' in (tmp_path / "Distribution.xml").read_text()


def test_rejected_notarization_never_staples(monkeypatch):
    monkeypatch.setattr(macos.subprocess, "check_output", lambda *a, **kw: '{"status":"Invalid"}')
    monkeypatch.setattr(macos, "run", lambda *a: pytest.fail("unexpected stapling"))
    with pytest.raises(RuntimeError, match="Notarization failed"):
        macos.notarize("x", "x", "profile")


@pytest.mark.parametrize("link", ["/tmp", "../outside", "Versions/Current/../etc", "A"])
def test_block_external_framework_link(tmp_path, link):
    with pytest.raises(ValueError):
        framework_link(tmp_path / "QtCore.framework/Resources", link)


def test_correct_framework_link_targets(monkeypatch, tmp_path):
    links = {}
    monkeypatch.setattr(Path, "symlink_to", lambda file, link: links.update({file: link}))
    framework = tmp_path / "QtCore.framework"
    folder = framework / "Versions/A"
    (folder / "Resources").mkdir(parents=True)
    (folder / "QtCore").touch()
    macos.restore_frameworks(tmp_path)
    assert len(links) == 3
    for path, target in list(links.items()):
        framework_link(path, target)
