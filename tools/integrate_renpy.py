#!/usr/bin/env python3
"""Generate a text-only Ren'Py overlay from the audited Stranded 0.5.2 exports."""
import argparse
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tempfile
import textwrap
from zipfile import ZipFile

from inventory_text import ROOT, ZIP, lex_strings, say_value
from renpy_fonts import BUNDLED, GROUPS, SLOTS, font_coverage, main_font
from rpyc_data import read_rpa, read_script

INVENTORY = ROOT / "source-inventory"
PATCH_VERSION = "1.0.2"
OUTPUT = ROOT / f"dist/stranded-0.5.2-renpy-text-{PATCH_VERSION}"
LANGUAGE_LAYOUT = "game/vnr_language_preferences.rpy"
UI_LAYOUT = "game/vnr_ui_layout.rpy"
AUDIT = ROOT / "localization/editorial-audit/summary.json"
SOURCE = ROOT / "extracted/text"
DIALOGUE = {"dialogue", "narration"}
LOCALES = {
    "es": "Spanish (Spain)", "ja": "Japanese", "de": "German", "ko": "Korean",
    "fr": "French", "tr": "Turkish", "pl": "Polish", "it": "Italian", "th": "Thai",
    "vi": "Vietnamese", "id": "Indonesian", "uk": "Ukrainian", "ar": "Arabic",
    "cs": "Czech", "hu": "Hungarian", "nl": "Dutch", "fa": "Persian",
    "ro": "Romanian", "hi": "Hindi", "fil": "Filipino", "el": "Greek",
    "sr": "Serbian (Cyrillic)", "sw": "Swahili", "he": "Hebrew",
}


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    value: str


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    result = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def records(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def language(locale):
    return "vnr_" + locale


def rpy_quote(value):
    # Ren'Py's lexer folds consecutive ordinary ASCII spaces in script strings.
    encoded = "".join(
        {"\\": "\\\\", '"': '\\"', "\n": "\\n"}.get(char, f"\\u{ord(char):04x}" if ord(char) < 32 else char)
        for char in value
    )
    encoded = re.sub(r" {2,}", lambda match: r"\u0020" * len(match[0]), encoded)
    literal = '"' + encoded + '"'
    check(say_value(literal) == value, f"Ren'Py string serialization changed text {value[:80]!r}")
    check(ast.literal_eval(literal) == value, f"Ren'Py string table serialization changed text {value[:80]!r}")
    return literal


def py_quote(value):
    return json.dumps(value, ensure_ascii=False)


def line_offsets(source):
    return [0, *(m.end() for m in re.finditer("\n", source))]


def bounds(source, offsets, row):
    start = offsets[row["line"] - 1] + row["column"] - 1
    end = offsets[row["endLine"] - 1] + row["endColumn"] - 1
    check(source[start:end] == row["literal"], f"Source span changed: {row['id']}")
    return start, end


def apply_edits(source, edits, path):
    result = []
    undo = []
    end = size = 0
    for edit in sorted(edits, key=lambda x: (x.start, x.end)):
        check(end <= edit.start <= edit.end <= len(source), f"Overlapping edits in {path}")
        unchanged = source[end:edit.start]
        result.extend((unchanged, edit.value))
        size += len(unchanged)
        undo.append((size, size + len(edit.value), source[edit.start:edit.end]))
        size += len(edit.value)
        end = edit.end
    result.append(source[end:])
    patched = "".join(result)
    unpatched = patched
    for start, stop, old in reversed(undo):
        unpatched = unpatched[:start] + old + unpatched[stop:]
    check(unpatched == source, f"Protected source changed outside listed edits in {path}")
    return patched


def anchor(source, old, new):
    check(source.count(old) == 1, f"Unexpected source anchor: {old[:120]!r}")
    start = source.index(old)
    return Edit(start, start + len(old), new)


def context_key(row):
    return "{#vnr-" + digest(row["id"].encode())[:16] + "}"


def append_tag(row, tag):
    literal = row["literal"]
    delimiter = literal[-1] * (3 if literal.endswith(literal[-1] * 3) else 1)
    tagged = literal[:-len(delimiter)] + tag + delimiter
    check(ast.literal_eval(tagged) == row["source"] + tag, f"Unexpected Python literal: {row['id']}")
    return tagged


def catalog_entries():
    entries = []
    for locale, label in LOCALES.items():
        font = main_font(locale)
        entries.append({
            "code": language(locale), "label": label, "translator": "VN Revival",
            "font_1": font, "font_2": font, "font_3": font, "translated_through_chapter": 5,
        })
    return entries


def compatibility_edits(path, source):
    if path == "game/gui.rpy":
        return [
            anchor(source, expression, f"stranded_vnr_user_font({expression})")
            for expression in (
                'gui.preference("font_1", "font/boogaloo.ttf")',
                'gui.preference("font_2", "font/ccwild.ttf")',
                'gui.preference("font_3", "font/armalite.ttf")',
            )
        ]
    if path == "game/Background.rpy":
        return [anchor(source, 'font="font/armalite.ttf", size=100',
                       'style="stranded_vnr_credits", size=100')]
    if path == "game/sandbox.rpy":
        return [
            anchor(source, 'what_font="font/PressStart2P.ttf", what_size=32',
                   'what_style="stranded_vnr_eightbit", what_size=32'),
            anchor(source, 'size=32, font="font/PressStart2P.ttf"',
                   'size=32, style="stranded_vnr_continue"'),
        ]
    if path == "game/state-tl.rpy":
        old = "\n]\n\ndefine langlist = ["
        addition = "\n".join("    " + py_quote(e) + "," for e in catalog_entries())
        return [anchor(source, old, "\n" + addition + old)]
    if path == "game/gallery.rpy":
        arrow = ('text ("▼" if selected_language_code == row["code"] else "▾"):\n'
                 '                                                        font ')
        return [
            anchor(source, 'text item["title"]:', 'text stranded_vnr_gallery_caption(item["title"]):'),
            anchor(source, arrow + 'gui.text_font',
                   arrow + f'({py_quote(BUNDLED)} if preferences.language in _stranded_vnr_languages else gui.text_font)'),
        ]
    if path == "game/screens_preferences.rpy":
        old = '                cols 3\n                for (lang, displaylang, font_1, font_2, font_3) in langlist:'
        new = ('                cols 3\n                ysize 190\n                mousewheel True\n'
               '                draggable True\n                scrollbars "vertical"\n'
               '                for (lang, displaylang, font_1, font_2, font_3) in langlist:')
        edits = [anchor(source, old, new)]
        for match in re.finditer(r'^([ ]*)action gui.SetPreference\("font_[13]", ("font/[^"]+")\)$', source, re.M):
            indent, font = match.groups()
            edits.append(Edit(match.end(), match.end(), f"\n{indent}sensitive stranded_vnr_font_compatible({font})"))
        check(len(edits) == 8, "Unexpected font preference buttons")
        return edits
    if path == "game/screens_system.rpy":
        old = '            grid 2 4:\n                xalign 0.5'
        new = ('            vpgrid:\n                cols 2\n                xalign 0.5\n'
               '                xsize 1120\n                ysize 720\n                mousewheel True\n'
               '                draggable True\n                scrollbars "vertical"')
        return [anchor(source, old, new)]
    if path == "game/system.rpy":
        old = 'translated_units += sum(bool(translations.get(text)) for text in group_source["strings"])'
        new = ('translated_units += sum(bool(translations.get(text) or translations.get(stranded_vnr_original(text)))\n'
               '                                for text in group_source["strings"])')
        return [anchor(source, old, new)]
    return []


def bootstrap(captions, report):
    data = py_quote(captions)
    languages = py_quote([language(locale) for locale in LOCALES])
    code = (
        '# Shared text routing for the Stranded 0.5.2 VN Revival overlay.\n'
        'init -10 python:\n'
        '    import re as _stranded_vnr_re\n'
        f'    _stranded_vnr_languages = frozenset({languages})\n'
        f'    _stranded_vnr_captions = {data}\n'
        '    _stranded_vnr_suffix = _stranded_vnr_re.compile(r"\\{#vnr-[0-9a-f]{16}\\}$")\n'
        '\n'
        '    def stranded_vnr_original(value):\n'
        '        return _stranded_vnr_suffix.sub("", value)\n'
        '\n'
        '    def stranded_vnr_key(value):\n'
        '        if renpy.game.preferences.language in _stranded_vnr_languages:\n'
        '            return value\n'
        '        return stranded_vnr_original(value)\n'
        '\n'
        '    def stranded_vnr_gallery_caption(title):\n'
        '        if renpy.game.preferences.language in _stranded_vnr_languages:\n'
        '            return title + _stranded_vnr_captions.get(title, "")\n'
        '        return title\n'
        '\n'
        '    def stranded_vnr_immediate(value, legacy_translate=True):\n'
        '        if renpy.game.preferences.language in _stranded_vnr_languages:\n'
        '            return stranded_vnr_original(renpy.translate_string(value))\n'
        '        original = stranded_vnr_original(value)\n'
        '        return renpy.translate_string(original) if legacy_translate else original\n'
    )
    profiles = {
        language(locale): [main_font(locale), *data["compatiblePreferenceFonts"]]
        for locale, data in report["locales"].items()
    }
    code += (
        f'\n    _stranded_vnr_font_profiles = {py_quote(profiles)}\n'
        '\n'
        '    def stranded_vnr_font_compatible(font):\n'
        '        profile = _stranded_vnr_font_profiles.get(renpy.game.preferences.language)\n'
        '        return profile is None or font in profile\n'
        '\n'
        '    def stranded_vnr_user_font(font):\n'
        '        if stranded_vnr_font_compatible(font):\n'
        '            return font\n'
        '        return _stranded_vnr_font_profiles[renpy.game.preferences.language][0]\n'
    )
    for alias, (font, ranges) in GROUPS.items():
        group = "FontGroup()" + "".join(f".add({py_quote(font)}, {lo:#x}, {hi:#x})" for lo, hi in ranges)
        code += f'\n    config.font_name_map[{py_quote(alias)}] = {group}.add({py_quote(BUNDLED)}, None, None)\n'
    for role, (_, original, _) in SLOTS.items():
        parent = "say_dialogue" if role == "eightbit" else "default"
        code += f"\nstyle stranded_vnr_{role} is {parent}:\n    font {py_quote(original)}\n"
        for locale, data in report["locales"].items():
            font = data["roles"][role]["font"]
            if font != original:
                code += f"\ntranslate {language(locale)} style stranded_vnr_{role}:\n    font {py_quote(font)}\n"
    return code


def patch_loose(path, source, rows, keys):
    offsets = line_offsets(source)
    changes = compatibility_edits(path, source)
    for row in rows:
        start, stop = bounds(source, offsets, row)
        if row["id"] not in keys or row["role"] in DIALOGUE | {"choice", "display-key"}:
            continue
        tag = context_key(row)
        token = append_tag(row, tag)
        prefix = source[offsets[row["line"] - 1]:start]
        immediate = re.search(r"(?<![\w.])__\(\s*$", prefix)
        if immediate:
            changes.append(Edit(offsets[row["line"] - 1] + immediate.start(), stop,
                                f"stranded_vnr_immediate(_({token})"))
        elif row["id"] == "literal:game/system.rpy:2186:24":
            check(source[stop:].startswith(".format("), "Countdown format consumer changed")
            changes.append(Edit(start, stop, f"stranded_vnr_immediate(_({token}), False)"))
        elif "{#" in row["source"]:
            # Existing locales can register the original, already tagged key.
            check(re.search(r"(?<![\w.])_\($", prefix) and source[stop:].startswith(")"),
                  f"Unexpected tagged-string consumer: {row['id']}")
            changes.append(Edit(start - 2, stop + 1, f"stranded_vnr_key(_({token}))"))
        else:
            changes.append(Edit(start, stop, token))
    return apply_edits(source, changes, path)


def language_layout_override(preferences):
    # Register the shared screen after its original definition. Adding one file
    # lets the same installer update a clean game or an installed 1.0.0 patch.
    _, marker, remainder = preferences.partition("screen pref_screen_language():\n")
    body, next_screen, _ = remainder.partition("\nscreen pref_screen_general():\n")
    check(marker and next_screen, "Missing language preferences screen boundary")
    status_row = (
        r'        button:\n            xfill True ysize 75\n'
        r'            hover_background "#ffffff20"\n'
        r'            text (_\("Translation Status[^\n]*\))\n'
        r'            hbox:\n                xpos 500\n'
        r'                button:\n                    xminimum 30 ysize 64\n'
    )
    body, count = re.subn(status_row, (
        '        button:\n            xfill True yminimum 75\n'
        '            hover_background "#ffffff20"\n'
        '            hbox:\n                spacing 24\n'
        r'                text \1:' '\n'
        '                    xmaximum 440\n                    yalign 0.5\n'
        '                button:\n                    xminimum 30 yminimum 64\n'
        '                    yalign 0.5\n'
    ), body)
    check(count == 1, "Unexpected translation status row layout")
    return "init offset = 1\n\n" + marker + body


def screen_parts(source, name):
    match = re.search(rf"^screen {name}\([^\n]*\):\n((?:^[ \t]+[^\n]*\n|^\n)+)", source, re.M)
    check(match is not None, f"Missing screen {name}")
    return match[0][:match.start(1) - match.start()], match[1].rstrip("\n") + "\n"


def ui_layout_override(scripts):
    navigation = scripts["game/screens_navigation.rpy"]
    preferences = scripts["game/screens_preferences.rpy"]
    screens = scripts["game/screens.rpy"]
    system = scripts["game/screens_system.rpy"]
    patched = "preferences.language in _stranded_vnr_languages"
    rtl = 'preferences.language in ("vnr_ar", "vnr_fa", "vnr_he")'
    sections = [
        'init offset = 2\n\n'
        'transform stranded_vnr_fit_label(width, height):\n'
        '    xysize (width, height)\n'
        '    fit "scale-down"\n'
        '    align (0.5, 0.5)\n'
    ]

    header, original = screen_parts(navigation, "navigation")
    size = ('    $ nav_count = 6 + 2 * int(not main_menu) + int(bool(_in_replay)) + int(bool(renpy.variant("pc")))\n'
            '    $ nav_width = min(200, (config.screen_width - 40 - 10 * (nav_count - 1)) // nav_count)\n')
    fitted, count = re.subn(r"^( +)button:$",
                           r"\1button:\n\1    xysize (nav_width, 80)", original, flags=re.M)
    check(count == 10, "Unexpected navigation control inventory")
    fitted, count = re.subn(
        r'^( +)text (.+?) xalign 0\.5 yalign 0\.5(?: yoffset -4)?$',
        r'\1text \2:\n\1    size 34\n\1    xmaximum nav_width - 20\n'
        r'\1    textalign 0.5\n\1    at stranded_vnr_fit_label(nav_width - 20, 60)',
        fitted, flags=re.M)
    check(count == 10, "Unexpected navigation label inventory")
    # style_prefix belongs to the screen and remains in scope across either branch.
    prefix = '    style_prefix "navi"\n'
    check(original.startswith(prefix), "Missing navigation style prefix")
    sections.append(header + prefix + f"    if {patched}:\n"
                    + textwrap.indent(size + fitted.removeprefix(prefix), "    ")
                    + "    else:\n" + textwrap.indent(original.removeprefix(prefix), "    "))

    header, original = screen_parts(preferences, "pref_navigation")
    fitted, count = re.subn(
        r'^( +)text (.+?) xalign 0\.5 yalign 0\.5$',
        r'\1text \2:\n\1    size 40\n\1    xmaximum 268\n\1    textalign 0.5\n'
        r'\1    at stranded_vnr_fit_label(268, 124)',
        original, flags=re.M)
    check(count == 4, "Unexpected settings tab label inventory")
    prefix = '    style_prefix "pref_navigation"\n'
    check(original.startswith(prefix), "Missing settings tab style prefix")
    sections.append(header + prefix + f"    if {patched}:\n"
                    + textwrap.indent(fitted.removeprefix(prefix), "    ")
                    + "    else:\n" + textwrap.indent(original.removeprefix(prefix), "    "))

    header, original = screen_parts(navigation, "quick_menu")
    prefix = "    zorder 100\n\n    if quick_menu:\n"
    check(original.startswith(prefix), "Missing quick menu visibility guard")
    original_controls = original.removeprefix(prefix)
    controls = ['        hbox:\n            style_prefix "quick"\n'
                '            xalign 0.5\n            yalign 1.0\n'
                '            yoffset -8\n            spacing 6\n'
                '            $ quick_width = (config.screen_width - 72 - 8 * 6) // 9\n']
    entries = re.findall(r'^ +textbutton (.+?) (hover_sound .+)$', original_controls, re.M)
    check(len(entries) == 9, "Unexpected quick menu control inventory")
    for caption, properties in entries:
        for key, localized in (("Q.Save", "Agad na i-save"), ("Q.Load", "Agad na i-load")):
            if f'"{key}{{' in caption:
                caption = f'("{localized.upper()}" if preferences.language == "vnr_fil" else {caption})'
        controls.append(f'            button {properties}:\n'
                        '                xysize (quick_width, 66)\n'
                        f'                text {caption}:\n'
                        '                    style "quick_button_text"\n'
                        '                    size 27\n'
                        '                    xmaximum quick_width - 16\n'
                        '                    textalign 0.5\n'
                        '                    insensitive_color "#ccd9d4"\n'
                        '                    outlines [(2, "#141916", 0, 0)]\n'
                        '                    at stranded_vnr_fit_label(quick_width - 16, 58)\n')
    sections.append(header + prefix + f"        if {patched}:\n"
                    + textwrap.indent("".join(controls), "    ")
                    + "        else:\n" + textwrap.indent(original_controls, "    "))

    header, body = screen_parts(screens, "say")
    check(body.count('        id "window"\n') == 1, "Missing dialogue window")
    body = body.replace('        id "window"\n',
                        f'        id "window"\n        yoffset (-58 if {patched} and quick_menu else 0)\n')
    body, count = re.subn(
        r'^( +)(text what id "what"(?: at untranslated_fallback_text)?)$',
        rf'\1\2 textalign (1.0 if {rtl} else style.say_dialogue.text_align)', body, flags=re.M)
    check(count == 2, "Unexpected dialogue text bindings")
    sections.append(header + body)

    header, body = screen_parts(preferences, "preferences")
    alignment = f"(1.0 if {rtl} else 0.0)"
    body, count = re.subn(
        r"^( +)text pref_tooltip$",
        rf"\1text pref_tooltip:\n\1    xalign {alignment}\n\1    textalign {alignment}",
        body, flags=re.M)
    check(count == 1, "Missing preferences tooltip")
    sections.append(header + body)

    header, body = screen_parts(system, "confirm")
    check(body.count("label _(message):") == 1, "Missing confirmation prompt")
    quit_text = '"هل أنت متأكد من أنك تريد الخروج؟"'
    condition = 'preferences.language == "vnr_ar" and message == "Are you sure you want to quit?"'
    sections.append(header + body.replace("label _(message):",
                    f"label ({quit_text} if {condition} else _(message)):"))
    return "\n".join(sections)


def unpack_compiled(archive, prefix, rows):
    name = "multitouch_common.rpy"
    compiled = read_rpa(archive.read(prefix + "archive.rpa"))[name + "c"]
    expected = json.loads((INVENTORY / "compiled-only.json").read_text())[name]
    check(digest(compiled) == expected["sha256"], "Compiled-only source changed")
    _, nodes = read_script(compiled, slot=1)
    check([type(node).__name__ for node in nodes] == ["Init", "Init", "Init", "EarlyPython", "Init", "Return"],
          "Unexpected compiled-only script structure")
    output = []
    bound = set()
    for node, snapshot in zip(nodes[:-1], expected["pythonBlocks"]):
        early = type(node).__name__ == "EarlyPython"
        if not early:
            check(len(node.block) == 1 and type(node.block[0]).__name__ == "Python", "Unexpected init block")
        statement = node if early else node.block[0]
        body = statement.code.state[1]
        check(node.linenumber == snapshot["originLine"] and body == snapshot["source"], "Compiled code body changed")
        offsets = line_offsets(body)
        edits = []
        for row in rows:
            for origin, line in row["context"]["codeLocations"]:
                if origin != node.linenumber:
                    continue
                hits = [tok for tok,value,_ in lex_strings(body) if tok.start[0] == line and value == row["source"]]
                tok, = hits
                beg = offsets[tok.start[0] - 1] + tok.start[1]
                end = offsets[tok.end[0] - 1] + tok.end[1]
                check(body[end:].startswith(".format("), f"Unexpected compiled-only consumer {row['id']}")
                tag = py_quote(row["source"] + context_key(row))
                edits.append(Edit(beg, end, f"renpy.store.stranded_vnr_immediate({tag}, False)"))
                bound.add(row["id"])
        rendered = textwrap.dedent(apply_edits(body, edits, name)).strip("\n")
        ast.parse(rendered)
        store = getattr(statement, "store", None)
        check(store is None or store == "store.myconfig", "Unexpected compiled-only Python store")
        block = "python early" if early else f"init {node.priority} python"
        if store:
            block += " in " + store.removeprefix("store.")
        output.append(block + ":\n" + textwrap.indent(rendered, "    ") + "\n")
    check(bound == {row["id"] for row in rows}, "Incomplete compiled-only text binding")
    return "\n".join(output)


def source_data():
    manifest = json.loads((INVENTORY / "manifest.json").read_text())
    rows = records(INVENTORY / "display-text.jsonl")
    by_id = {row["id"]: row for row in rows}
    check(len(by_id) == len(rows) == manifest["displayOccurrences"] == 7536, "Unexpected source coverage")
    protected = {row["id"]: row for row in records(INVENTORY / "preserve-exactly.jsonl")}
    check(len(protected) == manifest["protectedOccurrences"] == 7846, "Unexpected protected coverage")
    audit = json.loads(AUDIT.read_text())
    check(set(audit["locales"]) == LOCALES.keys(), "Wrong audited locale set")
    translations = {}
    for locale in LOCALES:
        path = ROOT / "localization/game-text" / f"{locale}.jsonl"
        check(digest_file(path) == audit["locales"][locale]["sha256"], f"Translation differs from audit: {locale}")
        items = records(path)
        check([item["id"] for item in items] == list(by_id), f"Wrong occurrence order for {locale}")
        translations[locale] = {item["id"]: item["text"] for item in items}
    format_id = "literal:game/screens_navigation.rpy:299:66"
    expected = Counter(re.findall(r"%[A-Za-z%]", by_id[format_id]["source"]))
    for locale, targets in translations.items():
        check(Counter(re.findall(r"%[A-Za-z%]", targets[format_id])) == expected,
              f"Save timestamp directives changed for {locale}")
    return manifest, by_id, protected, translations


def generate(directory):
    manifest, source, protected, translations = source_data()
    check(digest_file(ZIP) == manifest["archiveSHA256"], "Wrong macOS archive version")
    groups = defaultdict(list)
    for row in source.values():
        groups[row["path"]].append(row)
    loose = {}
    for path, info in manifest["looseSourceFiles"].items():
        data = (SOURCE / path.removeprefix("game/")).read_bytes()
        check(digest(data) == info["sourceSHA256"], f"Loose source changed: {path}")
        loose[path] = data.decode("utf-8-sig")
    line_offsets_by_path = {path: line_offsets(text) for path,text in loose.items()}
    for row in protected.values():
        if "literal" in row:
            text = loose[row["path"]]
            bounds(text, line_offsets_by_path[row["path"]], row)
    keys = {}
    captions = {}
    dialogues = {}
    uppercased_ids = []
    for row in source.values():
        key = row["id"]
        if row["role"] in DIALOGUE:
            text = loose[row["path"]]
            offsets = line_offsets_by_path[row["path"]]
            start, stop = bounds(text, offsets, row)
            prefix = text[offsets[row["line"] - 1]:start].lstrip()
            end = text.find("\n", stop)
            suffix = text[stop:end if end != -1 else len(text)].rstrip()
            check(prefix.strip() == (row["context"]["speaker"] or ""), f"Unhandled say statement {key}")
            check(not suffix or suffix.lstrip().startswith(("with ", "#")), f"Unexpected say suffix {key}")
            dialogues[key] = (prefix, suffix, row["context"]["nativeId"])
        elif row["role"] == "choice":
            keys[key] = row["source"]
        elif row["source"]:
            keys[key] = row["source"] + context_key(row)
            if row["path"] == "game/screens_navigation.rpy":
                text = loose[row["path"]]
                _, stop = bounds(text, line_offsets_by_path[row["path"]], row)
                if text.startswith(").upper()", stop):
                    uppercased_ids.append(key)
        else:
            check(all(translations[loc][key] == "" for loc in LOCALES), f"Empty source default changed: {key}")
        if row["role"] == "display-key":
            registration = protected[row["context"]["registrationId"]]
            check(registration["source"] == row["source"] and row["source"] not in captions,
                  f"Invalid gallery title binding: {key}")
            captions[row["source"]] = context_key(row)
    check(len({x[2] for x in dialogues.values()}) == len(dialogues) == 6321, "Incomplete native dialogue bindings")
    check(len(captions) == 150 and len(keys) == 1214, "Unexpected string coverage")
    check(len(uppercased_ids) == 9, "Quick-menu uppercase bindings changed")

    generated = {}
    for path, text in loose.items():
        modified = patch_loose(path, text, groups[path], keys)
        if text != modified:
            generated[path] = modified
    archive = ZipFile(ZIP)
    with archive:
        archive_member, = [path for path in archive.namelist() if path.endswith("/game/archive.rpa")]
        prefix = archive_member.removesuffix("archive.rpa")
        font_assets, font_report = font_coverage(archive, prefix, translations, uppercased_ids)
        compiled_path = "game/multitouch_common.rpy"
        generated[compiled_path] = unpack_compiled(archive, prefix, groups[compiled_path])
    generated["game/zz_vnr_text_bridge.rpy"] = bootstrap(captions, font_report)
    generated[LANGUAGE_LAYOUT] = language_layout_override(
        generated["game/screens_preferences.rpy"]
    )
    generated[UI_LAYOUT] = ui_layout_override(generated)

    for locale, targets in translations.items():
        lang = language(locale)
        string_counts = {}
        emitted = set()
        for path, rows in groups.items():
            body = []
            strings = {}
            for row in rows:
                key = row["id"]
                target = targets[key]
                if key in dialogues:
                    pre, post, native = dialogues[key]
                    statement = pre + rpy_quote(target) + post
                    body.append(f"translate {lang} {native}:\n    {statement}\n")
                elif key in keys:
                    old = keys[key]
                    prev = string_counts.setdefault(old, target)
                    check(prev == target, f"{locale}: conflicting native string key {old!r}")
                    if old not in strings:
                        strings[old] = target
            if strings:
                # A repeated menu key is installed once per language, even across source files.
                entries = []
                for old, target in strings.items():
                    if old not in emitted:
                        entries.append(f"    old {rpy_quote(old)}\n    new {rpy_quote(target)}\n")
                        emitted.add(old)
                if entries:
                    body.append(f"translate {lang} strings:\n" + "\n".join(entries))
            if body:
                name = path.removeprefix("game/")
                generated[f"game/tl/{lang}/{name}"] = "\n".join(body) + "\n"
        check(len(emitted) == len(set(keys.values())), f"Missing string key for {locale}")

    for path, contents in generated.items():
        dest = directory / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(contents, encoding="utf-8")
    for path, binary in font_assets.items():
        dest = directory / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(binary)
    font_report["sourceArchiveSHA256"] = manifest["archiveSHA256"]
    font_report["auditSHA256"] = digest_file(AUDIT)
    (directory / "font-coverage.json").write_text(json.dumps(font_report, ensure_ascii=False, indent=2) + "\n")
    metadata = {
        "game": "Stranded", "version": "0.5.2", "platform": "macOS",
        "sourceArchiveSHA256": manifest["archiveSHA256"],
        "auditSHA256": digest_file(AUDIT),
        "displayOccurrences": len(source), "protectedSourceOccurrences": len(protected),
        "nativeDialogueOccurrences": len(dialogues), "interfaceAndChoiceOccurrences": len(keys),
        "uniqueStringKeys": len(set(keys.values())), "preservedEmptyDefaults": 1,
        "locales": {code: language(code) for code in LOCALES},
        "files": {path: digest_file(directory / path)
                  for path in sorted([*generated, *font_assets, "font-coverage.json"])},
        "fontStatus": "Full static glyph coverage; in-game shaping and layout not run.",
        "runtime": "Game and engine execution skipped.",
    }
    (directory / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")


def matches(expected, actual):
    expected_files = {p.relative_to(expected) for p in expected.rglob("*") if p.is_file()}
    actual_files = {p.relative_to(actual) for p in actual.rglob("*") if p.is_file()}
    return expected_files == actual_files and all(
        digest_file(expected / name) == digest_file(actual / name) for name in expected_files
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if args.verify:
        check(output.is_dir(), f"Missing overlay {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".renpy-text-", dir=output.parent) as temp:
        built = Path(temp) / "overlay"
        built.mkdir()
        generate(built)
        if output.exists():
            check(matches(built, output), f"Overlay differs from the generated result: {output}")
        else:
            built.rename(output)
    print(f"Verified Stranded 0.5.2 Ren'Py text overlay: {output}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit(str(error))
