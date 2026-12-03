#!/usr/bin/env python3
"""Build and verify the native Stranded 0.5.2 installers without launching them."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import plistlib
import re
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from integrate_renpy import LANGUAGE_LAYOUT, LOCALES, OUTPUT, PATCH_VERSION, ROOT, UI_LAYOUT, ZIP, digest, digest_file, language

INSTALLER = ROOT / "installer"
WINDOWS_ZIP = ROOT / ".source-check/Stranded-0.5.2-pc.zip"
SWIFT_BUILD = ROOT / ".source-check/stranded-installer-release"
WINDOWS_HASH = "6b566a263f2afbe43515a8deb4367c0b95598cb4b9ff2efa2dee381aaa7c86fa"
GAME_VERSION = "0.5.2"
RELEASE = PATCH_VERSION
NAME = "Stranded Translation Installer"
LIMIT = 100_000_000

PAYLOAD_PATH = re.compile(
    r"(?:[a-zA-Z0-9_-]+\.rpy|tl/vnr_[a-z]+/[a-zA-Z0-9_-]+\.rpy"
    r"|font/vnr/[a-zA-Z0-9_-]+(?:\.(?:otf|ttf)|-OFL\.txt))"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, **kwargs):
    return subprocess.check_output([str(arg) for arg in args], stderr=subprocess.STDOUT, **kwargs)


def original_files(archive, target_paths):
    with ZipFile(archive) as stock:
        member, = (name for name in stock.namelist() if name.endswith("/game/archive.rpa"))
        prefix = member.removesuffix("archive.rpa")
        inventory = set(stock.namelist())
        files = {path: digest(stock.read(prefix + path)) if prefix + path in inventory else None
                 for path in target_paths}
        for path, original in files.items():
            if path.endswith(".rpy"):
                require(prefix + path.removesuffix(".rpy") + "_ren.py" not in inventory,
                        f"Competing stock source for {path}")
                require(original is not None or prefix + path + "c" not in inventory,
                        f"Unexpected stock loose compiled script for {path}")
        with stock.open(member) as data:
            archive_hash = sha256()
            for chunk in iter(lambda: data.read(1024 * 1024), b""):
                archive_hash.update(chunk)
        return archive_hash.hexdigest(), files


def prepare(overlay, windows_zip):
    metadata = json.loads((overlay / "manifest.json").read_text())
    expected = {code: language(code) for code in LOCALES}
    require(metadata["version"] == GAME_VERSION and metadata["locales"] == expected
            and metadata["displayOccurrences"] == 7536, "The overlay has unexpected game or locale coverage.")
    require(LANGUAGE_LAYOUT in metadata["files"], "The overlay is missing the language settings fix.")
    require(UI_LAYOUT in metadata["files"], "The overlay is missing the visual audit fixes.")
    require(digest_file(ZIP) == metadata["sourceArchiveSHA256"], "Wrong original macOS ZIP.")
    require(digest_file(windows_zip) == WINDOWS_HASH, "Wrong original Windows ZIP.")

    files = {}
    for relative, fingerprint in metadata["files"].items():
        source = overlay / relative
        require(digest_file(source) == fingerprint, f"Overlay checksum failed: {relative}")
        if relative == "font-coverage.json":
            continue
        path = relative.removeprefix("game/")
        require(relative.startswith("game/") and PAYLOAD_PATH.fullmatch(path), f"Unexpected asset: {relative}")
        require(not source.is_symlink(), f"Unexpected symbolic link: {relative}")
        files[path] = fingerprint

    directory_codes = {PurePosixPath(path).parts[1] for path in files if path.startswith("tl/")}
    require(directory_codes == set(expected.values()) and len(files) == len(set(k.lower() for k in files)),
            "Invalid locale directories or duplicate paths in the payload.")
    mac_stock = original_files(ZIP, files)
    windows_stock = original_files(windows_zip, files)
    require(mac_stock == windows_stock, "The stock Windows and macOS game inputs differ at an install path.")
    shared_hash, originals = mac_stock
    package = {
        "schemaVersion": 1, "gameVersion": GAME_VERSION,
        "revision": digest_file(overlay / "manifest.json"),
        "languageCodes": list(expected.values()), "archiveSHA256": shared_hash,
        "files": [{"path": path, "sha256": fingerprint, "originalSHA256": originals[path]}
                  for path, fingerprint in files.items()],
    }
    return package


def resources(overlay, package, root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "PackageConfig.json").write_text(json.dumps(package, indent=2) + "\n")
    for entry in package["files"]:
        path = entry["path"]
        target = root / "ModPayload" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(overlay / "game" / path, target)


def mac_executable(architecture):
    args = ("swift", "build", "--package-path", INSTALLER / "macos", "--configuration", "release",
            "--build-system", "native", "--disable-index-store", "--triple", f"{architecture}-apple-macosx14.0",
            "--scratch-path", SWIFT_BUILD / architecture)
    run(*args)
    result = subprocess.run([str(arg) for arg in (*args, "--show-bin-path")], capture_output=True, check=True)
    binary = Path(result.stdout.decode().strip()) / "StrandedTranslationInstaller"
    require(binary.is_file(), f"Swift did not produce the expected {architecture} binary.")
    return binary


def mac_app(work, overlay, package):
    with ThreadPoolExecutor(max_workers=2) as pool:
        binaries = list(pool.map(mac_executable, ("arm64", "x86_64")))
    app = work / (NAME + ".app")
    binary = app / "Contents/MacOS" / NAME
    binary.parent.mkdir(parents=True)
    run("lipo", "-create", *binaries, "-output", binary)
    require(set(run("lipo", "-archs", binary).split()) == {b"arm64", b"x86_64"},
            "The macOS installer does not contain both architectures.")
    folders = app / "Contents/Resources"
    resources(overlay, package, folders)
    info = {
        "CFBundleDevelopmentRegion": "en", "CFBundleDisplayName": NAME,
        "CFBundleExecutable": NAME, "CFBundleIdentifier": "fun.vnrevival.stranded-translation-installer",
        "CFBundleInfoDictionaryVersion": "6.0", "CFBundleName": NAME, "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": RELEASE, "CFBundleVersion": RELEASE, "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
    }
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    shutil.copyfile(INSTALLER / "README.txt", folders / "README.txt")
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--strict", app)
    archive = work / f"Stranded-{GAME_VERSION}-Localization-macOS.zip"
    # Archive data and Unix modes with the same system tool used for native bundles.
    run("ditto", "-c", "-k", "--norsrc", "--keepParent", app, archive)
    verify_zip(archive, package, app.name + "/Contents/Resources/")
    return archive


def windows_zip(work, overlay, package):
    work.mkdir()
    target = work / NAME
    target.mkdir()
    source = INSTALLER / "windows"
    (work / "Installer.rc").write_text('1 24 "Installer.manifest"\n')
    shutil.copyfile(source / "Installer.manifest", work / "Installer.manifest")
    resource = work / "InstallerResources.o"
    run("x86_64-w64-mingw32-windres", "Installer.rc", "-O", "coff", "-o", resource, cwd=work)
    executable = target / (NAME + ".exe")
    run("x86_64-w64-mingw32-gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
        "-municode", "-mwindows", source / "Installer.c", resource, "-o", executable,
        "-lcomctl32", "-lshell32", "-lole32", "-luuid")
    require(b"PE32+" in run("file", executable), "Windows installer is not x64 PE32+.")
    folders = target / "Resources"
    resources(overlay, package, folders)
    shutil.copyfile(source / "install.ps1", folders / "install.ps1")
    shutil.copyfile(INSTALLER / "README.txt", target / "README.txt")
    archive = work / f"Stranded-{GAME_VERSION}-Localization-Windows-x64.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as compressed:
        for path in sorted(target.rglob("*")):
            if path.is_file():
                compressed.write(path, path.relative_to(work).as_posix())
    verify_zip(archive, package, target.name + "/Resources/")
    return archive


def verify_zip(archive, package, prefix):
    require(archive.stat().st_size <= LIMIT, f"Exceeds the 100 MB package limit: {archive.name}")
    with ZipFile(archive) as opened:
        require(opened.testzip() is None, f"ZIP integrity failed: {archive.name}")
        require(json.loads(opened.read(prefix + "PackageConfig.json")) == package, "Packed manifest differs.")
        inside = {path[len(prefix + "ModPayload/"):] for path in opened.namelist()
                  if path.startswith(prefix + "ModPayload/") and not path.endswith("/")}
        require(inside == {entry["path"] for entry in package["files"]}, "The packed payload inventory differs.")
        for entry in package["files"]:
            path = prefix + "ModPayload/" + entry["path"]
            require(digest(opened.read(path)) == entry["sha256"], f"Bad packed SHA-256 for {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, default=OUTPUT)
    parser.add_argument("--windows-source", type=Path, default=WINDOWS_ZIP)
    parser.add_argument("--output", type=Path, default=ROOT / f"dist/installers-{RELEASE}")
    args = parser.parse_args()
    output = args.output.resolve()
    require(not output.exists(), f"Pick a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    package = prepare(args.overlay, args.windows_source)
    with tempfile.TemporaryDirectory(prefix=".installer-build-", dir=output.parent) as temporary:
        work = Path(temporary)
        with ThreadPoolExecutor(max_workers=2) as pool:
            mac = pool.submit(mac_app, work / "macOS", args.overlay, package)
            windows = pool.submit(windows_zip, work / "Windows", args.overlay, package)
            archives = [mac.result(), windows.result()]
        results = {zip_file.name: digest_file(zip_file) for zip_file in archives}
        delivery = work / "delivery"
        delivery.mkdir()
        for archive in archives:
            archive.rename(delivery / archive.name)
        checksums = "".join(f"{fingerprint}  {name}\n" for name, fingerprint in results.items())
        (delivery / f"Stranded-{GAME_VERSION}-Localization-SHA256.txt").write_text(checksums)
        delivery.rename(output)
        for name in results:
            print(f"{output / name} ({(output / name).stat().st_size:,} bytes)")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(((error.output or b"") + (error.stderr or b"")).decode(errors="replace"))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
