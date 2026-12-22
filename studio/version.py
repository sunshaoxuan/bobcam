"""Read the release version and audit tracked source files using only stdlib."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def parse_version(value):
    if not re.fullmatch(r"(0|[1-9][0-9]{0,4})(\.(0|[1-9][0-9]{0,4})){2}", value):
        raise ValueError("Expected MAJOR.MINOR.PATCH without leading zeros")
    if any(int(n) > 65535 for n in value.split(".")):
        raise ValueError("Windows version component exceeds 65535")
    return value


VERSION = parse_version((ROOT / "VERSION").read_text(encoding="ascii").strip())


def check_source():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
    if f"## {VERSION}" not in changelog.splitlines():
        raise ValueError("Missing CHANGELOG heading for " + VERSION)
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf8")
    for name in files.split("\0"):
        if not name:
            continue
        path = ROOT / name
        if name.startswith(("models/", "media/", "recordings/", "dist/", "build/", ".tmp/", ".venv/")):
            raise ValueError("Local runtime file in Git: " + name)
        if name not in {"VERSION", "LICENSE", ".gitignore", ".gitattributes"} and path.suffix not in {
            ".py", ".c", ".cpp", ".rc", ".cmd", ".bat", ".md", ".txt", ".qss",
            ".ini", ".toml", ".yml", ".yaml", ".json",
        }:
            raise ValueError("Unexpected file type: " + name)
        if path.is_symlink() or path.stat().st_size > 2_000_000 or b"\0" in path.read_bytes():
            raise ValueError("Unexpected binary, symlink or large file: " + name)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check_source()
    print(VERSION)
