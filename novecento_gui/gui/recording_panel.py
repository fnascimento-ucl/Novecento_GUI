"""
recording_panel.py
==================

Panel always visible at the bottom of the main window (whatever tab is open)
with the recording controls:

* Folder where data is saved (+ Browse) and file name
* Format: Matlab .mat or Python .pkl
* Duration: manual stop, or fixed number of seconds (auto stop)
* Optional: set TRIGGER OUT high while recording (synchronise other devices)
* Start / Stop recording button, elapsed time and progress bar

Existing files are never overwritten: _001, _002... is appended
(data_saver.make_unique_path).

Signals (connected in gui/main_window.py)
-----------------------------------------
start_recording_requested(folder, name, extension, duration_s or 0, trigger_out)
stop_recording_requested()
"""

from __future__ import annotations

from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from . import style


class RecordingPanel(QtWidgets.QGroupBox):
    """Save location + start/stop recording."""

    start_recording_requested = QtCore.pyqtSignal(str, str, str, float, bool)
    stop_recording_requested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("Recording", parent)
        self._recording = False
        self._build_ui()
        self.set_streaming(False)

    def _build_ui(self) -> None:
        layout = QtWidgets.QGridLayout(self)
        self.edit_folder = QtWidgets.QLineEdit(str(Path.home() / "Novecento_data"))
        browse = QtWidgets.QPushButton("Browse...")
        browse.clicked.connect(self._browse_folder)
        self.edit_name = QtWidgets.QLineEdit("subject01_trial01")
        self.edit_name.setToolTip("File name without extension. If the file exists, _001, _002... is added.")
        self.combo_format = QtWidgets.QComboBox()
        self.combo_format.addItem("Matlab (.mat)", ".mat")
        self.combo_format.addItem("Python (.pkl)", ".pkl")
        self.check_fixed = QtWidgets.QCheckBox("Stop automatically after")
        self.spin_duration = style.make_spinbox(30.0, 0.5, 36000.0, 1.0, 1, "s")
        self.spin_duration.setEnabled(False)
        self.check_fixed.toggled.connect(self.spin_duration.setEnabled)
        self.check_trigger_out = QtWidgets.QCheckBox("TRIGGER OUT high while recording")
        self.check_trigger_out.setToolTip("Drives the TRIGGER BNC high during the recording\n"
                                          "(only if the BNC is used as output).")
        self.button_record = QtWidgets.QPushButton("Start recording")
        self.button_record.setMinimumHeight(36)
        self.button_record.clicked.connect(self._on_record_clicked)
        self.label_elapsed = QtWidgets.QLabel("00:00.0")
        style.set_big_font(self.label_elapsed, 14)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(10)
        self.label_last_file = QtWidgets.QLabel("")
        self.label_last_file.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)

        layout.addWidget(QtWidgets.QLabel("Folder:"), 0, 0)
        layout.addWidget(self.edit_folder, 0, 1, 1, 3)
        layout.addWidget(browse, 0, 4)
        layout.addWidget(QtWidgets.QLabel("File name:"), 1, 0)
        layout.addWidget(self.edit_name, 1, 1)
        layout.addWidget(self.combo_format, 1, 2)
        layout.addWidget(self.check_fixed, 1, 3)
        layout.addWidget(self.spin_duration, 1, 4)
        layout.addWidget(self.check_trigger_out, 2, 1)
        layout.addWidget(self.label_last_file, 2, 2, 1, 3)
        layout.addWidget(self.button_record, 0, 5, 2, 1)
        layout.addWidget(self.label_elapsed, 0, 6, 2, 1, QtCore.Qt.AlignCenter)
        layout.addWidget(self.progress, 2, 5, 1, 2)
        layout.setColumnStretch(1, 3)

    # -- actions -------------------------------------------------------------
    def _browse_folder(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Folder to save the data", self.edit_folder.text())
        if folder:
            self.edit_folder.setText(folder)

    def _on_record_clicked(self) -> None:
        if self._recording:
            self.stop_recording_requested.emit()
        else:
            duration = self.spin_duration.value() if self.check_fixed.isChecked() else 0.0
            self.start_recording_requested.emit(self.edit_folder.text().strip(), self.edit_name.text().strip(),
                                                self.combo_format.currentData(), duration,
                                                self.check_trigger_out.isChecked())

    # -- state updates (called by main_window) ---------------------------------
    def current_target(self) -> tuple[str, str, str]:
        """(folder, name, extension) currently typed in the panel."""
        return self.edit_folder.text().strip(), self.edit_name.text().strip(), self.combo_format.currentData()

    def set_streaming(self, streaming: bool) -> None:
        """Recording only possible while streaming."""
        self.button_record.setEnabled(streaming or self._recording)
        # start colour while a recording can be started, stop colour while one runs, plain otherwise
        style.set_role(self.button_record, "stop" if self._recording else "go" if streaming else "")

    def set_recording(self, recording: bool) -> None:
        self._recording = recording
        self.button_record.setText("Stop recording" if recording else "Start recording")
        style.set_role(self.button_record, "stop" if recording else "go")
        for widget in (self.edit_folder, self.edit_name, self.combo_format, self.check_fixed,
                       self.spin_duration, self.check_trigger_out):
            widget.setEnabled(not recording)
        self.spin_duration.setEnabled(not recording and self.check_fixed.isChecked())
        if recording:
            self.progress.setValue(0)
            self.label_elapsed.setText("00:00.0")

    def update_progress(self, elapsed_s: float, target_s: float) -> None:
        minutes, seconds = divmod(elapsed_s, 60)
        text = f"{int(minutes):02d}:{seconds:04.1f}"
        if target_s > 0:
            text += f" / {target_s:.0f} s"
            self.progress.setMaximum(1000)
            self.progress.setValue(int(1000 * min(1.0, elapsed_s / target_s)))
        else:
            self.progress.setMaximum(0)       # busy indicator
        self.label_elapsed.setText(text)

    def show_saved_file(self, path: str) -> None:
        self.label_last_file.setText(f"Last file: {path}")
        self.progress.setMaximum(1000)
        self.progress.setValue(0)

    def increment_file_name(self) -> None:
        """After saving, suggest the next name: trial01 -> trial02 (if it ends with a number)."""
        name = self.edit_name.text()
        digits = len(name) - len(name.rstrip("0123456789"))
        if digits:
            number = int(name[-digits:]) + 1
            self.edit_name.setText(name[:-digits] + str(number).zfill(digits))
