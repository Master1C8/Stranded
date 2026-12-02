"""Create or verify the static Stranded 0.5.2 source-language inventory."""
import argparse
import ast
from bisect import bisect_right
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import tokenize
import warnings
from zipfile import ZipFile

from rpyc_data import read_rpa, read_script, walk

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / "Stranded-0.5.2-mac.zip"
RAW = ROOT / "extracted"
MAGIC = b"_2026-08-05"
MARKER = re.compile(r"(?<![\w.])(___|__|_p|_)\s*\(\s*$")
KEY = re.compile(r"""["'](title|role|tooltip|description|caption|message)["']:\s*$""")
CONTROL = re.compile(
    r"\[\[|\{\{|\[\s*[A-Za-z_]\w*(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"|\{(?:[/#=][^{}/\n]*|[A-Za-z_][\w.-]*(?:=[^{}\n]*)?)\}|\{(?:\d*|[^{}]*:[^{}]*)\}"
    r"|(?<!%)%%|%(?:\([\w.]+\))?[#0+ .\d-]*[diouxXeEfFgGcrsa]"
    r"|https?://[^\s{}\[\]<>]+"
)
GALLERY_KEY_BEGIN = "bg_dataset = ["
GALLERY_KEY_END = 'default gallery_cg_kind ='
FIXED_SCREEN = {
    "NekoPanda", "Nathan", "Adjy", "Treble", "Flunky", "Rex Revon", "Zammu", "brandon pow",
    "Português", "Русский", "Español", "{size=-10}LA{/size}", "简体中文", "繁體中文",
    "Arky Rifz", "Mr. P. XIII", "Silyooor", "Chase", "Vorobei / ", "воробей", "Daro",
    "泡澡的inko", "DDB", "Ko-fi", "Boogaloo", "DejaVuSans", "Krabuler", "Pequena",
    "Armalite", "OpenDyslexic", "H", "S", "V", "10:00",
}
KEYWORDS = {"text", "textbutton", "label", "alt", "tooltip", "prompt"}
DEBUG_LINES = {
    "gallery.rpy": ("Dev Sprite Builder", "Layers", "Explicit", "No explicit definition selected.",
                    "No component expression found.",
                    "No layered images found."),
}
PACKS = ("SimplifiedChinese", "TraditionalChinese", "bulgarian", "portuguese", "russian", "spanish")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, context):
    if not condition:
        raise ValueError(context)


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def json_lines(rows):
    return b"".join((json.dumps(row, ensure_ascii=False) + "\n").encode() for row in rows)


def lex_strings(source):
    string_or_comment = re.compile(
        r"""\#[^\n]*|(?:(?<!\w)(?i:br|rb|fr|rf|r|u|b|f))?"""
        r"""(?P<quote>\x22{3}|\x27{3}|["'])(?:\\[\s\S]|(?!(?P=quote)|\\)[\s\S])*?(?P=quote)"""
    )
    starts = [0, *(m.end() for m in re.finditer("\n", source))]

    def location(offset):
        line = bisect_right(starts, offset)
        return line, offset - starts[line - 1]

    tokens = []
    for match in string_or_comment.finditer(source):
        if match["quote"] is None:
            continue
        raw = match[0]
        start, end = location(match.start()), location(match.end())
        line, _ = start
        prefix = source[starts[line - 1]:match.start()]
        token = tokenize.TokenInfo(tokenize.STRING, raw, start, end, "")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            warnings.simplefilter("ignore", SyntaxWarning)
            try:
                value = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                value = None
        tokens.append((token, value, prefix))
    return tokens


def say_value(literal):
    if literal.startswith("r"):
        return literal[2:-1]
    raw = re.sub(r"[ \n]+", " ", literal[1:-1])
    escaped = {"{": "{{", "[": "[[", "%": "%%", "n": "\n"}

    def replace(match):
        return chr(int(match[2], 16)) if match[2] else escaped.get(match[1], match[1])

    return re.sub(r"\\(u([0-9a-fA-F]{1,4})|.)", replace, raw)


def compiled_bindings(path, tokens, nodes):
    by_line = defaultdict(list)
    for token, _, prefix in tokens:
        by_line[token.start[0]].append((token, prefix))
    bound = {}
    for node in nodes:
        kind = type(node).__name__
        if kind == "TranslateSay":
            check(node.filename == path, f"Native filename mismatch for {node.identifier}")
            candidates = [token for token, _ in by_line[node.linenumber]
                          if say_value(token.string) == node.what]
            check(len(candidates) == 1, f"Dialogue match failed: {path}:{node.linenumber} {node.identifier}")
            token, = candidates
            speaker = getattr(node, "who", None)
            bound[token.start] = (
                f"say:{node.identifier}", "dialogue" if speaker else "narration",
                node.what, {"speaker": speaker, "nativeId": node.identifier,
                            "alternateId": getattr(node, "alternate", None)}
            )
        elif kind == "Menu":
            available = [(t, prefix) for t, _, prefix in tokens if t.start[0] > node.linenumber]
            cursor = 0
            for index, (value, condition, branch) in enumerate(node.items):
                first = branch[0].linenumber if branch else float("inf")
                matched = next(((i, token) for i, (token, prefix) in enumerate(available)
                                if i >= cursor and not prefix.strip() and token.start[0] <= first
                                and say_value(token.string) == value), None)
                check(matched is not None, f"Menu match failed: {path}:{node.linenumber} item {index}")
                cursor, token = matched[0] + 1, matched[1]
                check(token.start not in bound, f"Menu reuses an existing occurrence at {path}:{token.start}")
                bound[token.start] = (
                    f"choice:{path}:{node.linenumber}:{index + 1}", "choice", value,
                    {"menuLine": node.linenumber, "choiceIndex": index + 1,
                     "condition": str(condition), "firstBranchLine": None if not branch else first}
                )
        elif kind in {"Say", "Translate", "TranslateString"}:
            raise ValueError(f"Unhandled source AST kind {kind} in {path}")
    return bound


def range_for(lines, begin, end):
    lo, = [i for i, line in enumerate(lines, 1) if line.strip().startswith(begin)]
    hi, = [i for i, line in enumerate(lines, 1) if line.strip().startswith(end)]
    return range(lo, hi)


def classify(path, token, value, prefix, gallery_keys, music_metadata):
    filename = path.removeprefix("game/")
    line, column = token.start
    trimmed = prefix.strip()
    marker = MARKER.search(prefix)
    if filename == "gallery.rpy" and (
        trimmed == "g.button(" or (marker and trimmed.startswith("g.button("))
    ):
        return "preserve-exactly", "exact gallery button registration"
    if marker:
        if filename == "gallery.rpy" and line in gallery_keys:
            return "display-key", "gallery title also used to index g.buttons"
        if not value or not value.strip():
            return "preserve-exactly", "empty translation marker"
        if filename == "characters.rpy":
            return "speaker-label", "Character display name"
        if "renpy.input" in prefix:
            return "input-prompt", "Ren’Py name prompt"
        return "interface", f"Ren’Py {marker[1]} marker"
    if filename == "characters.rpy" and trimmed.endswith("Character("):
        return "preserve-exactly", "hidden speaker label or player-name interpolation"
    if filename in {"checkpoints.rpy", "system.rpy", "screens_help.rpy"} and KEY.search(prefix):
        match = KEY.search(prefix)
        if ((filename == "checkpoints.rpy" and match[1] == "title")
            or (filename == "screens_help.rpy" and match[1] == "role")
            or (filename == "system.rpy" and match[1] in {"title", "tooltip"} and value not in ("???", ""))):
            return "interface", f"data field for displayed {match[1]}"
    if filename == "musicroom.rpy" and line in music_metadata:
        position = music_metadata[line]
        if position == 2:
            return "interface", "music-room credit or attribution"
        return "preserve-exactly", "credited track title or artist"
    if filename == "gallery.rpy" and trimmed.endswith("interest="):
        return "interface", "character gallery interest"
    if filename == "Image.rpy" and re.match(r'^\(["\']', trimmed) and trimmed.endswith(","):
        return "interface", "gallery expression label downstream of its exact image ID"
    if filename == "chapter1.rpy" and re.match(r'^\$ unlock_persistent_flag\("[^"]+",\s*$', trimmed):
        return "interface", "notification passed separately from its persistent flag"
    if filename == "sandbox.rpy" and trimmed == "show text":
        return "developer-ui", "developer ending test overlay"
    if filename == "gallery.rpy" and trimmed == "text dev_sprite_builder_preview or":
        return "developer-ui", "developer sprite builder fallback"
    if any(trimmed == s or trimmed == s + " (" for s in KEYWORDS) or re.search(
        r"\b(?:Text|renpy\.input|renpy\.notify)\(\s*$", prefix
    ):
        if value in FIXED_SCREEN or value is None or not value or CONTROL.sub("", value).strip() in (
            "", "-", "/", "%", "<", ">", "+ / −", "???", "▸", "▼", "▾", "0 : 00", "{} : {}"
        ):
            return "preserve-exactly", "identifier, native name, glyph, or dynamic display format"
        if value in DEBUG_LINES.get(filename, ()):
            return "developer-ui", "developer-only sprite builder"
        return "interface", "unmarked text on a display statement"
    if filename == "options.rpy" and trimmed == "define config.name =":
        return "preserve-exactly", "official game title and config identity"
    return "preserve-exactly", "outside approved display fields; exact script baseline"


def music_positions(source, tokens):
    lines = source.splitlines()
    begin, = [i for i, line in enumerate(lines, 1) if line.strip() == "musicdict = {"]
    end = next(i for i in range(begin + 1, len(lines)) if lines[i - 1].strip() == "}")
    positions = {}
    index = None
    for token, _, prefix in tokens:
        line = token.start[0]
        if not begin < line < end:
            continue
        if prefix.strip() == "" and re.search(r":\s*\[", lines[line - 1][token.end[1]:]):
            index = 0
        elif index is not None and index < 3:
            positions[line] = index
            index += 1
    return positions


def extract_source(path, data, nodes):
    source = data.decode("utf-8-sig")
    tokens = lex_strings(source)
    native = compiled_bindings(path, tokens, nodes)
    gallery_keys = (range_for(source.splitlines(), GALLERY_KEY_BEGIN, GALLERY_KEY_END)
                    if path == "game/gallery.rpy" else ())
    music_metadata = music_positions(source, tokens) if path == "game/musicroom.rpy" else {}
    rows = []
    scope = None
    line_scopes = {}
    for number, line in enumerate(source.splitlines(), 1):
        match = re.match(r"^(label|screen)\s+([A-Za-z_][\w.]*)", line)
        if match:
            scope = match[2]
        line_scopes[number] = scope
    for token, value, prefix in tokens:
        line, col = token.start
        end_line, end_col = token.end
        identifier = f"literal:{path}:{line}:{col + 1}"
        context = {"scope": line_scopes[line]}
        if path == "game/sandbox.rpy" and context["scope"] == "dev_endingtest":
            context["developerOnly"] = True
        if token.start in native:
            identifier, role, value, details = native[token.start]
            context.update(details)
        else:
            role, reason = classify(path, token, value, prefix, gallery_keys, music_metadata)
            context["reason"] = reason
        row = {"id": identifier, "path": path, "line": line, "column": col + 1,
               "endLine": end_line, "endColumn": end_col + 1, "role": role,
               "source": value, "literal": token.string, "context": context}
        if role != "preserve-exactly":
            check(isinstance(value, str), f"Unsupported display literal {identifier}")
            row["controls"] = CONTROL.findall(value)
        rows.append(row)
    check(len(native) == sum(r["role"] in {"choice", "dialogue", "narration"} for r in rows),
          f"Native coverage mismatch in {path}")
    return rows


def compiled_only(z, prefix, game_archive):
    sources = {}
    display = []
    for filename, data in read_rpa(game_archive).items():
        _, nodes = read_script(data)
        code = sorted((n.state[2][1], n.state[1]) for n in walk(nodes)
                      if type(n).__name__ == "PyCode")
        check(len(set(line for line, _ in code)) == len(code), f"Duplicate code block in {filename}")
        relative = filename.removesuffix("c")
        sources[relative] = {"sha256": digest(data), "pythonBlocks": [
            {"originLine": line, "source": body} for line, body in code
        ]}
        packs = []
        for lang in PACKS[:2]:
            loc = z.read(prefix + f"tl/{lang}/{relative}").decode("utf-8-sig")
            packs.append([(int(line), ast.literal_eval(value)) for line, value in
                          re.findall(rf"(?m)^    # game/{re.escape(relative)}:(\d+)\n    old (.+)$", loc)])
        check(packs[0] == packs[1], f"Companion string mappings disagree for {relative}")
        sources[relative]["unmatchedLegacyKeys"] = []
        for line, value in packs[0]:
            hits = [(start, token.start[0]) for start, body in code
                    for token, v, _ in lex_strings(body) if v == value]
            if not hits:
                sources[relative]["unmatchedLegacyKeys"].append({"line": line, "source": value})
                continue
            check(len(hits) == 1 or any(abs(start + offset - line) <= 8 for start, offset in hits),
                  f"Cannot bind compiled-only key {relative}:{line}")
            display.append({"id": f"compiled:game/{relative}:{line}", "path": f"game/{relative}",
                            "line": line, "role": "compiled-interface" if "clipboard." in value else "developer-ui",
                            "source": value,
                            "controls": CONTROL.findall(value),
                            "context": {"codeLocations": hits, "reason": "Compiled source and both Chinese old keys agree"}})
    return sources, display


def read_old(source):
    for path, line, literal in re.findall(
        r"(?m)^    # ([^:\n]+\.rpy[m]?):(\d+)[ \t]*\n    old (.+)$", source
    ):
        yield path, int(line), ast.literal_eval(literal)


def companion_evidence(z, prefix, rows):
    native = {row["context"]["nativeId"] for row in rows
              if "nativeId" in row["context"]}
    engine = {}
    engine_keys = {}
    comparisons = {}
    for pack in PACKS:
        package = [n for n in z.namelist()
                   if n.startswith(prefix + f"tl/{pack}/") and n.endswith(".rpy")]
        check(package, f"Missing bundled companion pack {pack}")
        identifiers = []
        for member in package:
            data = z.read(member)
            relative = member.removeprefix(prefix)
            check((RAW / "text" / relative).read_bytes() == data, f"Companion source differs: {relative}")
            text = data.decode("utf-8-sig")
            identifiers.extend(re.findall(rf"(?m)^translate {re.escape(pack)} (?!strings:|python:|style\s)\b(\w+):", text))
            if relative.endswith("/common.rpy"):
                for path, line, value in read_old(text):
                    if path.startswith("renpy/common/"):
                        engine_keys.setdefault((path, line, value), set()).add(pack)
        check(set(identifiers) == native, f"Companion dialogue ID set differs in {pack}")
        counts = Counter(identifiers)
        comparisons[pack] = {"scripts": len(package), "nativeDialogueIds": len(counts),
                             "duplicateIds": {key: count for key, count in counts.items() if count > 1}}

    confirmed, stale = [], []
    for (path, reference_line, value), packs in sorted(engine_keys.items()):
        if path not in engine:
            name = prefix.removesuffix("game/") + path
            data = z.read(name) if name in z.namelist() else b""
            by_value = defaultdict(list)
            for token, parsed, _ in lex_strings(data.decode("utf-8-sig")):
                if isinstance(parsed, str):
                    by_value[parsed].append(token.start[0])
            engine[path] = (digest(data) if data else None, by_value)
        sha, literals = engine[path]
        record = {"path": path, "companionLine": reference_line, "source": value,
                  "companionPacks": sorted(packs), "fileSHA256": sha, "engineLines": literals[value]}
        (confirmed if literals[value] else stale).append(record)
    return {"dialogueByCompanionPack": comparisons, "confirmedEngineKeys": confirmed,
            "unmatchedEngineKeys": stale}


def collect():
    original_manifest = json.loads((RAW / "manifest.json").read_bytes())
    with ZIP.open("rb") as f:
        sha = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    check(sha.hexdigest() == original_manifest["archiveSHA256"], "Source ZIP mismatch")
    rows, files = [], {}
    with ZipFile(ZIP) as z:
        prefix, = [name.removesuffix("archive.rpa") for name in z.namelist()
                   if name.endswith("/game/archive.rpa") and not name.startswith("__MACOSX/")]
        names = sorted(n[len(prefix):] for n in z.namelist()
                       if n.startswith(prefix) and n.endswith(".rpy") and "/" not in n[len(prefix):])
        for name in names:
            original = z.read(prefix + name)
            check((RAW / "text" / name).read_bytes() == original, f"Raw source differs: {name}")
            compiled = z.read(prefix + name + "c")
            check(hashlib.md5(original + MAGIC).digest() == compiled[-16:], f"Compiled/source mismatch: {name}")
            _, nodes = read_script(compiled)
            path = "game/" + name
            files[path] = {"sourceSHA256": digest(original), "compiledSHA256": digest(compiled),
                           "zipSourceMember": prefix + name, "zipCompiledMember": prefix + name + "c"}
            file_rows = extract_source(path, original, list(walk(nodes)))
            if name == "gallery.rpy":
                registered = {}
                for row in file_rows:
                    if row["context"].get("reason") == "exact gallery button registration":
                        check(row["source"] not in registered, "Duplicate gallery registration")
                        registered[row["source"]] = row["id"]
                titles = [row for row in file_rows if row["role"] == "display-key"]
                check({row["source"] for row in titles} == registered.keys(),
                      "Gallery titles and registered lookup keys differ")
                for row in titles:
                    row["context"]["registrationId"] = registered[row["source"]]
            rows.extend(file_rows)
        extra, interface = compiled_only(z, prefix, z.read(prefix + "archive.rpa"))
        rows.extend(interface)
        evidence = companion_evidence(z, prefix, rows)
    check(len({row["id"] for row in rows}) == len(rows), "Inventory IDs must be unique")
    readable = [r for r in rows if r["role"] != "preserve-exactly"]
    protected = [r for r in rows if r["role"] in {"preserve-exactly", "display-key"}]
    counts = dict(sorted(Counter(r["role"] for r in rows).items()))
    manifest = {"schemaVersion": 1, "game": "Stranded", "build": "0.5.2 macOS",
                "sourceLocale": "en", "archiveSHA256": sha.hexdigest(), "looseSourceFiles": files,
                "compiledOnly": {path: {"sha256": record["sha256"]} for path, record in extra.items()},
                "counts": counts, "occurrences": len(rows), "displayOccurrences": len(readable),
                "protectedOccurrences": len(protected)}
    return {
        "all-occurrences.jsonl": json_lines(rows),
        "display-text.jsonl": json_lines(readable),
        "preserve-exactly.jsonl": json_lines(protected),
        "compiled-only.json": json_bytes(extra),
        "companion-evidence.json": json_bytes(evidence),
        "manifest.json": json_bytes(manifest),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    artifacts = collect()
    if args.verify:
        for name, expected in artifacts.items():
            check((args.directory / name).read_bytes() == expected, f"Source inventory mismatch: {name}")
    else:
        args.directory.mkdir(parents=True, exist_ok=False)
        for name, data in artifacts.items():
            (args.directory / name).write_bytes(data)
    manifest = json.loads(artifacts["manifest.json"])
    print(json.dumps({key: manifest[key] for key in (
        "counts", "occurrences", "displayOccurrences", "protectedOccurrences"
    )}, ensure_ascii=False))


if __name__ == "__main__":
    main()
