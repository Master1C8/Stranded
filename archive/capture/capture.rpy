init 999 python:
    import json as vnr_shot_json
    import os as vnr_shot_os
    import re as vnr_shot_re
    import time as vnr_shot_time

    vnr_shot_dir = vnr_shot_os.environ["STRANDED_CAPTURE_DIR"]
    with open(vnr_shot_os.path.join(vnr_shot_dir, "attempt.json"), encoding="utf-8") as file:
        vnr_shot_plan = vnr_shot_json.load(file)

    config.label_overrides["before_main_menu"] = "vnr_shot_menu"
    config.save = False
    config.has_autosave = False
    config.tracesave_screenshot = False
    vnr_shot_index = 0
    vnr_shot_seen = None
    vnr_shot_changed_at = 0.0

    def vnr_shot_log(**record):
        with open(vnr_shot_os.path.join(vnr_shot_dir, "events.jsonl"), "a", encoding="utf-8") as log:
            log.write(vnr_shot_json.dumps(record, ensure_ascii=False) + "\n")

    def vnr_shot_capture(spec, screen):
        assert renpy.game.preferences.language == vnr_shot_plan["runtimeLocale"]
        assert renpy.get_screen(screen) is not None
        if screen == "say":
            what = renpy.get_widget("say", "what")
            assert what is not None
            rtl_now = renpy.game.preferences.language in ("vnr_ar", "vnr_fa", "vnr_he")
            assert what.style.text_align == (1.0 if rtl_now else 0.0), what.style.text_align
            if quick_menu:
                assert renpy.get_widget("say", "window").style.yoffset == -58
        file = vnr_shot_os.path.join(vnr_shot_dir, "frames", spec["file"])
        assert not vnr_shot_os.path.exists(file)
        assert renpy.screenshot(file), "Native screenshot capture failed."
        vnr_shot_log(file=spec["file"], screen=screen, marker=spec.get("id", spec.get("screen")),
                     locale=renpy.game.preferences.language)

    def vnr_shot_verify_ui(spec):
        for key, expected in spec["strings"].items():
            assert renpy.translate_string(key) == expected, "Invalid locale translation at: " + key

    def vnr_shot_visible(value):
        return " ".join(vnr_shot_re.sub(r"\{[^{}]*\}", "", value).split())

    def vnr_shot_tick():
        global vnr_shot_index, vnr_shot_seen, vnr_shot_changed_at
        say = renpy.get_screen("say")
        current = renpy.get_translation_identifier()
        if say is None or current is None:
            return
        spec = vnr_shot_plan["story"][vnr_shot_index]
        assert current.startswith(spec["prefix"]), "Unexpected story state: " + current
        if vnr_shot_seen != current:
            vnr_shot_seen = current
            vnr_shot_log(dialogueID=current)
            vnr_shot_changed_at = vnr_shot_time.monotonic()
        if current == spec["id"]:
            if vnr_shot_time.monotonic() - vnr_shot_changed_at < 0.65:
                return
            actual = vnr_shot_visible(str(say.scope["what"]))
            assert actual == vnr_shot_visible(spec["text"]), "Unexpected localized dialogue at: " + current + " / " + actual
            vnr_shot_capture(spec, "say")
            vnr_shot_index += 1
            if vnr_shot_index == len(vnr_shot_plan["story"]):
                renpy.quit()
            if spec.get("jump"):
                renpy.jump(spec["jump"])
        renpy.end_interaction(True)

screen vnr_shot_stepper():
    timer 0.12 repeat True action Function(vnr_shot_tick, _update_screens=False)

label vnr_shot_menu:
    python:
        assert vnr_shot_os.path.realpath(config.savedir) == vnr_shot_os.path.join(vnr_shot_dir, "saves")
        persistent.initlanguage = True
        persistent.nopause = True
        pref = renpy.game.preferences
        pref.fullscreen = False
        pref.text_cps = 0
        for mixer in ("music", "sfx", "voice"):
            pref.set_volume(mixer, 0.0)
        runtime_locale = vnr_shot_plan["runtimeLocale"]
        entry, = [item for item in language_catalog if item["code"] == runtime_locale]
        for font in ("font_1", "font_2", "font_3"):
            gui.SetPreference(font, entry[font], rebuild=False)()
        renpy.change_language(runtime_locale)
        assert pref.language == runtime_locale
        vnr_shot_log(version=config.version, saveDirectory=config.savedir, activeLocale=pref.language,
                     fonts=[gui.text_font, gui.name_text_font, gui.interface_text_font])
    if "main_menu" in vnr_shot_plan["ui"]:
        $ menu = vnr_shot_plan["ui"]["main_menu"]
        show screen main_menu
        $ renpy.pause(1.6, hard=True)
        $ vnr_shot_verify_ui(menu)
        $ vnr_shot_capture(menu, "main_menu")
        hide screen main_menu
    if "preferences/language" in vnr_shot_plan["ui"]:
        $ menu = vnr_shot_plan["ui"]["preferences/language"]
        $ pref_screen_var = "language"
        show screen preferences
        $ renpy.pause(1.0, hard=True)
        $ assert pref_screen_var == "language"
        $ registered = renpy.display.screen.get_screen_variant("pref_screen_language")
        $ assert registered.location[0].replace("\\", "/").endswith("/vnr_language_preferences.rpy"), registered.location
        $ vnr_shot_log(layoutSource=registered.location[0])

        python:
            for screen_name in ("navigation", "pref_navigation", "preferences", "quick_menu", "say", "confirm"):
                screen_def = renpy.display.screen.get_screen_variant(screen_name)
                assert screen_def.location[0].endswith("/vnr_ui_layout.rpy"), (screen_name, screen_def.location)
            vnr_shot_log(uiOverrides=True)
        $ vnr_shot_verify_ui(menu)
        $ vnr_shot_capture(menu, "preferences")
        hide screen preferences
    if not vnr_shot_plan["story"]:
        $ renpy.quit()
    $ Start("vnr_shot_story")()

label vnr_shot_story:
    $ translation_warning_languages = ()
    $ reset_relationship_points()
    show screen vnr_shot_stepper
    jump expression vnr_shot_plan["startLabel"]
