"""
GUI smoke test (runs headless): opens the main window with the simulator,
streams, measures offset/MVC, runs a trajectory with recording, enables the
evoked potentials, runs a noise rest check, and saves screenshots of every tab
to ``tests/screenshots``.

Run from the project root:   python tests/test_gui_smoke.py

By default it runs off-screen (Qt "offscreen" platform: no text is drawn in the
screenshots). To see the windows and get screenshots with text, run it with the
normal platform, e.g. in cmd:   set QT_QPA_PLATFORM=windows && python tests/test_gui_smoke.py
"""

import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5 import QtCore, QtWidgets  # noqa: E402

from novecento_gui.gui import style  # noqa: E402
from novecento_gui.gui.main_window import MainWindow  # noqa: E402

ERRORS = []


def excepthook(exc_type, exc, tb):
    ERRORS.append("".join(traceback.format_exception(exc_type, exc, tb)))
    sys.__excepthook__(exc_type, exc, tb)


def wait(seconds):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec_()


def main():
    sys.excepthook = excepthook
    # Same attributes as main.py: needed for correct drawing on mixed-DPI monitors
    # (e.g. the feedback panel detached to a 300 % scaled second screen)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    app = QtWidgets.QApplication(sys.argv)
    style.configure_pyqtgraph()
    shots = os.path.join(ROOT, "tests", "screenshots")
    os.makedirs(shots, exist_ok=True)
    # Never block on message boxes in the headless test
    QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: ERRORS.append(f"warning dialog: {a[1:3]}"))
    QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes)
    # QMessageBox.show() crashes on Qt's headless platforms (offscreen/minimal) on Windows,
    # so the dialog is created normally but not shown; its text is checked below.
    QtWidgets.QMessageBox.show = lambda self: None

    win = MainWindow(start_simulated=True)
    win.resize(1600, 1000)
    win.show()
    # Record into ./recordings of a temporary working folder: the panel then shows
    # a neutral relative path (these screenshots are also used in the README)
    os.chdir(tempfile.mkdtemp(prefix="novecento_gui_"))
    folder = "recordings"
    win.recording_panel.edit_folder.setText(folder)
    wait(0.3)
    win.setup_tab.check_quaternions.setChecked(True)
    # Opening the Streaming tab before streaming must not leave the EMG plots squashed
    win.tabs.setCurrentWidget(win.streaming_tab)
    wait(0.2)
    win.tabs.setCurrentWidget(win.setup_tab)
    win._start_streaming()
    wait(0.5)
    assert win.controller.is_streaming, "streaming did not start"
    wait(3.0)
    win.tabs.setCurrentWidget(win.streaming_tab)
    win.streaming_tab._auto_spacing()
    wait(0.8)
    emg_height, aux_height = win.streaming_tab.plot_splitter.sizes()
    assert emg_height > 2 * aux_height, f"EMG plots squashed: {emg_height} px above {aux_height} px of AUX"
    # RMS of the last second beside the traces (right axis of every probe)
    for idx, (widget, _curve) in win.streaming_tab._probe_plots.items():
        labels = [text for _pos, text in widget.getPlotItem().getAxis("right")._tickLevels[0]]
        assert labels and all(float(text.split()[-1]) > 0 for text in labels), (idx, labels[:3])
    win.grab().save(os.path.join(shots, "2_streaming.png"))

    # Force: offset and MVC (simulated contraction), then trajectory + recording
    win.tabs.setCurrentWidget(win.force_tab)
    ft = win.force_tab
    ft.spin_offset.setValue(0.25)
    ft.spin_mvc.setValue(1.8)
    ft.spin_rest_start.setValue(1)
    ft.spin_ramp_up.setValue(1)
    ft.spin_plateau.setValue(1)
    ft.spin_ramp_down.setValue(1)
    ft.spin_rest_end.setValue(1)
    ft.spin_half_window.setValue(2.0)            # scrolling view +/-2 s (default 5 s)
    ft._start_trajectory()
    assert ft.panel.plot.mode == "scroll"
    wait(2.0)
    win.grab().save(os.path.join(shots, "3_force_feedback_docked.png"))
    # Detach the feedback panel into its own window, keep operating the GUI
    ft.detach_feedback()
    assert ft.is_detached and ft.panel.window() is ft.feedback_window
    wait(1.5)
    ft.feedback_window.grab().save(os.path.join(shots, "3b_feedback_detached.png"))
    win.grab().save(os.path.join(shots, "3c_force_tab_while_detached.png"))
    wait(2.1)
    assert not win.controller.is_recording, "trajectory recording did not stop automatically"
    # Closing the detached window docks the panel back
    ft.feedback_window.close()
    assert not ft.is_detached and ft.panel.window() is win and ft.panel.isVisible()
    # Target types: the noise target shows its own settings and a preview on a 10 ms grid
    assert ft.combo_shape.currentData() == "trapezoid" and not ft.spin_noise_seed.isVisible()
    ft.combo_shape.setCurrentIndex(ft.combo_shape.findData("noise"))
    assert ft.spin_noise_seed.isVisible() and not ft.spin_plateau.isVisible()
    assert ft.trajectory_curve.getData()[0].size > 1000 and ft._trajectory_parameters().shape == "noise"
    wait(0.3)
    win.grab().save(os.path.join(shots, "3d_force_noise_target.png"))
    ft.combo_shape.setCurrentIndex(ft.combo_shape.findData("trapezoid"))
    assert ft.spin_plateau.isVisible() and ft._trajectory_parameters().to_dict()["shape"] == "trapezoid"

    # Evoked potentials
    win.tabs.setCurrentWidget(win.evoked_tab)
    et = win.evoked_tab
    et._add_channel_row()
    et._rows[-1]["type"].setCurrentIndex(1)
    et._rows[-1]["a"].setValue(30)
    et._rows[-1]["b"].setValue(34)
    et.check_enable.setChecked(True)
    wait(10.5)                                   # 5 stimuli -> the 5th overwrites subplot 1
    win.grab().save(os.path.join(shots, "4_evoked.png"))
    ep = et.processor
    assert len(et._slots) == 4 and len(et._average_curves) == 2
    assert et._next_slot == ep.stimulus_count % 4, (et._next_slot, ep.stimulus_count)
    assert ep.stimulus_count >= 5, (f"stimuli: {ep.stimulus_count} enabled={ep.enabled} specs={ep.specs} "
                                    f"buf={ep._buffer.total_written} pending={ep._pending_triggers} "
                                    f"trigger={win.controller.config.trigger} streaming={win.controller.is_streaming}")

    # Noise check: live map, then a short rest check that freezes the result
    win.tabs.setCurrentWidget(win.noise_tab)
    nt = win.noise_tab
    wait(1.5)
    assert all(panel.values.size and all(v == v for v in panel.values) for panel in nt._panels.values())
    nt.spin_duration.setValue(1)
    nt.button_check.click()
    wait(1.6)
    result = win.controller.noise_monitor.last_result
    assert result is not None and nt.radio_result.isChecked(), "rest check did not finish"
    assert [p.rms_uv.size for p in result.probes] == [p.n_bio_channels
                                                      for p in win.controller.config.active_probes()]
    win.grab().save(os.path.join(shots, "5_noise_check.png"))

    # Interruption warning during a manual recording
    win.recording_panel.button_record.click()
    wait(1.0)
    win.controller.simulate_stall()
    wait(win.controller.STALL_TIMEOUT_S + 1.0)
    assert not win.controller.is_streaming
    box = getattr(win, "_interruption_box", None)
    assert box is not None and "saved" in box.text(), "no interruption warning"
    print("Interruption warning text:", box.text(), sep="\n")
    win.tabs.setCurrentWidget(win.setup_tab)
    wait(0.2)
    win.grab().save(os.path.join(shots, "1_setup.png"))
    saved = sorted(os.listdir(folder))
    print("Saved files:", saved)
    assert len(saved) == 2, saved
    win.close()
    if ERRORS:
        print("\n".join(ERRORS))
        raise SystemExit("ERRORS during GUI test")
    print("GUI smoke test PASSED. Screenshots in", shots)


if __name__ == "__main__":
    main()
