"""Extract and verify original Ren'Py source files and selected raster assets."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--textures", type=Path, help="Relative texture paths, one per line")
parser.add_argument("--all-textures", action="store_true", help="Export the raster review pool")
args = parser.parse_args()

with ZipFile(args.archive) as archive:
    suffix = "/game/archive.rpa"
    prefix, = [name[:-len("archive.rpa")] for name in archive.namelist()
               if name.endswith(suffix) and not name.startswith("__MACOSX/")]
    members = {}
    for info in archive.infolist():
        if not info.filename.startswith(prefix) or info.is_dir():
            continue
        relative = info.filename[len(prefix):]
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts or relative in members:
            raise ValueError(f"Unsafe or duplicate archive path {relative}")
        members[relative] = info

    rasters = {name for name in members if PurePosixPath(name).suffix.lower()
               in {".png", ".webp", ".jpg", ".jpeg", ".gif", ".bmp", ".dds"}}
    selected = set(args.textures.read_text().splitlines()) if args.textures else set()
    if selected - rasters:
        raise ValueError(f"Missing raster paths {sorted(selected - rasters)}")
    if args.all_textures:
        selected = rasters
    scripts = {name for name in members if name.endswith(".rpy")}
    scripts.add("script_version.txt")
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    for group, names in (("text", scripts), ("textures", selected)):
        for name in sorted(names):
            data = archive.read(members[name])
            target = args.output / group / name
            if group == "text":
                data.decode("utf-8-sig")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if target.read_bytes() != data:
                raise ValueError(f"Export mismatch {target}")
            records.append({"output": f"{group}/{name}", "zipMember": prefix + name,
                            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {"schemaVersion": 1, "archive": args.archive.name,
                "archiveSHA256": None, "rasterCandidates": sorted(rasters), "files": records}

digest = hashlib.sha256()
with args.archive.open("rb") as source:
    for block in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(block)
manifest["archiveSHA256"] = digest.hexdigest()
(args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(f"Verified {len(scripts)} text files and {len(selected)} raster files.")
