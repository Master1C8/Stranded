# Stranded 0.5.2 recovery

The editable localization lives in `localization/game-text/`. The base text,
stable identifiers, and source fingerprints live in `source-inventory/`.
`archive/acceptance.json` identifies the installed and published archives,
the editorial inputs, and every reviewed gallery slot.

## Restore and build

Use the canonical Stranded checkout on macOS. The archival verification uses
Python 3.12, FontTools 4.63.0, Apple Swift with the macOS SDK, and the
x86_64 MinGW-w64 C and resource compilers. Start from the repository root.

```sh
uv --no-cache venv --python 3.12 .source-check/font-audit-venv
uv --no-cache pip install --python .source-check/font-audit-venv/bin/python 'fonttools==4.63.0'
.source-check/font-audit-venv/bin/python -B tools/restore_build_inputs.py
.source-check/font-audit-venv/bin/python -B tools/renpy_fonts.py --fetch
.source-check/font-audit-venv/bin/python -B tools/integrate_renpy.py
.source-check/font-audit-venv/bin/python -B tools/integrate_renpy.py --verify
.source-check/font-audit-venv/bin/python -B tools/build_installer.py
```

The restore tool downloads both exact v0.5.2 archives from the developer's
[GitHub release](https://github.com/strayproject/strayproject.github.io/releases/tag/v0.5.2).
Use `--downloads /absolute/path` to supply separately downloaded official
copies. It verifies both SHA-256 values in either mode and extracts the
loose scripts used by the overlay. The three upstream Noto release archives,
face checksums and license paths are pinned in `tools/renpy_fonts.py`.
The installers are written to `dist/installers-1.0.2/`. The ZIP container
checksums may differ after rebuilding due to toolchain and packaging metadata.
Use the exact original [v1.0.2 release files](https://github.com/Master1C8/Stranded/releases/tag/v1.0.2)
when reproducing the published delivery. Check their SHA-256 list before use.
The recorded archival rebuild regenerated the overlay byte-for-byte and
matched the published package configuration and all 585 payload files for
each platform. `archive/rebuild.json` records the build environment and results.

## Recover historical evidence

The detailed editorial receipts remain at Git revision
`ea903e3974f5d88e72587fe957ba1337f56ef68f`. Read an individual receipt with
`git show REVISION:localization/editorial-audit/LOCALE/PATH`. The accepted locale
exports, per-locale acceptance records, global pins, regression catalog,
and frozen packet ordering in `archive/editorial-packets.json` remain in
the current tree. The baseline text exports remain at the revision in
`localization/editorial-audit/pins.json`.

The canonical glossary and 24 approved layers are stored in the VN Revival
source repository at `7672d97d583d003afdf3e525a84a63425de1fc32`, under
`data/games/stranded/`. The recorded snapshot hashes and the ordered record
composition in `tools/editorial_audit.py` reproduce the pinned glossary
inputs. The historical screenshot hashes and the individual visual judgments
are indexed in `archive/acceptance.json`. This record does not establish fresh
gameplay coverage or native Windows GUI verification.

`archive/capture/` preserves the runner and temporary Ren’Py bridge used
for the accepted macOS gallery. These are historical capture recipes.
The collector references the separately captured Russian reference frames.
The installer build has no dependency on the capture.
