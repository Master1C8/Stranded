"""Restore the exact official Stranded archives and extract their loose scripts."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from inventory_text import ROOT


RELEASE_URL = "https://github.com/strayproject/strayproject.github.io/releases/download/v0.5.2"
MACOS_ARCHIVE = Path("Stranded-0.5.2-mac.zip")
ARCHIVES = {
    MACOS_ARCHIVE: "7f10e9daccc232a562e2d20f06f4d6cf093a0f9bd2646be36f7c38699bc3445e",
    Path(".source-check/Stranded-0.5.2-pc.zip"): "6b566a263f2afbe43515a8deb4367c0b95598cb4b9ff2efa2dee381aaa7c86fa",
}


def verify(path, expected):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular archive at {path}")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path}: {actual}")


def restore(relative, expected, downloads):
    target = ROOT / relative
    if target.exists() or target.is_symlink():
        verify(target, expected)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=target.parent) as work:
        staged = Path(work) / target.name
        if downloads is None:
            subprocess.run(
                ["curl", "--fail", "--location", "--silent", "--show-error",
                 "--proto", "=https", "--retry", "2", "--connect-timeout", "20",
                 "--output", str(staged), f"{RELEASE_URL}/{target.name}"],
                check=True,
            )
        else:
            source = downloads / target.name
            verify(source, expected)
            shutil.copyfile(source, staged)
        verify(staged, expected)
        target.hardlink_to(staged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, help="Directory with copies of the official ZIPs")
    args = parser.parse_args()
    for relative, expected in ARCHIVES.items():
        restore(relative, expected, args.downloads)
    extracted = ROOT / "extracted"
    if not extracted.exists() and not extracted.is_symlink():
        with tempfile.TemporaryDirectory(prefix=".extract-", dir=ROOT) as work:
            staged = Path(work) / extracted.name
            subprocess.run(
                [sys.executable, "-B", ROOT / "tools/extract.py", ROOT / MACOS_ARCHIVE, staged],
                check=True,
            )
            if extracted.exists() or extracted.is_symlink():
                raise ValueError(f"Extraction destination appeared during restore: {extracted}")
            staged.rename(extracted)
    elif not extracted.is_dir() or extracted.is_symlink():
        raise ValueError(f"Expected an extraction directory at {extracted}")
    print("Verified the original game ZIPs. Extracted scripts will be verified by the overlay builder.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from error
