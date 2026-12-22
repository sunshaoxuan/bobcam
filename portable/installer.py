"""Cross-build the two per-user flat packages using isolated Linux tools."""
from pathlib import Path
import os
import subprocess
from studio.version import VERSION

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tmp/pkg-tools"


def run(*args, **options):
    subprocess.run(args, check=True, **options)


def tools():
    TOOLS.mkdir(parents=True, exist_ok=True)
    bom = TOOLS / "bomutils"
    if not bom.exists():
        run("git", "clone", "https://github.com/hogliux/bomutils.git", bom)
    commit = "c247002e2f49878bab32dd0fcf805810ae0992cb"
    if subprocess.check_output(["git", "-C", bom, "rev-parse", "HEAD"], text=True).strip() != commit:
        raise ValueError(f"Use bomutils {commit} in {bom}")
    src = bom / "src"
    # Include hidden wheel library directories. Read only the Paths tree.
    for name, original, before, after in [
        ("allnodes", "printnode", "dir->d_name[0] != '.'",
         'string(dir->d_name) != "." && string(dir->d_name) != ".."'),
        ("readpaths", "lsbom", 'strstr(name.c_str(),"Paths") == 0', 'name == "Paths"'),
    ]:
        text = (src / (original + ".cpp")).read_text(encoding="utf8")
        if text.count(before) != 1:
            raise ValueError(original)
        (TOOLS / (name + ".cpp")).write_text(text.replace(before, after), encoding="utf8")
    zig = ROOT / ".tmp/portable/compiler/ziglang/zig.exe"
    for command, files in [("mkbom", ["mkbom.cpp", "../../allnodes.cpp"]),
                           ("lsbom", ["../../readpaths.cpp", "printnode.cpp"])]:
        run(zig, "c++", "-target", "x86_64-linux-musl", "-std=c++17", "-O2", "-I.",
            *files, "crc32.cpp", "-o", TOOLS / command, cwd=src,
            env=dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(TOOLS / "cache")))


if __name__ == "__main__":
    tools()
    for arch in ("x86_64", "arm64"):
        folder = ROOT / ".tmp/mac" / arch
        run("docker", "run", "--rm", "--network", "none",
            "-v", f"{folder}:/work", "-v", f"{TOOLS}:/tools:ro",
            "-v", f"{ROOT / 'portable'}:/scripts:ro", "-w", "/work",
            "-e", "PATH=/tools:/usr/local/bin:/usr/bin:/bin",
            "python:3.12-slim", "python", "-B", "/scripts/mac_pkg.py",
            f"BobCam-{VERSION}-macOS-{arch}.zip")
