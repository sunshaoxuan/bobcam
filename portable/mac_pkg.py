"""Build a flat per-user .pkg from a verified Mac ZIP on Linux with bomutils."""
import gzip
import hashlib
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

IDENT = "com.github.sunshaoxuan.bobcam"


def payload(root, output):
    paths = [root, *sorted(root.rglob("*"))]
    total = 0
    with gzip.open(output, "wb", compresslevel=1) as stream:
        for ino, file in enumerate([*paths, None], 1):
            if file is None:
                name, mode, size, stamp = "TRAILER!!!", 0, 0, 0
            else:
                name = "./" + file.relative_to(root).as_posix() if file != root else "."
                st = file.stat()
                mode, stamp = st.st_mode, int(st.st_mtime)
                size = st.st_size if file.is_file() else 0
            path = name.encode() + b"\0"
            header = (f"070707{0:06o}{ino:06o}{mode:06o}{0:06o}{80:06o}{1:06o}{0:06o}"
                      f"{stamp:011o}{len(path):06o}{size:011o}").encode()
            if len(header) != 76:
                raise ValueError(name)
            stream.write(header + path)
            if size:
                with file.open("rb") as src:
                    shutil.copyfileobj(src, stream, 1024**2)
            total += size
    return len(paths), (total + 1023) // 1024


def xar(directory, dest):
    toc = ET.SubElement(ET.Element("xar"), "toc")
    check = ET.SubElement(toc, "checksum", style="sha1")
    ET.SubElement(check, "offset").text = "0"
    ET.SubElement(check, "size").text = "20"
    files = []
    offset = 20
    nodes = {directory: toc}
    for idx, p in enumerate(sorted(directory.rglob("*")), 1):
        node = nodes[p] = ET.SubElement(nodes[p.parent], "file", id=str(idx))
        ET.SubElement(node, "name").text = p.name
        ET.SubElement(node, "type").text = "directory" if p.is_dir() else "file"
        ET.SubElement(node, "mode").text = "0755" if p.is_dir() else "0644"
        if p.is_dir():
            continue
        data = ET.SubElement(node, "data")
        size = p.stat().st_size
        with p.open("rb") as f:
            digest = hashlib.file_digest(f, "sha1").hexdigest()
        for tag, value in (("length", size), ("offset", offset), ("size", size)):
            ET.SubElement(data, tag).text = str(value)
        ET.SubElement(data, "encoding", style="application/octet-stream")
        for tag in ("archived-checksum", "extracted-checksum"):
            ET.SubElement(data, tag, style="sha1").text = digest
        offset += size
        files.append(p)
    xml = b'<?xml version="1.0" encoding="UTF-8"?>\n<xar>' + ET.tostring(toc) + b"</xar>"
    packed = zlib.compress(xml)
    with dest.open("xb") as f:
        f.write(struct.pack(">4sHHQQI", b"xar!", 28, 1, len(packed), len(xml), 1))
        f.write(packed + hashlib.sha1(packed).digest())
        for p in files:
            with p.open("rb") as src:
                shutil.copyfileobj(src, f, 1024**2)


def build(package):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        root, outer = base / "root", base / "product"
        component = outer / "BobCam.pkg"
        component.mkdir(parents=True)
        with zipfile.ZipFile(package) as z:
            for item in z.infolist():
                if not item.filename.startswith("BobCam.app/") or ".." in Path(item.filename).parts:
                    raise ValueError(item.filename)
                file = Path(z.extract(item, root))
                file.chmod(0o755 if item.is_dir() or item.external_attr >> 16 & 0o111 else 0o644)
        info = plistlib.loads((root / "BobCam.app/Contents/Info.plist").read_bytes())
        arch, = info["LSArchitecturePriority"]
        version = info["CFBundleShortVersionString"]
        if arch not in ("arm64", "x86_64") or package.stem != f"BobCam-{version}-macOS-{arch}":
            raise ValueError(package)
        subprocess.run(["mkbom", "-u", "0", "-g", "80", root, component / "Bom"], check=True)
        count, kb = payload(root, component / "Payload")
        listing = subprocess.check_output(["lsbom", component / "Bom"])
        if len(listing.splitlines()) != count or b"./BobCam.app/Contents/MacOS/BobCam\t100755" not in listing:
            raise ValueError(f"BOM mismatch {len(listing.splitlines())} vs {count}")
        (component / "PackageInfo").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<pkg-info format-version="2" identifier="{IDENT}" version="{version}" install-location="/Applications" auth="none" relocatable="false">
  <payload numberOfFiles="{count}" installKBytes="{kb}"/>
  <bundle-version><bundle id="{IDENT}" path="./BobCam.app" CFBundleShortVersionString="{version}" CFBundleVersion="{version}"/></bundle-version>
  <upgrade-bundle><bundle id="{IDENT}"/></upgrade-bundle>
</pkg-info>""")
        (outer / "Distribution").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>BobCam {version} ({arch})</title>
  <domains enable_anywhere="false" enable_currentUserHome="true" enable_localSystem="false"/>
  <options customize="never" require-scripts="false" hostArchitectures="{arch}"/>
  <volume-check><allowed-os-versions><os-version min="14.0"/></allowed-os-versions></volume-check>
  <choices-outline><line choice="main"/></choices-outline>
  <choice id="main" visible="false" title="BobCam"><pkg-ref id="{IDENT}"/></choice>
  <pkg-ref id="{IDENT}" version="{version}" installKBytes="{kb}" auth="none">#BobCam.pkg</pkg-ref>
</installer-gui-script>""")
        dest = package.with_suffix(".pkg")
        xar(outer, dest)
        print(dest, arch, count, kb, flush=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
