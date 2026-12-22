"""Validate XAR, CPIO and extracted Mac update files on a POSIX host."""
import gzip
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from studio.updates import unpack
from studio.version import VERSION


def check(path, arch):
    with path.open("rb") as src, tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "app"
        dest.mkdir()
        unpack(path.with_suffix(".zip"), dest, "macOS-" + arch, VERSION)
        magic, header, ver, length, size, algo = struct.unpack(">4sHHQQI", src.read(28))
        assert (magic, header, ver, algo) == (b"xar!", 28, 1, 1)
        packed = src.read(length)
        xml = zlib.decompress(packed)
        assert len(xml) == size and hashlib.sha1(packed).digest() == src.read(20)
        nodes = {f.findtext("name"): f.find("data") for f in ET.fromstring(xml).iter("file")}
        for name in ("Distribution", "PackageInfo", "Bom", "Payload"):
            data = nodes[name]
            src.seek(28 + length + int(data.findtext("offset")))
            if name != "Payload":
                raw = src.read(int(data.findtext("length")))
                assert hashlib.sha1(raw).hexdigest() == data.findtext("archived-checksum")
                if name == "Distribution":
                    tree = ET.fromstring(raw)
                    assert tree.find("options").get("hostArchitectures") == arch
                    assert tree.find("domains").get("enable_currentUserHome") == "true"
                elif name == "PackageInfo":
                    tree = ET.fromstring(raw)
                    assert tree.get("version") == VERSION and tree.get("install-location") == "/Applications"
                    count = int(tree.find("payload").get("numberOfFiles"))
                else:
                    assert raw.startswith(b"BOMStore")
        # XAR members can follow the compressed stream, e.g. Distribution.
        payload = dest.parent / (dest.name + ".gz")
        digest = hashlib.sha1()
        length = int(data.findtext("length"))
        with payload.open("xb") as out:
            while length:
                block = src.read(min(length, 1024**2))
                assert block
                length -= len(block)
                digest.update(block)
                out.write(block)
        assert digest.hexdigest() == data.findtext("archived-checksum")
        remaining = {p.relative_to(dest).as_posix() for p in dest.rglob("*")} | {"."}
        assert len(remaining) == count
        with gzip.open(payload, "rb") as stream:
            while True:
                hdr = stream.read(76)
                assert hdr.startswith(b"070707")
                name = stream.read(int(hdr[59:65], 8))[:-1].decode()
                if name == "TRAILER!!!":
                    break
                name = name.removeprefix("./")
                remaining.remove(name)
                file = dest / name
                assert (file.stat().st_mode & 0o100) == (int(hdr[18:24], 8) & 0o100)
                length = int(hdr[65:], 8)
                if file.is_file():
                    assert length == file.stat().st_size
                    with file.open("rb") as expected:
                        while block := expected.read(1024**2):
                            assert block == stream.read(len(block)), name
                else:
                    assert length == 0
            assert not remaining and not stream.read()
        payload.unlink()
        print(path, count, "entries matched", flush=True)


if __name__ == "__main__":
    check(Path(sys.argv[1]), sys.argv[2])
