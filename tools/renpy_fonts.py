#!/usr/bin/env python3
"""Prepare pinned OFL fonts and audit the Stranded text overlay without Ren'Py."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import urlopen
from unicodedata import category, name
from zipfile import ZipFile

from inventory_text import CONTROL, ROOT

BUNDLED = "font/DejaVuSans.ttf"
JAPANESE = "font/SourceHanSansLite.ttf"
CACHE = ROOT / ".source-check/stranded-fonts"
BASE = "https://github.com/notofonts/"
SLOTS = {
    "credits": ("literal:game/Background.rpy:41:23", "font/armalite.ttf", 100),
    "eightbit": ("say:dev_8bit_89b3e053", "font/PressStart2P.ttf", 32),
    "continue": ("literal:game/sandbox.rpy:241:10", "font/PressStart2P.ttf", 32),
}
USER_FACES = (
    BUNDLED, "font/boogaloo.ttf", "font/krabuler.ttf", "font/pequena.ttf", "font/armalite.ttf",
)
RETAINED_UI = "Meydän PORTUGUÊS ESPAÑOL + / −"
GALLERY_ARROWS = "▼▾"


@dataclass(frozen=True)
class Release:
    archive: str
    url: str
    checksum: str
    member: str
    member_checksum: str
    license: str
    ranges: tuple = ()

    @property
    def font(self):
        return "font/vnr/" + self.member.rsplit("/", 1)[-1]


RELEASES = {
    "ko": Release(
        "Korean.zip", BASE + "noto-cjk/releases/download/Sans2.004/17_NotoSansKR.zip",
        "ac7eeb4e2b0d41de8ff31b2d6e1e2a41caf253fd5cefb380bfa1f40f1747b612",
        "NotoSansKR-Regular.otf",
        "69975a0ac8472717870aefeab0a4d52739308d90856b9955313b2ad5e0148d68",
        "LICENSE",
    ),
    "th": Release(
        "Thai.zip", BASE + "thai/releases/download/NotoSansThaiLooped-v2.000/NotoSansThaiLooped-v2.000.zip",
        "d82d9a0d4f7b453d6eda8b3e10be680b0265138f610e91e4f5e887222f8bdb79",
        "NotoSansThaiLooped/hinted/ttf/NotoSansThaiLooped-Regular.ttf",
        "9726ca7f61a25fbbb6ed0e37a8aa2f20f59a4b06303f9de2cceb6a523c8d0a7d",
        "OFL.txt", ((0x0E00, 0x0E7F),),
    ),
    "hi": Release(
        "Devanagari.zip", BASE + "devanagari/releases/download/NotoSansDevanagari-v2.007/NotoSansDevanagari-v2.007.zip",
        "820c7da45b1e63562cb41c0a8cac5d9a4202312043a3a040ed1325857ef469b1",
        "NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Regular.ttf",
        "4e3c66638958c3e2ab5d37f47a8deb89fffeb7be9985c665a519bbc7ba762313",
        "OFL.txt", ((0x0900, 0x097F), (0x1CD0, 0x1CFF), (0xA8E0, 0xA8FF)),
    ),
}

GROUPS = {"stranded_vnr_" + locale: (release.font, release.ranges)
          for locale, release in RELEASES.items() if release.ranges}


def require(value, message):
    if not value:
        raise ValueError(message)


def exact(data, checksum, filename):
    require(sha256(data).hexdigest() == checksum, f"Wrong SHA-256 for {filename}")
    return data


def release_zip(release, fetch=False):
    path = CACHE / release.archive
    if not path.is_file():
        require(fetch, "Missing font inputs. Run python3 -B tools/renpy_fonts.py --fetch")
        CACHE.mkdir(parents=True, exist_ok=True)
        with urlopen(release.url, timeout=120) as response:
            data = exact(response.read(), release.checksum, release.url)
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as temp:
            temp.write(data)
        Path(temp.name).replace(path)
    return exact(path.read_bytes(), release.checksum, path)


def main_font(locale):
    if locale == "ja":
        return JAPANESE
    release = RELEASES.get(locale)
    if release is None:
        return BUNDLED
    return "stranded_vnr_" + locale if release.ranges else release.font


def visible_text(text, identifier=None):
    # These formatting fields are consumed by Ren'Py/Python before display.
    if identifier == "literal:game/screens_navigation.rpy:299:66":
        text = re.sub(r"%[ABdYHM]", "", text)
    return CONTROL.sub(
        lambda match: match[0][0] if match[0] in ("[[", "{{", "%%")
        else match[0] if match[0].startswith(("https://", "http://")) else "",
        text,
    )


def codepoints(text):
    return {ord(char) for char in text if category(char)[0] != "C"}


def codepoint_names(chars):
    return [f"U+{char:04X} {name(chr(char), 'UNNAMED')}" for char in sorted(chars)]


def load_fonts(archive, prefix):
    from fontTools.ttLib import TTFont

    binary = {path.removeprefix(prefix): archive.read(path) for path in archive.namelist()
              if path.startswith(prefix + "font/") and path.endswith((".ttf", ".otf"))}
    payload, sources = {}, {}
    for locale, release in RELEASES.items():
        with ZipFile(BytesIO(release_zip(release))) as fonts:
            binary[release.font] = exact(fonts.read(release.member), release.member_checksum, release.member)
            notice = release.font.rsplit(".", 1)[0] + "-OFL.txt"
            payload["game/" + release.font] = binary[release.font]
            payload["game/" + notice] = fonts.read(release.license)
            require(b"SIL Open Font License" in payload["game/" + notice], f"Missing OFL notice for {locale}")
            sources[locale] = {"url": release.url, "archiveSHA256": release.checksum,
                               "font": release.font, "license": notice}
    faces = {path: TTFont(BytesIO(data), fontNumber=0) for path, data in binary.items()}
    info = {}
    for path, face in faces.items():
        hhea, os2 = face["hhea"], face["OS/2"]
        info[path] = {
            "name": face["name"].getDebugName(4),
            "version": face["name"].getDebugName(5),
            "sha256": sha256(binary[path]).hexdigest(),
            "faceIndex": 0,  # The bundled Ren'Py defaults to index 0 without an @ prefix.
            "unitsPerEm": face["head"].unitsPerEm,
            "ascender": hhea.ascent, "descender": hhea.descent, "lineGap": hhea.lineGap,
            "typoAscender": os2.sTypoAscender, "typoDescender": os2.sTypoDescender,
            "spaceAdvance": face["hmtx"][face.getBestCmap()[0x20]][0],
            "layoutTables": [table for table in ("GSUB", "GPOS", "GDEF") if table in face],
        }
    return faces, payload, sources, info


def font_coverage(archive, prefix, translations, uppercased_ids):
    import fontTools
    from fontTools.pens.boundsPen import BoundsPen

    faces, payload, sources, info = load_fonts(archive, prefix)
    cmaps = {path: {code: glyph for code, glyph in face.getBestCmap().items() if glyph != ".notdef"}
             for path, face in faces.items()}
    outlines = {path: face.getGlyphSet() for path, face in faces.items()}

    @lru_cache(maxsize=None)
    def usable(font, point):
        glyph = cmaps[font].get(point)
        if glyph is None:
            return False
        if category(chr(point))[0] == "Z":
            return faces[font]["hmtx"][glyph][0] > 0
        glyphs = outlines[font]
        pen = BoundsPen(glyphs)
        glyphs[glyph].draw(pen)
        return pen.bounds is not None

    def missing(font, points):
        return {point for point in points if not usable(font, point)}

    arrow_points = codepoints(GALLERY_ARROWS)
    require(not missing(BUNDLED, arrow_points), "Bundled gallery symbol coverage changed")
    results = {}
    for locale, targets in translations.items():
        visible = {key: visible_text(value, key) for key, value in targets.items()}
        all_text = "".join(visible.values())
        transformed = "".join(visible[key].upper() for key in uppercased_ids)
        chars = codepoints(all_text + transformed + RETAINED_UI) | set(range(0x20, 0x7F))
        original = JAPANESE if locale in ("ja", "ko") else BUNDLED
        main = main_font(locale)
        allowed = [path for path in USER_FACES if not missing(path, chars)]
        for role, (identifier, current, size) in SLOTS.items():
            require(identifier in visible, f"Missing font role text {identifier}")

        def add(role, required, selected, current, size):
            if selected in GROUPS:
                primary, ranges = GROUPS[selected]
                primary_chars = {c for c in required if any(lo <= c <= hi for lo, hi in ranges)}
                assignments = [(primary, primary_chars), (BUNDLED, required - primary_chars)]
            else:
                assignments = [(selected, required)]
            for font, point_set in assignments:
                absent = missing(font, point_set)
                require(not absent, f"{locale}/{role} missing {codepoint_names(absent)} in {font}")
                require(info[font]["spaceAdvance"] > 0, f"No space advance in {font}")
            return {"font": selected, "sizePx": size, "required": len(required),
                    "originalMissing": codepoint_names(missing(current, required)),
                    "assigned": {font: len(point_set) for font, point_set in assignments}}

        roles = {role: add(role, chars, main, original, size)
                 for role, size in (("dialogue", 42), ("speaker", 70), ("interface", 46))}
        for role, (identifier, current, size) in SLOTS.items():
            required = codepoints(visible[identifier])
            selected = main if missing(current, required) else current
            roles[role] = add(role, required, selected, current, size)
        results[locale] = {
            "records": len(targets),
            "charactersIncludingDynamicASCII": len(chars),
            "originalMissing": codepoint_names(missing(original, chars)),
            "bundledMissingCounts": {path: len(missing(path, chars)) for path in cmaps
                                     if not path.startswith("font/vnr/")},
            "formatControls": codepoint_names({ord(c) for c in all_text if category(c) == "Cf"}),
            "compatiblePreferenceFonts": allowed, "roles": roles,
        }

    report = {
        "status": "passed-static", "fontTools": fontTools.__version__,
        "coverageScope": "Audited text, uppercase quick-menu text, retained UI literals and printable ASCII for dynamic English names, numbers and punctuation. Font-button alternatives require full corpus coverage.",
        "galleryArrowFont": BUNDLED,
        "composition": {alias: {"font": font, "ranges": ranges, "otherwise": BUNDLED}
                        for alias, (font, ranges) in GROUPS.items()},
        "sources": sources, "fonts": info, "locales": results,
        "inGameShapingAndLayout": "not-run",
    }
    return payload, report


if __name__ == "__main__":
    if sys.argv[1:] != ["--fetch"]:
        raise SystemExit("Usage: python3 -B tools/renpy_fonts.py --fetch")
    try:
        for item in RELEASES.values():
            release_zip(item, fetch=True)
            print(f"Verified {item.archive}")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
