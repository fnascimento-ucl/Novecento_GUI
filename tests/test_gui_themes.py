"""
Themes in the running program (headless, with the simulator): every theme is
applied while data is streaming and each tab must take its colours without being
rebuilt; streaming is stopped and started again after a change; then the
Appearance window is used the way a user would (change a colour of a built-in
theme, rename, export, import, delete). Screenshots of every theme are saved to
``tests/screenshots/themes``.

The appearance settings are kept in a temporary folder: the user's own settings
file is never read or written.

Run from the project root:   python tests/test_gui_themes.py

By default it runs off-screen (no text is drawn in the screenshots). For
screenshots with text, in cmd:   set QT_QPA_PLATFORM=windows && python tests/test_gui_themes.py
"""

import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SETTINGS_FOLDER = tempfile.mkdtemp(prefix="novecento_gui_settings_")
os.environ["NOVECENTO_GUI_SETTINGS_DIR"] = SETTINGS_FOLDER      # nothing may reach the user's file
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pyqtgraph as pg  # noqa: E402
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

from novecento_gui.gui import style, themes  # noqa: E402
from novecento_gui.gui.main_window import MainWindow  # noqa: E402

ERRORS = []


def excepthook(exc_type, exc, tb):
    ERRORS.append("".join(traceback.format_exception(exc_type, exc, tb)))
    sys.__excepthook__(exc_type, exc, tb)


def wait(seconds):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec_()


def name_of(color) -> str:
    return pg.mkColor(color).name()


def check_theme_on_screen(win, theme):
    """Every tab shows the colours of ``theme``."""
    app = QtWidgets.QApplication.instance()
    assert style.current_theme is theme and win.appearance.active() is theme
    # window: palette for a styled theme, the standard one otherwise
    window_color = app.palette().color(QtGui.QPalette.Window).name()
    if theme.styled:
        assert window_color == theme.window, (theme.name, window_color)
        assert app.palette().color(QtGui.QPalette.Highlight).name() == theme.accent
        assert f"background-color: {theme.header}" in app.styleSheet()
    else:
        assert window_color == style.standard_palette().color(QtGui.QPalette.Window).name()
        assert "QMenuBar" not in app.styleSheet()
    assert f'QPushButton[role="go"] {{ background-color: {theme.go}' in app.styleSheet()
    # streaming: backgrounds, axes and traces
    st = win.streaming_tab
    assert st._probe_plots and st._aux_curves
    for i, (widget, curve) in enumerate(st._probe_plots.values()):
        assert widget.backgroundBrush().color().name() == theme.plot_background, theme.name
        assert name_of(curve.opts["pen"].color()) == theme.traces[i % len(theme.traces)]
        assert widget.getPlotItem().getAxis("left").pen().color().name() == theme.plot_foreground
        assert widget.getPlotItem().titleLabel.opts["color"] == theme.plot_foreground
        assert curve.getData()[0] is not None and curve.getData()[0].size > 100, "traces lost"
    assert st.aux_widget.backgroundBrush().color().name() == theme.plot_background
    assert all(label.opts["color"] == theme.plot_foreground for label in st._aux_labels)
    # force feedback: panel, lines, cursor
    ft = win.force_tab
    plot = ft.panel.plot
    assert plot.backgroundBrush().color().name() == theme.feedback_background
    assert name_of(plot.target_curve.opts["pen"].color()) == theme.feedback_target
    assert name_of(plot.force_curve.opts["pen"].color()) == theme.feedback_force
    assert plot.cursor.opts["symbol"] == theme.cursor_symbol
    assert name_of(plot.cursor.opts["brush"].color()) == theme.feedback_cursor
    assert abs(plot.cursor.opts["size"] - 4 * 3 * theme.cursor_scale) < 1e-6          # docked panel
    assert abs(plot.force_curve.opts["pen"].widthF() - 3 * theme.feedback_line_scale) < 1e-6
    assert theme.feedback_background in ft.panel.styleSheet()
    assert ft.trajectory_preview.backgroundBrush().color().name() == theme.plot_background
    assert name_of(ft.trajectory_curve.opts["pen"].color()) == theme.target_on_plot
    # evoked potentials: the newest stimulus keeps its highlight, in the colours of the theme
    et = win.evoked_tab
    assert et.stimulus_plots.backgroundBrush().color().name() == theme.plot_background
    assert et.average_plot.backgroundBrush().color().name() == theme.plot_background
    newest = et._slots[(et._next_slot - 1) % len(et._slots)]
    assert newest["p2p"] is not None, "no stimulus yet"
    assert name_of(newest["curves"][0].opts["pen"].color()) == theme.highlight[0]
    assert theme.highlight_banner in newest["plot"].titleLabel.text
    older = [slot for slot in et._slots if slot is not newest and slot["p2p"] is not None]
    assert older and all(name_of(slot["curves"][0].opts["pen"].color()) == theme.traces[0] for slot in older)
    assert name_of(et._average_curves[1].opts["pen"].color()) == theme.traces[1]
    assert theme.traces[0] in et.average_plot.getPlotItem().titleLabel.text
    legend = et.average_plot.getPlotItem().legend
    assert legend.items and all(name_of(label.opts["color"]) == theme.plot_foreground for _s, label in legend.items)
    assert all(theme.plot_foreground in label.item.toHtml() for _s, label in legend.items), "legend not redrawn"
    # noise check: colour scale of the theme, map still filled
    nt = win.noise_tab
    assert nt.graphics.backgroundBrush().color().name() == theme.plot_background
    scale_colors = [name_of(c) for c in nt.scale.colormap.getColors(mode="qcolor")]
    assert scale_colors == theme.noise_scale, (theme.name, scale_colors)
    # View > Theme: the chosen theme is the ticked one
    ticked = [action.data() for action in win._theme_actions.actions() if action.isChecked()]
    assert ticked == [theme.name], ticked


def main():
    sys.excepthook = excepthook
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(sys.argv)
    settings_file = os.path.join(SETTINGS_FOLDER, themes.SETTINGS_FILE)
    settings = themes.load_settings(settings_file)
    assert settings.theme == "UCL" and not os.path.exists(settings_file)
    style.configure_pyqtgraph(settings.active())
    shots = os.path.join(ROOT, "tests", "screenshots", "themes")
    os.makedirs(shots, exist_ok=True)
    QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: ERRORS.append(f"warning dialog: {a[1:3]}"))
    QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes)
    QtWidgets.QMessageBox.show = lambda self: None

    win = MainWindow(start_simulated=True, appearance=settings)
    win.resize(1600, 1000)
    win.show()
    os.chdir(tempfile.mkdtemp(prefix="novecento_gui_"))
    win.recording_panel.edit_folder.setText("recordings")
    assert [a.data() for a in win._theme_actions.actions()] == list(themes.BUILT_IN)
    win._start_streaming()
    wait(0.5)
    assert win.controller.is_streaming, "streaming did not start"
    st, ft, et, nt = win.streaming_tab, win.force_tab, win.evoked_tab, win.noise_tab
    ft.spin_offset.setValue(0.25)
    ft.spin_mvc.setValue(9.0)
    ft.spin_half_window.setValue(4.0)
    et._add_channel_row()
    et._rows[-1]["type"].setCurrentIndex(1)
    et._rows[-1]["a"].setValue(30)
    et._rows[-1]["b"].setValue(34)
    et.check_enable.setChecked(True)
    win.tabs.setCurrentWidget(st)
    wait(4.6)                                    # two stimuli: one older subplot and the newest
    st._auto_spacing()
    ft._start_trajectory()
    wait(1.5)
    assert win.controller.is_recording
    assert win.recording_panel.button_record.property("role") == "stop"

    tabs = (("streaming", st), ("force", ft), ("evoked", et), ("noise", nt))
    widgets_before = (list(st._probe_plots.values()), ft.panel, et._slots[0]["plot"])
    for name, theme in settings.themes().items():
        win.set_theme(name)
        wait(0.4)
        check_theme_on_screen(win, theme)
        for tab_name, tab in tabs:
            win.tabs.setCurrentWidget(tab)
            wait(0.5)
            win.grab().save(os.path.join(shots, f"{name.replace(' ', '_')}_{tab_name}.png"))
        # the subject's window, detached, in this theme
        ft.detach_feedback()
        wait(0.6)
        window = ft.feedback_window
        assert theme.feedback_background in window.styleSheet()
        assert abs(ft.panel.plot.cursor.opts["size"] - 4 * 6 * theme.cursor_scale) < 1e-6     # big when detached
        window.resize(1280, 720)
        wait(0.4)
        window.grab().save(os.path.join(shots, f"{name.replace(' ', '_')}_feedback_window.png"))
        if name == "Paediatric":                 # changing theme while it is detached recolours it too
            win.set_theme("Classic")
            wait(0.3)
            assert themes.BUILT_IN["Classic"].feedback_background in window.styleSheet()
            assert ft.panel.plot.cursor.opts["symbol"] == "o"
            win.set_theme(name)
            wait(0.3)
            assert ft.panel.plot.cursor.opts["symbol"] == "star"
        window.close()
        assert not ft.is_detached
        win.tabs.setCurrentWidget(win.setup_tab)
        wait(0.3)
        win.grab().save(os.path.join(shots, f"{name.replace(' ', '_')}_setup.png"))
    # nothing was rebuilt: the same plot objects, still receiving data
    assert widgets_before == (list(st._probe_plots.values()), ft.panel, et._slots[0]["plot"])
    assert win.controller.is_streaming
    assert os.path.exists(settings_file), "the chosen theme was not saved"
    assert themes.load_settings(settings_file).theme == list(settings.themes())[-1]

    # stop and start streaming in a theme other than the one the window was built in
    win.set_theme("UCL dark purple")
    dark = themes.BUILT_IN["UCL dark purple"]
    if win.controller.is_recording:
        ft._stop_trajectory()
        wait(0.5)
    win.controller.stop_streaming()
    wait(0.5)
    assert not win.controller.is_streaming
    assert win.recording_panel.button_record.property("role") in ("", None)
    win._start_streaming()
    wait(2.0)
    assert win.controller.is_streaming and win.recording_panel.button_record.property("role") == "go"
    for i, (widget, curve) in enumerate(st._probe_plots.values()):      # plots made again, in the new theme
        assert widget.backgroundBrush().color().name() == dark.plot_background
        assert name_of(curve.opts["pen"].color()) == dark.traces[i]
        assert curve.getData()[0].size > 100
    win.tabs.setCurrentWidget(nt)
    wait(1.2)
    assert all(panel.values.size and all(v == v for v in panel.values) for panel in nt._panels.values())

    # ---- the Appearance window ------------------------------------------------------
    dialog = win.show_appearance()
    wait(0.3)
    assert dialog.isVisible() and dialog.combo_theme.currentData() == "UCL dark purple"
    assert not dialog.button_delete.isEnabled() and not dialog.button_rename.isEnabled()
    assert "colour blindness" in dialog.label_problems.text() and "Worth checking" not in dialog.label_problems.text()
    dialog.select_theme("UCL")
    assert style.current_theme is themes.BUILT_IN["UCL"] and dialog._color_buttons["text"].color() == "#361a54"
    assert len(dialog._list_buttons["traces"]) == 8 and len(dialog._list_buttons["noise_scale"]) == 5
    # changing a colour of a built-in theme makes a copy; the built-in theme stays
    dialog.set_color("feedback_target", "#ffffff")
    mine = win.appearance.active()
    assert mine.name == "My UCL" and mine.feedback_target == "#ffffff" and not win.appearance.is_built_in(mine.name)
    assert themes.BUILT_IN["UCL"].feedback_target == themes.UCL_MID_PURPLE
    assert name_of(ft.panel.plot.target_curve.opts["pen"].color()) == "#ffffff"
    assert dialog.combo_theme.currentData() == "My UCL" and dialog.button_delete.isEnabled()
    assert [a.data() for a in win._theme_actions.actions()] == list(themes.BUILT_IN) + ["My UCL"]
    assert "My UCL" in themes.load_settings(settings_file).custom_themes, "the change was not saved at once"
    # further changes go to the same theme (no second copy)
    dialog.set_list_color("traces", 0, "#000000")
    dialog.set_option("cursor_symbol", "star")
    dialog.set_option("cursor_scale", 2.0)
    dialog.set_color("window", "#eedeff")
    assert list(win.appearance.custom_themes) == ["My UCL"]
    win.tabs.setCurrentWidget(st)
    wait(0.4)
    assert name_of(list(st._probe_plots.values())[0][1].opts["pen"].color()) == "#000000"
    assert ft.panel.plot.cursor.opts["symbol"] == "star" and ft.panel.plot.cursor.opts["size"] == 24
    assert app.palette().color(QtGui.QPalette.Window).name() == "#eedeff"
    assert dialog.combo_cursor.currentData() == "star" and dialog._list_buttons["traces"][0].color() == "#000000"
    # a colour that cannot be read is reported
    dialog.set_color("text", "#ddbdff")
    assert "Worth checking" in dialog.label_problems.text() and "Text on the window" in dialog.label_problems.text()
    dialog.set_color("text", "#361a54")
    assert "Worth checking" not in dialog.label_problems.text()
    # the standard look for windows and buttons, plots still in the colours of the theme
    dialog.set_option("styled", False)
    assert "QMenuBar" not in app.styleSheet() and not dialog._color_buttons["window"].isEnabled()
    assert dialog._color_buttons["plot_background"].isEnabled()
    dialog.set_option("styled", True)
    assert "QMenuBar" in app.styleSheet() and dialog._color_buttons["window"].isEnabled()
    dialog.resize(dialog.width(), 900)
    wait(0.4)
    dialog.grab().save(os.path.join(shots, "appearance_window.png"))
    # rename, export, import, delete
    assert not dialog.rename_theme("UCL") and not dialog.rename_theme("  ") and dialog.rename_theme("Lab 3")
    assert win.appearance.theme == "Lab 3" and list(win.appearance.custom_themes) == ["Lab 3"]
    assert [a.data() for a in win._theme_actions.actions()][-1] == "Lab 3"
    exported = os.path.join(SETTINGS_FOLDER, "Lab 3.json")
    dialog.export_theme_file(exported)
    imported = dialog.import_theme_file(exported)
    assert imported.name == "Lab 3 2" and imported.traces[0] == "#000000" and win.appearance.theme == "Lab 3 2"
    try:
        dialog.import_theme_file(settings_file)             # a settings file is not a theme file
    except ValueError as error:
        assert "not a theme file" in str(error)
    else:
        raise AssertionError("a wrong file was imported")
    dialog.delete_theme()
    assert win.appearance.theme == "UCL" and list(win.appearance.custom_themes) == ["Lab 3"]
    assert style.current_theme is themes.BUILT_IN["UCL"]
    check_colors = name_of(list(st._probe_plots.values())[0][1].opts["pen"].color())
    assert check_colors == themes.TRACES_ON_LIGHT[0], check_colors
    # the View menu changes the theme too, and the open window follows
    win.set_theme("Paediatric")
    assert dialog.combo_theme.currentData() == "Paediatric" and dialog.spin_radius.value() == 10
    # copy with a name; text size is kept for the next start
    copy = dialog.copy_theme("Clinic")
    assert copy.name == "Clinic" and copy.cursor_symbol == "star" and win.appearance.theme == "Clinic"
    dialog.combo_text_scale.setCurrentIndex(dialog.combo_text_scale.findData(1.15))
    dialog._on_text_changed(0)
    assert "next start" in dialog.label_restart.text()
    saved = themes.load_settings(settings_file)
    assert saved.theme == "Clinic" and saved.text_scale == 1.15 and list(saved.custom_themes) == ["Lab 3", "Clinic"]
    assert not saved.problem
    assert win.controller.is_streaming

    win.close()
    assert not dialog.isVisible()
    if ERRORS:
        print("\n".join(ERRORS))
        raise SystemExit("ERRORS during GUI theme test")
    print("GUI theme test PASSED. Screenshots in", shots)


if __name__ == "__main__":
    main()
