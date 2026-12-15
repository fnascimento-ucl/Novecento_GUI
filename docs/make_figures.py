"""
Make the pictures of the README (docs/images/*.png) with the built-in simulator.

Run from the project root, with the environment active:

    python docs/make_figures.py

It opens the program with the simulated device, goes through every tab (setup,
streaming, a trapezoid and a noise force target, the detached feedback window,
evoked potentials, noise rest check) and saves a picture of each, then one picture
with every built-in theme side by side and one of the Appearance window. Nothing
appears on screen: the windows are drawn in memory (Qt.WA_DontShowOnScreen). It
takes about two and a half minutes. Run it again when a version changes how a tab
looks, so the README shows the program as it is (see "Making a new version" in
the README).

The pictures use the default theme, whatever theme is chosen on this computer:
the appearance settings of the user are neither read nor changed.

The pictures have the pixel size of the screen scaling of the computer that makes
them (3000 x 1900 at 200 %, 1500 x 950 at 100 %). The recording folder is shown as
the neutral relative path "recordings" (a temporary working folder is used).
"""

import os
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["NOVECENTO_GUI_SETTINGS_DIR"] = tempfile.mkdtemp(prefix="novecento_figures_settings_")

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

from novecento_gui.gui import force_feedback_window, style, themes  # noqa: E402
from novecento_gui.gui.appearance_dialog import AppearanceDialog  # noqa: E402
from novecento_gui.gui.main_window import MainWindow  # noqa: E402

IMAGES = os.path.join(ROOT, "docs", "images")
WINDOW_SIZE = (1500, 950)             # main window, in screen-independent pixels
FEEDBACK_WINDOW_SIZE = (1280, 720)    # detached feedback window
GALLERY_WINDOW_SIZE = (900, 640)      # main window in the picture of all themes (smaller: text stays readable)
GALLERY_CELL_WIDTH = 1200             # pixels of one theme in that picture
ERRORS = []


def excepthook(exc_type, exc, tb):
    ERRORS.append("".join(traceback.format_exception(exc_type, exc, tb)))
    sys.__excepthook__(exc_type, exc, tb)


def wait(seconds):
    """Let the program run (timers, data, repaints) for some time."""
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec_()


def save(widget, name):
    picture = widget.grab()
    path = os.path.join(IMAGES, name)
    assert picture.save(path), f"could not write {path}"
    print(f"{name:28s} {picture.width()} x {picture.height()}  {os.path.getsize(path) / 1024:5.0f} kB")


def set_values(pairs):
    for box, value in pairs:
        box.setValue(value)


def save_gallery(cells, name, columns=2):
    """One picture from several: ``cells`` is a list of (caption, grabbed picture)."""
    gap, caption_height = 36, 64
    images = []
    for _caption, picture in cells:
        image = picture.toImage()
        image.setDevicePixelRatio(1.0)
        images.append(image.scaledToWidth(min(GALLERY_CELL_WIDTH, image.width()), QtCore.Qt.SmoothTransformation))
    cell_width = max(image.width() for image in images)
    cell_height = max(image.height() for image in images)
    rows = -(-len(cells) // columns)
    gallery = QtGui.QImage(columns * cell_width + (columns + 1) * gap,
                           rows * (cell_height + caption_height) + (rows + 1) * gap, QtGui.QImage.Format_RGB32)
    gallery.fill(QtGui.QColor("#ffffff"))
    painter = QtGui.QPainter(gallery)
    font = QtGui.QFont()
    font.setPixelSize(34)
    font.setBold(True)
    painter.setFont(font)
    for i, ((caption, _picture), image) in enumerate(zip(cells, images)):
        x = gap + (i % columns) * (cell_width + gap)
        y = gap + (i // columns) * (cell_height + caption_height + gap)
        painter.setPen(QtGui.QColor("#303030"))
        painter.drawText(QtCore.QRect(x, y, cell_width, caption_height - 12),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, caption)
        top = y + caption_height + (cell_height - image.height()) // 2
        painter.drawImage(x + (cell_width - image.width()) // 2, top, image)
        painter.setPen(QtGui.QColor("#b0b0b0"))
        painter.drawRect(x + (cell_width - image.width()) // 2, top, image.width() - 1, image.height() - 1)
    painter.end()
    path = os.path.join(IMAGES, name)
    assert gallery.save(path), f"could not write {path}"
    print(f"{name:28s} {gallery.width()} x {gallery.height()}  {os.path.getsize(path) / 1024:5.0f} kB")


def main():
    sys.excepthook = excepthook
    # Same attributes and style as main.py
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    style.configure_pyqtgraph()
    os.makedirs(IMAGES, exist_ok=True)
    # Never wait for somebody to answer a message box
    QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: ERRORS.append(f"warning dialog: {a[1:3]}"))
    QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: None)
    QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes)
    # The detached feedback window is drawn in memory too
    show_feedback_window = force_feedback_window.ForceFeedbackWindow.show

    def show_hidden(window):
        window.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
        show_feedback_window(window)

    force_feedback_window.ForceFeedbackWindow.show = show_hidden

    win = MainWindow(start_simulated=True)        # appearance settings in memory only
    assert win.appearance.path is None and style.current_theme.name == themes.DEFAULT_THEME
    win.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
    win.resize(*WINDOW_SIZE)
    win.show()
    os.chdir(tempfile.mkdtemp(prefix="novecento_figures_"))
    win.recording_panel.edit_folder.setText("recordings")
    wait(0.3)

    # Time of the stream, in seconds since "Start streaming". The simulator repeats one
    # contraction every 30 s (rest 0-5 s, ramp up 5-10 s, hold 10-20 s, ramp down 20-25 s,
    # rest 25-30 s; 1.8 V at the top), so the force targets below are started at 30 s and
    # 90 s: the simulated force then follows them like a subject would.
    stream = {"s": 0.0}
    win.controller.chunk_processed.connect(
        lambda p: stream.update(s=(p.first_sample_index + p.n_samples) / p.chunk.sampling_frequency))

    def wait_until(second):
        while stream["s"] < second:
            wait(0.02)

    # ---- Setup: two electrode grids with a channel map, one bipolar probe without
    assert win._connect_device(), "could not connect to the simulated device"
    probes = win.setup_tab._probe_widgets
    probes[0]["grid"].setCurrentText("GR08MM1305")
    probes[0]["muscle"].setText("TA")
    probes[1]["grid"].setCurrentText("GR04MM3208A")
    probes[1]["muscle"].setText("SOL")
    win.tabs.setCurrentWidget(win.setup_tab)
    wait(0.5)
    save(win, "setup.png")

    # ---- Streaming, with the RMS of the last second beside each trace (rest, then EMG)
    win._start_streaming()
    wait(0.5)
    assert win.controller.is_streaming, "streaming did not start"
    win.tabs.setCurrentWidget(win.streaming_tab)
    wait_until(8.0)
    win.streaming_tab._auto_spacing()
    wait_until(9.5)
    save(win, "streaming.png")

    # ---- Force feedback: the default trapezoid (30 s, 20 %MVC) with its recording
    ft = win.force_tab
    win.tabs.setCurrentWidget(ft)
    set_values(((ft.spin_offset, 0.25), (ft.spin_mvc, 9.0)))      # 1.8 V above the offset = 20 %MVC
    wait_until(30.0)
    ft._start_trajectory()
    wait_until(43.5)                             # on the plateau
    save(win, "force_feedback.png")
    #      ... and the same target in the detached window (what the subject sees)
    ft.detach_feedback()
    ft.feedback_window.resize(*FEEDBACK_WINDOW_SIZE)
    wait_until(51.5)                             # ramp down ahead
    save(ft.feedback_window, "feedback_window.png")
    wait_until(60.8)                             # the target and its recording have ended
    assert not win.controller.is_recording, "the recording did not stop with the target"
    ft.feedback_window.close()

    # ---- Noise check: a 3 s rest check, frozen on the grid maps
    nt = win.noise_tab
    win.tabs.setCurrentWidget(nt)
    nt.spin_duration.setValue(3)
    wait_until(63.5)
    nt.button_check.click()
    wait_until(67.2)
    assert nt.radio_result.isChecked(), "the rest check did not finish"
    save(win, "noise_check.png")

    # ---- Evoked potentials: one monopolar and one bipolar channel, 5 stimuli
    et = win.evoked_tab
    win.tabs.setCurrentWidget(et)
    et._add_channel_row()
    et._rows[-1]["type"].setCurrentIndex(1)      # virtual bipolar (A - B)
    et._rows[-1]["a"].setValue(30)
    et._rows[-1]["b"].setValue(34)
    et.check_enable.setChecked(True)
    wait_until(78.5)                             # the newest stimulus is the highlighted one
    assert et.processor.stimulus_count >= 4, et.processor.stimulus_count
    save(win, "evoked_potentials.png")
    et.check_enable.setChecked(False)

    # ---- Force feedback: a noise target (random fluctuations), whole-trial view
    win.tabs.setCurrentWidget(ft)
    ft.combo_shape.setCurrentIndex(ft.combo_shape.findData("noise"))
    set_values(((ft.spin_target, 20.0), (ft.spin_rest_start, 5), (ft.spin_ramp_up, 5), (ft.spin_noise_hold, 1),
                (ft.spin_noise_duration, 8), (ft.spin_noise_sd, 1.5), (ft.spin_noise_cutoff, 1.5),
                (ft.spin_noise_seed, 8), (ft.spin_ramp_down, 5), (ft.spin_rest_end, 5)))
    ft.combo_traj_view.setCurrentIndex(ft.combo_traj_view.findData("full"))
    wait_until(90.0)
    ft._start_trajectory()
    wait_until(108.0)                            # the fluctuations are almost over
    save(win, "force_noise_target.png")
    ft._stop_trajectory()
    wait(0.8)

    # ---- Appearance window (View > Appearance...), with the default theme chosen
    dialog = AppearanceDialog(win.appearance, win)
    dialog.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
    dialog.show()
    dialog.resize(dialog.sizeHint().width() + 30, 890)
    wait(0.5)
    save(dialog, "appearance_window.png")
    dialog.close()

    # ---- Every built-in theme, on the same trapezoid, in one picture
    ft.combo_shape.setCurrentIndex(ft.combo_shape.findData("trapezoid"))
    ft.combo_traj_view.setCurrentIndex(ft.combo_traj_view.findData("scroll"))
    win.resize(*GALLERY_WINDOW_SIZE)
    wait_until(120.0)
    ft._start_trajectory()
    wait_until(132.0)                            # on the plateau until 140 s
    pictures = {}
    for name in sorted(themes.BUILT_IN, key=lambda n: n == "Paediatric"):      # Paediatric last
        win.set_theme(name)
        wait(0.7)
        pictures[name] = win.grab()
    ft.detach_feedback()                         # what the child sees
    ft.feedback_window.resize(*FEEDBACK_WINDOW_SIZE)
    wait_until(137.5)
    pictures["Paediatric: the subject's screen"] = ft.feedback_window.grab()
    ft.feedback_window.close()
    order = list(themes.BUILT_IN) + ["Paediatric: the subject's screen"]
    save_gallery([(name, pictures[name]) for name in order], "themes.png")
    ft._stop_trajectory()
    win.set_theme(themes.DEFAULT_THEME)
    wait(0.5)

    win.controller.stop_streaming()
    wait(0.3)
    win.close()
    if ERRORS:
        print("\n".join(ERRORS))
        raise SystemExit("ERRORS while making the figures")
    print("Figures written to", IMAGES)


if __name__ == "__main__":
    main()
