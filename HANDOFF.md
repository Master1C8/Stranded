# Stranded 0.5.2 asset extraction

## English source inventory

The canonical structural export is in `source-inventory/`. It uses the 0.5.2 macOS ZIP and 28 English game scripts. Each editable script matches the source checksum in its paired compiled Ren’Py script. The export reads compiled records as inert data through a restricted decoder and binds native text to original source spans.

| Artifact | Contents |
| --- | --- |
| `display-text.jsonl` | 7,536 display occurrences, including 4,206 dialogue lines, 2,115 narration lines, 39 choices, speaker labels, UI, the name prompt, developer text, and dual-use gallery captions |
| `preserve-exactly.jsonl` | 7,846 protected records, including all 150 gallery captions that double as lookup keys and their separate registrations |
| `all-occurrences.jsonl` | 15,232 classified records. Loose strings carry position, source literal, parsed value where available, role, context, and applicable control tokens |
| `compiled-only.json` | Five Python blocks from the archived multitouch script and any unmatched legacy string keys. Three corroborated display or debug values also appear in the display inventory |
| `companion-evidence.json` | Native dialogue IDs checked against all six bundled packs. The Russian pack has 250 duplicated IDs. Engine-common evidence records 700 confirmed path/line/value references and 18 unbound legacy references |
| `manifest.json` | ZIP and script hashes, ZIP member paths and class counts |
| `special-scenes.json` | Eight source-bound cases with exact occurrence IDs, dependency hashes, proposed adaptation routes and checks |

Native dialogue IDs use Ren’Py identifiers. Menu choices preserve order, branch conditions and source positions. Other occurrences use file and source-span IDs pinned to this build. Repeated strings retain separate occurrence IDs. The same source key can require a shared target at a native string-translation entry point.

The gallery captions carry both a display role and an exact lookup binding. Make any localization change at the caption renderer and retain both registration and dispatch keys. Names used by comparisons, branch IDs, state values, asset paths, save identifiers and speaker identifiers require exact preservation. Developer-only material remains identifiable in the export. The unchanged ZIP and loose source hashes also cover non-string script syntax and values.

Static checks passed for 15,229 exact, non-overlapping loose-source spans and all 6,321 native dialogue IDs. The validator re-extracts from the pinned source and verifies every byte of the generated inventory. A modified gallery lookup key and a missing scene occurrence ID each failed at their respective validation boundary. Reinsertion, runtime, renderer feasibility and complete semantic discovery remain unrun. Engine-common references are a companion appendix. The installed engine’s entire shared UI is outside the game-specific count.

```sh
python3 -B tools/inventory_text.py source-inventory --verify
python3 -B tools/bind_text_scenes.py source-inventory --verify
```

To regenerate, run those two commands in the same order with a new destination and omit `--verify`.

## Raw source and texture provenance

The developer’s macOS ZIP was downloaded from [itch.io](https://thestrayproject.itch.io/stranded). The source ZIP passed its CRC test. The build bundles Ren’Py 8.6.1.26111705. The game was kept closed during inspection.

- `extracted/text/` preserves game-relative paths, source bytes and UTF-8 encodings. It contains 28 original Ren’Py scripts, 125 bundled translation scripts and one script-version marker. Chapter scripts, UI screens, menus, gallery, credits and original game logic are present. Translation scripts can contain untranslated placeholders or copies of English dialogue.
- `extracted/textures/` contains 22 selected originals, including loading screens, title and studio branding, gallery and album art, the story’s distress signal, the canned-food label and comic lettering or punctuation layers. Keep the variants together when reviewing an animated sequence.
- `extracted/manifest.json` binds all 176 exported files to exact ZIP members and SHA-256 hashes and lists every raster path. A separate read-back compared every export byte for byte with its ZIP entry. `extracted/texture-properties.json` records the formats, dimensions and modes of the exported textures.
- `extracted/texture-ocr.jsonl` contains the Vision fast-mode screen of all 831 rasters, with no decoder failures. Two prepared contact sheets were used to review likely lettering and selected OCR hits. Stylized lettering routinely escaped OCR, so raster coverage is complete for the automated scan and partial for manual review. Comic animation fragments were retained together when the render sequence carries lettering.
- `extracted/special-scenes.json` binds the player-name checks, timed choices and SOS writing to source files and lines. This is the earlier raw-extraction snapshot. The canonical scene index is now `source-inventory/special-scenes.json`.
- The game RPA index contains one compiled-only script, `multitouch_common.rpyc`. The two Chinese packs have editable string mappings for it. Its compiled bytes remain in the ZIP and the inventory includes the statically recovered Python blocks. Engine-standard scripts, fonts, audio, videos, and loose .rpyc counterparts are outside the editable game-text and raster export.

The shipped language selector lists English and both Chinese scripts through chapter 5, Russian and Brazilian Portuguese through chapter 4, Spanish through chapter 3 and Bulgarian through chapter 1. These chapter limits come from `state-tl.rpy`. The Spanish translation was mapped to the site's Latin American Spanish locale based on the bundled wording and the `LA` label in the in-game credits source.

VN Revival's create-draft CLI created and read back invisible draft record 29. The card uses the 2021 first public release, seven official itch.io media mappings and localized catalog copy for all 31 site locales. One dialogue screenshot was used as the fourth cover/carousel source because the official page had three suitable distinct text-free or title-only artworks. The owner selected standard localization.

## Reproduce

From the Stranded project folder, use a new destination.

```sh
python3 -B tools/extract.py Stranded-0.5.2-mac.zip extracted-repeat --textures tools/textures.txt
python3 -B tools/scene-inventory.py extracted-repeat
```

To repeat the raster scan, export a new review pool with `--all-textures`, compile `tools/scan-textures.swift` with `swiftc`, and pass the pool’s `textures` directory to the resulting scanner. Redirect its JSONL output to a new file.

## Text-localization CLI

The owner selected European Spanish (`es`), Japanese (`ja`), German (`de`), Korean (`ko`), French (`fr`), and Turkish (`tr`). Each lane uses the same Stranded 0.5.2 English source snapshot, the standard-localization glossary for its locale and a fresh Codex CLI session on `gpt-6.2-sol` with medium reasoning. The queue rejects any other model before launch.

```sh
# Prepare inputs once from the verified extraction and approved SiteForMods glossaries.
python3 -B tools/text_queue_preserve_empty.py prepare

# Launch the selected locale lanes in parallel.
python3 -B tools/text_queue_preserve_empty.py start translate es ja de ko fr tr

# Inspect a live run and validate saved text for a locale.
python3 -B tools/text_queue_preserve_empty.py status
python3 -B tools/text_queue_preserve_empty.py verify es

# Observe all lanes and continue clean exits that saved a verified checkpoint.
python3 -B tools/watch_text_queue.py

# After exact coverage, export only the display IDs and translated text.
python3 -B tools/export_game_text.py es
```

`localization/inputs/pins.json` identifies the source, references, worker brief, validator and glossary snapshots. The shared corpus contains 7,536 display rows in 141 packets. Each lane reviews its eight special-scene adaptations before accepting ordinary text packets. The separate protected-value inventory and gallery lookup keys remain as extracted. The authored text is keyed by source occurrence ID in `localization/locales/<locale>/packets/`. The queue verifies IDs, control tokens, line breaks and exact bindings to the accepted scene wording. Read `runs/*.launch.json` and its corresponding JSONL log before restarting any exited lane. Each restart reads already accepted packets and continues with pending ones.

The owner narrowed the scope to script and interface text. `localization/GAME_TEXT_SCOPE.md` records the update. The image lettering remains in the source artwork. The older `imageText` receipt fields predate the scope change and remain pinned solely for integrity checks of active runs. Renderer changes, game launches, game builds, installations, and runtime and visual checks are unrun. The full semantic and independent diff audits require the completed text.

The current detached observer records its process identity and progress in `localization/monitor/`. On exact static coverage it saves a text-only export to `localization/game-text/<locale>.jsonl`.

The pinned queue initially rejected the gallery constructor’s exact empty source default in packet 124. The compatibility validator preserves an empty source value exactly, requires an unchanged reason, and delegates other rows to the pinned validator. Existing live workers retain their original validator. The observer and resumed sessions use the compatibility validator.

## Verified text delivery

The six CLI lanes and the observer finished. Static validation checked exact source IDs, ordered Ren’Py controls and line breaks. All extracted artwork matched its original SHA-256. The six exports contain script and UI text only. Game and visual checks, reinsertion, and full independent editorial review remain unrun.

| Locale | Display IDs | Export SHA-256 |
| --- | ---: | --- |
| `es` | 7536 | `2b99087de347c3aa9476b69b5b46084fae3b1d828bb5874941f8f536e85ccc7d` |
| `ja` | 7536 | `03d8e99cd98e9b9e42f29b1be18ef042d6fc2913e43dd57052a99ccc1614b015` |
| `de` | 7536 | `36313d292b61bc4cffb4ad4ccfeaf1eda808851490f157c10f3244fb9b29d6e1` |
| `ko` | 7536 | `31586549d017fe19434a5224598c26e2973ce8de044fb7f22c8c378cf0758c3f` |
| `fr` | 7536 | `ea0ddfa3e69fec5093c1e670945e59a98981f3e5d26bbe97571fd6869c2a64a1` |
| `tr` | 7536 | `9fdab525f3132db77d738db0f12d5ae844c79f819bfb35fb8466fba5f20eb3f3` |

## Second text batch

The next twelve locales in the approved glossary order are `pl it th vi id uk ar cs hu nl fa ro`. They use the same 7,536 English display IDs, 141 packets, eight special-scene bindings, and 7,846 protected source records. Each lane uses its approved 95-entry glossary. Its snapshot and execution receipts are under `localization/batches/02/`. All worker sessions use `gpt-6.2-sol` at medium reasoning. Embedded artwork retains the original lettering. Gameplay, visual verification, and game testing are outside this task.

```sh
python3 -B tools/text_queue_next.py prepare
python3 -B tools/text_queue_next.py start translate pl it th vi id uk ar cs hu nl fa ro
python3 -B tools/text_queue_next.py watch
python3 -B tools/text_queue_next.py status
```

The observer resumes checkpointed, incomplete lanes after a clean CLI exit and exports complete lanes to `localization/game-text/`. The exact empty source default remains empty. Arabic and Persian exports use logical Unicode order, and Persian orthographic U+200C is accepted only inside Arabic-script words and outside control tokens.

All twelve sessions and the observer finished. The 90,432 exported records match the accepted packet wording and original display ID order exactly. Ordered Ren’Py controls, line breaks, the original empty default, and all 22 source image hashes passed static verification. The separate full independent editorial audit, runtime checks and visual checks remain unrun.

| Locale | Display IDs | Export SHA-256 |
| --- | ---: | --- |
| `pl` | 7536 | `ddbfd56411438b2bb8596c9e4d388577431269ad3bd85825f0bcb92fa478060f` |
| `it` | 7536 | `83795dc507eb42983239c7117138a7599a94f72f5b572dbf11908adfe2f3e644` |
| `th` | 7536 | `e69d2aa5f5493fd80c24f3a2715b0e4e905bb28b9c8e2d6966e123d46ec80812` |
| `vi` | 7536 | `f89966103422b7f66d297671bd955d4e4df8b7117275fbf279abf81d6c5e8ae5` |
| `id` | 7536 | `ec0f8c98e0a97211e11e15fa2019a91a730db0ee2a9535550c3f2e727adfaf6a` |
| `uk` | 7536 | `7ccdea925d5c8f669c2c743ce9eddc4ddbf268c12bff7c113c2d1e60384c6873` |
| `ar` | 7536 | `9f7691aecea585a6c2b9495062f1cdac5cd850622dcec56cd5169b162f152f6c` |
| `cs` | 7536 | `82bccfb3bd318dd8f6cc802ce2a28f9ae9a8a9a7ddf7112d95b6f0a7edaaf21c` |
| `hu` | 7536 | `155ddfd8b851d4446d5e80f0aa09f8bfe5fd2f1315781b1c413b1e4cd71f9bac` |
| `nl` | 7536 | `989e8464166bbe9b87da1f3a15db6fc622f12c293a6b6a4cb543a68978e49355` |
| `fa` | 7536 | `0bc904f74a0a4bbb16325c3dd2529b8cfa9331b94e72a6b0cdf67b5c2f81e4c7` |
| `ro` | 7536 | `955130a758ac36a3436049e35a600a7f0c4266c60d1157ae231a2d195e4e463f` |

## Final text batch

The last six approved locales are `hi fil el sr sw he`. They share the previously verified 7,536 English display IDs, 141 packets, eight special-scene bindings, and 7,846 protected source records. Each lane uses its approved 95-entry glossary. The final batch uses its own frozen input snapshot and runtime tool fingerprints under `localization/batches/03/`. Each worker is explicitly pinned to `gpt-6.2-sol` at medium reasoning. Hindi uses Devanagari, Serbian uses Cyrillic, and Hebrew uses logical Unicode order without added directional formatting. Embedded image lettering is preserved verbatim.

```sh
python3 -B tools/text_queue_final.py prepare
python3 -B tools/text_queue_final.py start translate hi fil el sr sw he
python3 -B tools/text_queue_final.py watch
python3 -B tools/text_queue_final.py status
```

On completion, the observer exports the authored script and interface text to `localization/game-text/`. All checks in this batch are static. The original game and its images are outside the writable delivery scope.

All six sessions and the observer finished. The Swahili session recovered from a temporary model-capacity error and completed in the original process. The 45,216 final-batch records match their accepted packets. Across the 24 approved text exports, all 180,864 rows retain exact source ID order, required controls, and line breaks. Hindi puts the named placeholder `[count]` before `[index]` in the locked-image label to read naturally. Both still refer to the original Ren’Py variables. All 22 source-image hashes match. A separate full independent editorial audit, runtime checks, and visual checks remain unrun.

| Locale | Display IDs | Export SHA-256 |
| --- | ---: | --- |
| `hi` | 7536 | `180537ff203517c5acbffdf88131c213e25298f7a0e4af215303b8d9dcadf59c` |
| `fil` | 7536 | `3334843c4646f7ab6bb8c9deadceac730fbace7fe162179f163588321d5d1bbc` |
| `el` | 7536 | `2c2adb1e96a66fc35b285c359164dd35eb373aca0088c1d119f6a787122a0d22` |
| `sr` | 7536 | `33bb0d087d0b756fb065844e7c7d8d7a5968f93616251658c8bef2523c9f83aa` |
| `sw` | 7536 | `3e2e03a443403608af391dc40338340a349e31dd011cc3fb473aa7a7fab1056a` |
| `he` | 7536 | `77f95afbcd8e12823f5c2c418f53b2b035bca0aa40e4ff44c010143db58c6d76` |

## Editorial audit of all 24 text locales

The audit starts from the Stranded 0.5.2 English source inventory and the 24 exports at Git commit `9a585fc`. The queue reads every source and target pair using the approved per-locale glossary. Fresh independent CLI sessions review each correction and its dependencies. The final passes also reconcile late reviewer notes and cross-packet findings that appeared outside the ordinary receipts.

The source inventory, glossary fingerprints, baseline commit, and exact review recipes are pinned in `localization/editorial-audit/pins.json`. Each locale folder contains the full-pass evidence, ordered independent cycles, and the accepted export hash. The dependency comparison for each cycle can be reconstructed from the previous candidate, English inventory, and recorded findings. The last cycle for each locale contains no remaining findings or packet questions. Historical notes on ambiguity and engine integration remain in the receipts. The captured telemetry is in `localization/editorial-audit/usage.tsv`.

The audit workflow uses `tools/editorial_audit.py prepare`, `watch`, and `status` on the pinned baseline. `tools/finalize_editorial_audit.py` replays the cycles and checks every accepted export before replacing the canonical text. The original game scripts and all artwork remain unchanged. The work used static text review and source-integrity checks. Game launches, in-game verification, and visual checks remain unrun.

Final coverage is 180,864 bilingual pairs. The accepted exports change 12,707 text records. Independent review covered 54,578 comparisons over 158 cycles, with repeat reads limited to affected text and dependencies. The audit preserved all 22 source-image hashes and the protected source inventory. Per-locale results are indexed in `localization/editorial-audit/summary.json`.

## Ren’Py text overlay

Generate and verify the text overlay from the canonical checkout with the pinned
`Stranded-0.5.2-mac.zip`, extracted loose scripts, source inventory, and audited
locale exports in place.

```sh
uv venv --python 3.12 .source-check/font-audit-venv
uv pip install --python .source-check/font-audit-venv/bin/python 'fonttools==4.63.0'
python3 -B tools/renpy_fonts.py --fetch
.source-check/font-audit-venv/bin/python -B tools/integrate_renpy.py
.source-check/font-audit-venv/bin/python -B tools/integrate_renpy.py --verify
```

The output is `dist/stranded-0.5.2-renpy-text/`. Its `game/` subtree contains
the changed script files and `tl/vnr_<locale>/` for each of the 24 locales.
`manifest.json` records the base archive and audit fingerprints, exact coverage,
and every generated file hash. The generator compares existing output against a
fresh generation before accepting it. The original game archive and extracted
assets stay in place.

Each locale maps 6,321 dialogue and narration occurrences to native Ren’Py IDs
and 1,214 other occurrences to 1,208 string keys. Shared choice keys keep their
original text and use an identical target wherever they recur. Gallery captions
use display-specific translation keys while the gallery keeps its original
lookup keys. The empty default stays empty. The overlay also restores the
archive-only multitouch script as editable source with three text bindings.

The two language selectors use scrollable lists. The 24 added entries have
English labels. The original entries retain the labels in `game/state-tl.rpy`,
including `Español`, `Português`, `Русский`, `Български`, `简体中文`, and
`繁體中文`. Screenshot review should expect those exact labels in the
Language tab. This is a source overlay for the pinned macOS archive.

### Font coverage

The default font profile covers the audited text for all 24 locales. The check
reads every audited export and includes literal escapes, the uppercase quick
menu, retained UI text and printable ASCII for dynamic values. It validates
the actual font face, glyph outlines and the positive advance of spaces.
The report at `dist/stranded-0.5.2-renpy-text/font-coverage.json` records the
actual codepoint gaps, selected faces, face index, metrics, sources and hashes.

| Locale | Original default gap | Selected profile |
| --- | ---: | --- |
| Korean | 1,176 | Noto Sans KR 2.004 |
| Thai | 64 | Noto Sans Thai Looped 2.000 for Thai, bundled DejaVu Sans elsewhere |
| Hindi | 61 | Noto Sans Devanagari 2.007 for Devanagari, bundled DejaVu Sans elsewhere |
| Remaining 21 | 0 | Bundled DejaVu Sans or the bundled CJK face for Japanese |

The bundled file named `SourceHanSansLite.ttf` resolves to face 0,
GenRyuMin TW H. It covers the Japanese corpus. Regional glyph forms still need
in-game review. Credits and the two 8-bit text roles use their original faces
where those faces have complete coverage. Other locales use their verified
profile for the affected roles. The gallery disclosure arrows use bundled
DejaVu Sans. In the 24 added locales, the font menu enables bundled alternatives
with complete corpus coverage, and incompatible saved font choices resolve to
the current language’s verified profile.

The Noto font files are unmodified release assets with an accompanying SIL Open
Font License notice for each family. Fetch checks the upstream archive hashes,
and overlay generation checks the selected face hashes. HarfBuzz 14.5.1 shaped
213,056 isolated text runs using the selected faces without returning glyph ID
0. This check used the exported text and the overlay’s script-to-font ranges.
In-game shaping, bidirectional presentation, layout, and clipping remain
unverified. The game, engine, and installer were not run.

## Stranded localization installer 1.0.0

The installer adapts the SwiftUI window, automatic installation flow and
Windows Win32/PowerShell entry point from StardewTranslationInstaller at
`f873861f909895e92f0b49091b374b8ac2900e54`. The Stranded adapters discover the
original app or folder, verify the Ren’Py game archive and install the text
and font overlay. Ren’Py keeps the existing language selection. On success
the installer offers a separate Launch game action.

Both builds install the same 583 files in one pass, including all 552 locale
scripts and the three added fonts with their licenses. The exact archive
SHA-256 is `114242d5ecfa09dd6abfda00645a6bd6218e95f903cf63886b999dcd85324fd0`
on both platforms. All 23 replaced loose files also match byte-for-byte in
the original macOS and PC distributions. The installer replaces only files
that match the accepted stock or payload hashes. It stages replacements,
keeps an on-disk rollback journal outside `game/` until commit, and recovers a
pending transaction on retry. The payload consists of Ren’Py source scripts
and font files with license notices.

To rebuild, keep the original macOS archive in the checkout, place the
official PC archive at `.source-check/Stranded-0.5.2-pc.zip`, and prepare the
verified text overlay with the commands above. The builder uses Swift,
macOS Command Line Tools, and the x64 MinGW-w64 C and resource compilers.

```sh
python3 -B tools/build_installer.py
```

The output is `dist/installers/`. It contains the universal macOS 14+
installer, the Windows x64 installer, and a SHA-256 list. The builder verifies
each packaged payload and promotes both ZIPs with the checksum list together.
For a second build, supply a fresh output directory with `--output`.
The verified ZIPs measure 11,375,260 bytes on macOS and 11,078,744 bytes on
Windows. Read-back verified both payloads and the checksum list, the two Mac
architectures and code signature, and the Windows GUI executable format.

Run the transaction checks against temporary synthetic game folders as follows.

```sh
frameworks="$(xcode-select -p)/Library/Developer/Frameworks"
swift test --package-path installer/macos --scratch-path .source-check/stranded-installer-swift-native \
  --build-system native --disable-index-store --disable-xctest --no-parallel \
  -Xswiftc -F -Xswiftc "$frameworks" -Xlinker -rpath -Xlinker "$frameworks"
pwsh -NoProfile -NonInteractive -File installer/windows/test-install.ps1
```

All four Swift fixture tests passed. The Windows worker passed the transaction
fixture checks under PowerShell 7.4.13 on macOS. The Swift core and packaged
Windows entry point each installed all 583 files over stock text files in a
synthetic folder. An unchanged repeat preserved every installed digest.
Fixtures cover fault rollback, interrupted-transaction recovery and
foreign-file protection.

The macOS application is ad-hoc signed. The Windows executable is unsigned.
Installation onto an existing real game, native Windows UI execution, and
Ren’Py runtime and visual checks remain unrun.

## Russian screenshot set

Six native 2676×1505 PNG captures of the original Stranded 0.5.2 macOS build
are in `dist/screenshots/ru/`. The original catalog maps Ren’Py `russian`
to `ru`. The delivery order is waking up on the beach, first aid, the airport,
the airplane cabin, the main menu, and Language settings.

The capture receipt and runtime evidence are in `dist/screenshots/evidence/`.
The receipt SHA-256 is
`7061b97d6d5eee135265c7b345284f204e7cde19f1e878bd639e1b4cac28d60d`.
The capture used an isolated save directory. The game stopped, the disposable
runtime was removed, and all 22 original image hashes matched. A General
settings capture showed an overlapping stock checkbox and was superseded
by the Language tab. The first-aid frame passed visual inspection and the
remaining delivered frames have runtime and file verification. Formal
visual acceptance of the full set remains pending.

## Patched screenshot set

The verified macOS installer applied all 583 files to an isolated copy of
Stranded 0.5.2. The capture ran each of the 24 patched languages and selected
the exact `vnr_<locale>` code in the original game engine.

The 144 native 2676×1505 PNGs are in `dist/screenshots/patch-24/png/`. Each
locale follows the Russian set’s delivery order: waking up on the beach,
first aid, the airport, the airplane cabin, the main menu, and Language
settings. The runtime checked the loaded menus and four exact translated
dialogue IDs per locale before saving the corresponding frames.

The capture receipt is `dist/screenshots/patch-24/evidence/capture.json`
with SHA-256
`55acc76c833dea77403de0f5d145e63ea369f2e47a870233ec9048bdefefc4eb`.
The same evidence directory has per-locale receipts and a native review
manifest. The first Arabic run timed out after four captures. The resume
started at the Chapter 1 checkpoint and preserved the four existing frames.
All runtime processes stopped and the temporary game copy was removed.
The 22 original image hashes and the six separate Russian screenshot hashes
matched. The full per-frame visual review remains pending.

## VN Revival draft delivery

VN Revival draft `stranded` (record 29) holds both Stranded 0.5.2 localization
installers. The CLI read-back returned `SKIP` for both archives, confirming
that the draft already has the exact uploads.

| Platform | ModFiles record | Archive SHA-256 |
| --- | --- | --- |
| Windows x64 | 118 | `880bce01a0b8dfc384700eb5b4e4f945b440d3ff8f2ae72b46263cb14a16be8e` |
| macOS | 119 | `2af364c1e3a7e65be9d42f05745372be1c6e229f91dc74854cca32a7fd8bbf45` |

Both builds carry the same 24-locale payload. The draft also has the
verified private source-repository reference and 67 measured Model usage
records. The project source was pushed to the private repository's `main`
branch. The card remains an invisible draft. Public-release integrity
records are pending.

The draft gallery contains 144 screenshots across the 24 patched locales,
six per locale in the capture order documented above. The authenticated
latest-draft export verified every slot against the native source hash and
every stored WebP SHA-256 against the CLI's canonical upload package.
The separate six-frame stock Russian set was excluded.

| Draft gallery receipt | SHA-256 |
| --- | --- |
| Encoded package manifest | `34c7505eb5b4d2799d91e120b3ff8ad238ca88294fffa0e7b84e3ca04a0d2064` |
| Stored slot inventory | `9ade750d3cfcef4fc329f5a79c5ef71cde17eb4a8d94c282341911a55ff1f22d` |
| Authenticated stored original downloads | `5a8df2f406d8b6064cd4957a6e2a91782d5192f7e1587d4898a8b152cae77756` |

The post-upload content audit reports complete screenshot coverage. The
remaining content entries are the canonical glossary, two public-release
integrity records, and a YouTube trailer. The upload used the built archives
and existing captures. It did not run the game or either installer.

The hosted visual review inspected eight frames using the verified draft
images. Seven passed. In Spanish frame 6, the end of `Estado de la
traducción` overlaps the start of `Abrir` in the Language settings.
A disconnected review request for Japanese frames 3 and 4 left those
frames pending with the other 134 unreviewed frames. The queue stopped
and preserved completed judgments.

The current review ledger SHA-256 is
`02a68dd1df5799209901c499cd9e7179d8e30578181bcbed8ab89f8bee640345`.
The local evidence is in `.source-check/site-upload-2026-12-03/`. Keep the
corrected review cycle's immutable inputs and recover the queue only
after a documented transport recovery. A future review of the settings
layout should cover other locales that share the affected control.

## Language settings fix in installer 1.0.1

The Translation Status row now lays out the label and Open button in one
horizontal box with a 24-pixel gap. The label can wrap within 440 pixels
and the row can grow with it. The two controls had previously been placed
independently, so longer labels could run into the button at x=500.

The overlay generator derives the new screen from the existing localized
screen and registers it later at Ren’Py init priority -499. Keep the
existing screen file and all other payload files byte-identical to 1.0.0.
The installer can then add one verified file over an existing installation
without relaxing its foreign-file checks. The build rejects the old overlay.

To reproduce, run `tools/integrate_renpy.py` and `tools/build_installer.py`
using the environments above. Their default output directories now identify
version 1.0.1. Use the generator's `--verify` flag to independently check
the current overlay before building.

| Platform | Installer ZIP SHA-256 |
| --- | --- |
| Windows x64 | `a9d4d54f44935c019af5ec3bd94b2dc7a5f016ac4e7a2d9fe5ff8636fef4264c` |
| macOS | `7595924d71d22bc845b2248b7d4e7f507e5e31036d2cb650a964537282eb7a3c` |

The 1.0.1 archives contain 584 payload files and all 24 locale directories.
Archive-based upgrade fixtures on macOS and PowerShell each wrote one file
over 1.0.0. Repeating each installation wrote zero files. Read-back verified
all 584 installed files on both fixtures.

VN Revival attached 1.0.1 at ModFiles 120 (Windows) and 121 (macOS).
A second CLI dry run confirmed both stored archives by checksum. The
content audit found no missing locale screenshots and still reported the
canonical glossary, public-release integrity records and trailer.

The completed settings captures still represent 1.0.0. Verification of the
new layout in Ren’Py is pending for frame 6 in each locale.

## Refreshed 1.0.1 gallery

All 24 sixth slots now contain native Language settings screenshots from
the uploaded 1.0.1 installer. A temporary Ren’Py bridge selected each
exact locale, checked authored labels, and confirmed that the active
screen was registered from `game/vnr_language_preferences.rpy`. The game
stopped and the disposable copy was removed. All 22 source image hashes
and the source archive hash matched.

The flat gallery in `dist/screenshots/patch-24-1.0.1/png/` preserves the
original order and contains all 144 images. The CLI planned and applied
24 replacements and 120 skips. After upload, an authenticated latest-draft
export verified every new WebP against its source and stored checksum.
The other 120 slots retain their previous URLs and checksums.

| Verification receipt | SHA-256 |
| --- | --- |
| New native capture evidence | `a27e2e0e4257a8fee747bea861700f366b6b1bc7bc531cd7962259e085b10649` |
| Post-upload inventory | `a460356b49db7912d7838c9f771760b75404071ba164c48283fd7f96968eae1f` |
| Post-upload download receipts | `791c37d5216eed1836806e28430153a86f500d8a564fd6b0f3f0166f8e96e7fb` |

The native visual review checked all 24 frames. Four passed, 18 had
findings, and two need further RTL evidence. Navigation text overflow
is the main finding. The Spanish status label and Open button had
clear spacing. The separate hosted review uses the exact exported WebPs.
The immutable review evidence is in `.source-check/settings-capture-1.0.1/`.

The first hosted review checkpoint recorded judgments for 60 of 144 images.
Of those, 44 passed, 12 had visual findings and four needed further
inspection. The model reported a capacity limit with 84 frames left
while checking Indonesian slots 1 and 2, so the queue held that incomplete
packet and retained completed judgments. The record of the updated Spanish
slot 6 passed in both native and hosted review.

The first hosted review checkpoint SHA-256 is
`e60fc6a4bec8616522b6b8cf234ec8af92a3029d281dfce42cfc29b1f6fae357`.
The resumed queue reviewed the remaining 84 slots on the same approved
model. After a disconnected Hebrew packet, it completed that locale with
one image per request. Final coverage is 144 of 144 screenshots. Of these,
89 passed, 43 have visual defects and 12 need further inspection. Settings
findings are concentrated in navigation labels, including overlap and
clipping. The refreshed draft export matched the reviewed gallery by
slot, URL, direction and stored checksum.

The completed review ledger SHA-256 is
`175b6ad2221dc0bab643f9e570a607ab08fe88c7c58445b8701c65e1519cdc76`.
The refreshed draft inventory SHA-256 is
`3ecf27a21623f107959ecb755e5408bff82b3c673a1c467c0d2736cea9f088b5`.
A reviewer must call the screenshot packet tool with an empty argument
object and put the packet hash in the final result only.

## VN Revival glossary publication

Production holds the 95-entry English source at canonical fingerprint
`eb9da2524313a4f648657b6b4ac7a745e76101ff7bc784cca09b7ba7cbf6da3c`
and 24 translated layers of 95 entries each. The protected source
publication verified a database backup and exact source parity. Each
translation returned `current` on read-back, confirming the complete
ID set and both text fields. The live content audit reports no missing
Stranded glossary entries or locales. Local publication receipts are in
`.source-check/glossary-publication-2026-12-03/`.

## Local installer 1.0.2

The generated Ren’Py override fits the top navigation, settings tabs and
quick-menu labels into their buttons. It also raises the dialogue box
above the quick menu, aligns dialogue and settings tooltips to the right
for Arabic, Persian and Hebrew, and corrects two Filipino quick-menu
labels and the Arabic quit prompt.

Both archives contain all 24 locales and 585 payload files. The overlay
regenerated byte-for-byte. Upgrade fixtures exercised the macOS Swift
installer core and the Windows PowerShell installer core on macOS. Each
upgrade from 1.0.1 wrote exactly one file. The first pass and a zero-write
repeat each matched all 585 packaged files and preserved the base game
archive and image sentinel.

| Archive in `dist/installers-1.0.2/` | Bytes | SHA-256 |
| --- | ---: | --- |
| `Stranded-0.5.2-Localization-macOS.zip` | 11,379,888 | `4d202bde13fa22c48405c8564dfac6ee78f3a5baff34a7010cb9ed186693c8df` |
| `Stranded-0.5.2-Localization-Windows-x64.zip` | 11,082,982 | `4fe7b980fe6ae1de9e5405f331ab0c7219baa35b0e54c21b31b004ca2b189a42` |

Eight earlier macOS Ren’Py smoke cases recorded a story frame and a
settings frame with the same override that is in both archives. The
case logs are in `.source-check/layout-1.0.2/cases/`. Windows game and
installer GUI testing remain pending.

## Refreshed 1.0.2 gallery

The macOS Ren’Py capture bridge rendered the same six views for each of
the 24 patched locales from the verified 1.0.2 macOS installer. All 144
native frames are 2676×1505. The runtime confirmed the six layout overrides
and exact locale and scene IDs. The disposable game was removed after
capture. The source archive, extracted artwork and separate Russian
screenshots matched their original hashes.

The VN Revival CLI replaced 139 screenshots in the latest Stranded draft
and skipped five byte-identical captures. Authenticated read-back verified
all 144 stored WebPs against the corresponding native PNG fingerprints
and the hosted file checksums. The six slots per locale retain their order.

| Evidence | SHA-256 |
| --- | --- |
| Native capture | `063779734469acb2be997c8962b00049d7e167363ed020a097400c864c111eaa` |
| Latest-draft inventory | `5fbeca93acfdb28bf65cdd188d437f7eef2cadf0fe30d1d895027e9a456e8210` |
| Hosted download receipts | `190bb69986ee73c67c18cbbbb331711be400d65fff6daa5ab8acf79316c231ce` |

The Arabic first-aid comparison reproduced left alignment of the short
continuation in the previous gallery. The 1.0.2 frame has a shared right
edge on both lines. The revised shared checklist reproduced that distinction
in fresh review packets. Evidence is in `.source-check/gallery-1.0.2/`.

The hosted review examined all 144 slots. It recorded 134 passes and
10 frames needing closer evidence for specific small text or glyphs.
All 18 Arabic, Persian and Hebrew frames passed the RTL check. The Arabic
first-aid frame passed layout and RTL and still needs a closer read of
one glyph. The ledger SHA-256 is
`5f55afa553e4fa41c84fcb71f8c08573c387d5cc5a1acab8d0d0910b94e31776`.
Per-image findings and telemetry are in
`.source-check/gallery-1.0.2/review-summary.json`.

## Published installer archives 1.0.2

VN Revival attached the Windows x64 archive as ModFiles 122 and the
macOS archive as ModFiles 123. Both read-back plans reported exact
archive matches. The public release audit independently hashed the
stored bytes and verified both public download responses against them.
The ZIPs contain all 24 locales and the same reviewed 1.0.2 UI override.
Both archives are attached to the existing public release labeled 1.0.1.
Private Model usage and project-link checks matched the existing records.

The upload and public download receipts are in
`.source-check/site-upload-1.0.2/`.

## Source-only recovery

Use [RECOVERY.md](RECOVERY.md) to fetch the exact base archives and font
inputs and rebuild both installers. The original deliverables are retained
with their checksum list in GitHub Releases. `archive/acceptance.json` and
`archive/rebuild.json` retain the compact acceptance and rebuild evidence.
The detailed editorial receipt paths referenced above remain in the
historical Git tree identified in the recovery guide.
