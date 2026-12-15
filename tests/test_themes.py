"""
Themes (gui/themes.py) without any window: the built-in themes are valid and
readable, a theme survives being written to a file and read back, wrong files
are refused with a sentence, and the settings file keeps the user's own themes.

Nothing here touches the user's real settings file: every file is in a temporary
folder.

Run from the project root:  python tests/test_themes.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novecento_gui.gui import themes  # noqa: E402
from novecento_gui.gui.themes import Theme  # noqa: E402

COLOR_FIELDS = [name for _group, entries in themes.COLOR_GROUPS for name, _label in entries]


def test_colour_arithmetic():
    assert abs(themes.contrast("#000000", "#ffffff") - 21.0) < 1e-9
    assert abs(themes.contrast("#361a54", "#361a54") - 1.0) < 1e-9
    # pairs published in the UCL visual guidelines: 14:1, 4.5:1, 5.39:1, 8.9:1, 11.5:1
    for front, back, published in (("#fafafa", "#361a54", 14.0), ("#993bff", "#ffffff", 4.5),
                                   ("#361a54", "#ba82ff", 5.39), ("#361a54", "#ddbdff", 8.9),
                                   ("#361a54", "#eedeff", 11.5)):
        assert abs(themes.contrast(front, back) - published) < 0.35, (front, back, themes.contrast(front, back))
    assert themes.blend("#000000", "#ffffff", 0.0) == "#000000" and themes.blend("#000000", "#ffffff", 1.0) == "#ffffff"
    assert themes.blend("#000000", "#ffffff", 0.5) == "#808080"
    assert themes.is_color("#12abEF") and not themes.is_color("#12abE") and not themes.is_color("red")
    assert not themes.is_color(None) and not themes.is_color("#12abEG")
    # red and green of the classic traces: far apart for normal vision, close with red-green colour blindness
    assert themes.color_difference("#d62728", "#2ca02c") > 30
    assert themes.colorblind_difference("#d62728", "#2ca02c") < themes.LOOK_ALIKE
    assert themes.color_difference("#123456", "#123456") == 0.0
    # a colour that cannot be seen on its background is moved until it can
    assert themes.readable_on("#f5c242", "#ffffff") != "#f5c242"
    assert themes.contrast(themes.readable_on("#f5c242", "#ffffff"), "#ffffff") >= themes.MARK_CONTRAST
    assert themes.readable_on("#ba82ff", "#361a54") == "#ba82ff"


def test_built_in_themes():
    assert list(themes.BUILT_IN)[0] == themes.DEFAULT_THEME == "UCL"
    assert {"UCL", "UCL pale purple", "UCL dark purple", "Paediatric", "Classic"} == set(themes.BUILT_IN)
    for name, theme in themes.BUILT_IN.items():
        assert theme.name == name and theme.description
        for field in COLOR_FIELDS:
            assert themes.is_color(getattr(theme, field)), (name, field)
        for field in themes.LIST_FIELD_NAMES:
            assert len(getattr(theme, field)) >= 3 and all(themes.is_color(c) for c in getattr(theme, field))
        assert theme.cursor_symbol in themes.CURSOR_SYMBOLS
        for hint in (theme.muted_text,):
            assert themes.contrast(hint, theme.window) >= themes.TEXT_CONTRAST, (name, hint)
        assert themes.contrast(theme.target_on_plot, theme.plot_background) >= themes.MARK_CONTRAST
        if name != "Classic":
            assert theme.styled and theme.problems() == [], (name, theme.problems())
            assert len(theme.traces) == 8
    # Classic is the look of version 1.0.0, kept as it was, with what the checks say about it
    classic = themes.BUILT_IN["Classic"]
    assert not classic.styled and classic.traces == themes.TRACES_CLASSIC
    assert classic.feedback_background == "#3c3f41" and classic.feedback_target == "#f5c242"
    assert any("colour blindness" in p for p in classic.problems())
    # the UCL themes only use text / background pairs that the guidelines allow
    ucl = themes.BUILT_IN["UCL"]
    assert (ucl.text, ucl.header, ucl.header_text) == (themes.UCL_DARK_PURPLE, themes.UCL_DARK_PURPLE, themes.UCL_WHITE)
    assert (ucl.accent, ucl.accent_text) == (themes.UCL_BRIGHT_PURPLE, themes.UCL_WHITE)
    dark = themes.BUILT_IN["UCL dark purple"]
    assert dark.is_dark and (dark.accent, dark.accent_text) == (themes.UCL_MID_PURPLE, themes.UCL_DARK_PURPLE)
    assert dark.highlight_banner == themes.UCL_HERITAGE_BLUE and dark.highlight_banner_text == themes.UCL_DARK_PURPLE
    child = themes.BUILT_IN["Paediatric"]
    assert child.cursor_symbol == "star" and child.cursor_scale > 1.5 and child.corner_radius >= 8


def test_problems_are_reported():
    theme = themes.BUILT_IN["UCL"].copy(name="Test")
    assert theme.problems() == []
    theme.text = "#ddbdff"                              # light purple text on white
    assert any(p.startswith("Text on the window background") for p in theme.problems())
    theme = themes.BUILT_IN["UCL"].copy(name="Test", feedback_force=themes.BUILT_IN["UCL"].feedback_target)
    assert any("target and force look alike" in p for p in theme.problems())
    theme = themes.BUILT_IN["UCL"].copy(name="Test", noise_scale=["#eedeff", "#361a54", "#ddbdff"])
    assert any(p.startswith("Noise map") for p in theme.problems())
    theme = themes.BUILT_IN["UCL"].copy(name="Test", traces=["#ffff66", "#1f6fd0"])
    assert any(p.startswith("Trace colour 1: faint") for p in theme.problems())
    # a copy does not share its lists with the theme it was made from
    theme = themes.BUILT_IN["UCL"].copy(name="Test")
    theme.traces[0] = "#000000"
    assert themes.BUILT_IN["UCL"].traces[0] == themes.TRACES_ON_LIGHT[0] != "#000000"


def test_theme_files():
    with tempfile.TemporaryDirectory() as folder:
        for theme in themes.BUILT_IN.values():
            path = Path(folder) / "one.json"
            themes.export_theme(theme, path)
            assert themes.import_theme(path) == theme, theme.name
        # values are tidied when read: capitals, numbers out of range, entries of other versions
        data = themes.BUILT_IN["Paediatric"].to_dict()
        data.update(window="#FFF9EC", cursor_scale=99, corner_radius=-3, not_a_setting=1, kind=themes.THEME_FILE_KIND)
        path.write_text(json.dumps(data), encoding="utf-8")
        read = themes.import_theme(path)
        assert read.window == "#fff9ec" and read.cursor_scale == 4.0 and read.corner_radius == 0
        # a file with fewer settings takes the Classic values for the rest
        path.write_text(json.dumps({"kind": themes.THEME_FILE_KIND, "name": "Short", "text": "#112233"}), encoding="utf-8")
        short = themes.import_theme(path)
        assert short.name == "Short" and short.text == "#112233" and short.traces == themes.TRACES_CLASSIC
        # wrong files are refused with a sentence, never an unexplained error
        wrong = [("not json at all", "could not be read"),
                 (json.dumps({"name": "No kind"}), "not a theme file"),
                 (json.dumps([1, 2]), "not a theme file"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "x", "text": "blue"}), "'text'"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "x", "traces": []}), "'traces'"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "x", "traces": ["#12"]}), "'traces'"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "x", "cursor_scale": "big"}), "'cursor_scale'"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "x", "cursor_symbol": "moon"}), "'cursor_symbol'"),
                 (json.dumps({"kind": themes.THEME_FILE_KIND, "name": "  "}), "no name")]
        for content, expected in wrong:
            path.write_text(content, encoding="utf-8")
            try:
                themes.import_theme(path)
            except ValueError as error:
                assert expected in str(error), (content, str(error))
            else:
                raise AssertionError(f"accepted: {content}")
        try:
            themes.import_theme(Path(folder) / "missing.json")
        except ValueError as error:
            assert "could not be read" in str(error)
        else:
            raise AssertionError("a missing file was accepted")


def test_settings_file():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sub" / themes.SETTINGS_FILE
        settings = themes.load_settings(path)                   # no file yet: defaults, nothing written
        assert settings.theme == "UCL" and settings.custom_themes == {} and not settings.problem
        assert settings.active() is themes.BUILT_IN["UCL"] and not path.exists()
        mine = settings.add_custom(themes.BUILT_IN["Paediatric"].copy(name="Ward 3", feedback_cursor="#ffffff"))
        settings.theme, settings.text_scale = mine.name, 1.15
        settings.save()
        assert path.exists() and not list(path.parent.glob("*.tmp"))
        again = themes.load_settings(path)
        assert again.theme == "Ward 3" and again.text_scale == 1.15 and not again.problem
        assert again.active() == mine and again.active().feedback_cursor == "#ffffff"
        assert list(again.themes()) == list(themes.BUILT_IN) + ["Ward 3"]
        # a theme can never take the name of a built-in one
        renamed = again.add_custom(themes.BUILT_IN["UCL"].copy(text="#000000"))
        assert renamed.name == "UCL 2" and again.themes()["UCL"].text == themes.UCL_DARK_PURPLE
        assert again.free_name("Ward 3") == "Ward 3 2" and again.free_name("New") == "New"
        # deleting the chosen theme goes back to the default one
        again.remove_custom("Ward 3")
        assert again.theme == "UCL" and "Ward 3" not in again.themes()
        # a damaged file never stops the program: defaults, and a sentence saying why
        path.write_text("{ this is not json", encoding="utf-8")
        damaged = themes.load_settings(path)
        assert damaged.theme == "UCL" and "could not be read" in damaged.problem
        # one wrong theme is skipped, the others are kept; a built-in name in the file is ignored
        good = themes.BUILT_IN["Classic"].copy(name="Good").to_dict()
        fake_ucl = themes.BUILT_IN["Classic"].copy(name="UCL").to_dict()
        path.write_text(json.dumps({"theme": "Gone", "text_scale": 50, "custom_themes": [
            good, {"name": "Bad", "text": "nonsense"}, fake_ucl]}), encoding="utf-8")
        partly = themes.load_settings(path)
        assert list(partly.custom_themes) == ["Good"] and "skipped" in partly.problem
        assert partly.theme == "UCL" and partly.themes()["UCL"].styled and partly.text_scale == 2.0
        # settings kept in memory only never write anything
        memory = themes.AppearanceSettings()
        memory.add_custom(themes.BUILT_IN["UCL"].copy(name="Temporary"))
        memory.save()
        assert memory.path is None
    # the folder of the real file can be moved with an environment variable
    before = os.environ.get("NOVECENTO_GUI_SETTINGS_DIR")
    os.environ["NOVECENTO_GUI_SETTINGS_DIR"] = "somewhere"
    try:
        assert themes.settings_folder() == Path("somewhere")
    finally:
        if before is None:
            del os.environ["NOVECENTO_GUI_SETTINGS_DIR"]
        else:
            os.environ["NOVECENTO_GUI_SETTINGS_DIR"] = before


if __name__ == "__main__":
    for test in (test_colour_arithmetic, test_built_in_themes, test_problems_are_reported, test_theme_files,
                 test_settings_file):
        test()
        print("PASSED", test.__name__)
