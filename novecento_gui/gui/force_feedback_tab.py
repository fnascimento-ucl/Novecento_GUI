"""
force_feedback_tab.py  -  TAB 3: force feedback and trajectories
================================================================

Experimenter controls for force-tracking experiments. Independent from the
EMG display tabs.

* Force signal  : channel chosen in the Setup tab ("Force channel"), live value,
                  polarity inversion, low-pass smoothing of the feedback (display only)
* Offset        : typed in, or measured as the mean during N s of rest
* MVC           : typed in, or "Record MVC": maximum (offset removed, 50 ms
                  smoothing) during the next 5 s (configurable)
* Trajectory    : "Target type" selects the shape; only the settings of that shape are shown.
                    trapezoid      target %MVC, rest start, ramp up, plateau, ramp down,
                                   rest end, repetitions (the default, as before)
                    triangle       the same without plateau
                    straight line  level and duration
                    noise          random fluctuations around the level: variability (SD),
                                   cut-off frequency, duration, seed, steady time before/after,
                                   plus ramps and rests. Same target as the lab's MATLAB
                                   feedback tool for the same settings and seed; its two
                                   built-in settings are in "Ready-made setting".
                  All with preview. "Start trajectory" can also start a recording of the
                  same length.
* Feedback      : ONE dark feedback panel (FeedbackPanel). It is docked in this tab
                  and can be DETACHED into its own window ("Detach feedback panel")
                  to move it to the subject's screen (F11 full screen) while the
                  operator keeps using all the tabs; closing that window docks it back.
                  While a trajectory runs the view SCROLLS: the current instant is in
                  the middle and the target moves from right to left (default +/-5 s),
                  or, optionally, the whole trial is shown on a fixed axis.

Processing is done by processing/force_processing.ForceProcessor (owned by
the controller); this tab only sends commands to it and plots its output.

Signals (connected in gui/main_window.py)
-----------------------------------------
record_with_trajectory_requested(float duration_s)
    -> main_window starts a fixed-duration recording with the Recording panel settings
stop_recording_requested()
    -> main_window stops the recording when the trajectory is stopped manually
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtWidgets

from ..config.acquisition_config import AcquisitionConfig
from ..data.data_chunk import ProcessedChunk
from ..processing import filters
from ..processing.downsampling import StreamDecimator, decimation_factor
from ..processing.force_processing import (MATLAB_NOISE_SETTINGS, SHAPE_LINE, SHAPE_NOISE,
                                           SHAPE_TRAPEZOID, TARGET_SHAPES, ForceProcessor,
                                           TrajectoryParameters, build_trajectory_breakpoints)
from ..processing.ring_buffer import RingBuffer
from . import style
from .force_feedback_window import FeedbackPanel, ForceFeedbackPlot, ForceFeedbackWindow

FEEDBACK_RATE_HZ = 100           # samples per second used for the feedback display
HISTORY_S = 600                  # force history kept for display (10 min)
CUSTOM_NOISE_SETTING = "Custom"  # shown when the noise settings match none of the ready-made ones
MAX_SEED_IN_BOX = 2147483647     # largest whole number a Qt spin box holds


class ForceFeedbackTab(QtWidgets.QWidget):
    """Tab 3 - force offset / MVC / trajectory + subject feedback window."""

    record_with_trajectory_requested = QtCore.pyqtSignal(float)
    stop_recording_requested = QtCore.pyqtSignal()

    def __init__(self, force_processor: ForceProcessor, parent=None):
        super().__init__(parent)
        self.processor = force_processor
        self.config: AcquisitionConfig | None = None
        self.feedback_window: ForceFeedbackWindow | None = None   # set while the panel is detached
        self._window_geometry: QtCore.QByteArray | None = None    # remembered between detaches
        self._buffer = RingBuffer(HISTORY_S * FEEDBACK_RATE_HZ, 2, dtype=np.float64)  # [sample index, force]
        self._decimator = StreamDecimator(1)
        self._lowpass: filters.CausalFilter | None = None
        self._display_fs = FEEDBACK_RATE_HZ
        self._latest_raw = np.nan
        self._latest_norm = np.nan
        self._recording_with_trajectory = False
        self._build_ui()
        self._connect_processor()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(33)                    # ~30 fps, smooth feedback
        self._on_shape_changed()                 # shows the rows of the selected shape + preview

    # =======================================================================
    # UI
    # =======================================================================
    def _build_ui(self) -> None:
        controls = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(controls)
        col.addWidget(self._build_signal_group())
        col.addWidget(self._build_offset_mvc_group())
        col.addWidget(self._build_trajectory_group())
        col.addWidget(self._build_display_group())
        col.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls)
        self._controls, self._controls_scroll = controls, scroll
        self._fit_controls_width()
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        # Feedback panel (docked here, or detached into ForceFeedbackWindow)
        self.panel = FeedbackPanel()
        self.button_detach = QtWidgets.QPushButton("Detach feedback panel  \u2197")
        self.button_detach.setToolTip("Move the feedback to its own window (e.g. on the subject's screen).\n"
                                      "Close that window to dock it back here.")
        self.button_detach.clicked.connect(self.toggle_detached)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(style.make_bold_label("Force feedback (what the subject sees)"))
        header.addStretch(1)
        header.addWidget(self.button_detach)
        self.placeholder = QtWidgets.QLabel("The feedback panel is detached in its own window.\n"
                                            "Close that window or press 'Dock feedback panel' to bring it back.")
        self.placeholder.setAlignment(QtCore.Qt.AlignCenter)
        style.set_role(self.placeholder, "placeholder")
        self.placeholder.hide()
        self.panel_holder = QtWidgets.QVBoxLayout()
        self.panel_holder.addWidget(self.panel, 1)
        self.panel_holder.addWidget(self.placeholder, 1)
        self.trajectory_preview = pg.PlotWidget(title="Trajectory preview")
        style.compact_plot(self.trajectory_preview)
        self.trajectory_preview.setLabel("left", "%MVC")
        self.trajectory_preview.setLabel("bottom", "Time", "s")
        self.trajectory_preview.setMaximumHeight(200)
        self.trajectory_curve = self.trajectory_preview.plot(pen=pg.mkPen(style.TARGET_PREVIEW, width=2))
        right = QtWidgets.QVBoxLayout()
        right.addLayout(header)
        right.addLayout(self.panel_holder, 1)
        right.addWidget(self.trajectory_preview)

        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(scroll)
        layout.addLayout(right, 1)

    def _fit_controls_width(self) -> None:
        """Width of the settings column from its content (avoids clipped widgets at high DPI)."""
        scroll = self._controls_scroll
        scroll.setFixedWidth(self._controls.sizeHint().width() + scroll.verticalScrollBar().sizeHint().width() + 8)

    def apply_theme(self) -> None:
        """Colours of the current theme (called by the main window when the theme changes)."""
        self.panel.apply_theme()
        if self.feedback_window is not None:
            self.feedback_window.apply_theme()
        style.restyle_plot(self.trajectory_preview)
        self.trajectory_curve.setPen(pg.mkPen(style.TARGET_PREVIEW, width=2))
        self._fit_controls_width()

    def _build_signal_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Force signal")
        form = QtWidgets.QFormLayout(group)
        self.label_channel = QtWidgets.QLabel("No force channel (select it in the Setup tab)")
        self.label_channel.setWordWrap(True)
        self.label_raw = QtWidgets.QLabel("-")
        self.label_norm = QtWidgets.QLabel("-")
        style.set_big_font(self.label_norm, 13)
        self.check_invert = QtWidgets.QCheckBox("Invert polarity")
        self.check_invert.toggled.connect(self._on_invert_toggled)
        self.check_lowpass = QtWidgets.QCheckBox("Smooth feedback (low-pass)")
        self.check_lowpass.setChecked(True)
        self.spin_lowpass = style.make_spinbox(10.0, 0.5, 100.0, 1.0, 1, "Hz")
        self.check_lowpass.toggled.connect(self._rebuild_display_chain)
        self.spin_lowpass.valueChanged.connect(self._rebuild_display_chain)
        lp_row = QtWidgets.QHBoxLayout()
        lp_row.addWidget(self.check_lowpass)
        lp_row.addWidget(self.spin_lowpass)
        form.addRow("Channel:", self.label_channel)
        form.addRow("Raw value:", self.label_raw)
        form.addRow("Feedback value:", self.label_norm)
        form.addRow(self.check_invert)
        form.addRow(lp_row)
        return group

    def _build_offset_mvc_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Offset and MVC normalisation")
        grid = QtWidgets.QGridLayout(group)
        self.spin_offset = style.make_spinbox(0.0, -1e6, 1e6, 0.01, 4)
        self.spin_offset.valueChanged.connect(lambda v: setattr(self.processor, "offset", v))
        self.spin_offset_time = style.make_spinbox(1.0, 0.2, 10.0, 0.5, 1, "s")
        self.button_offset = QtWidgets.QPushButton("Measure offset (rest)")
        self.button_offset.clicked.connect(
            lambda: self.processor.start_offset_measurement(self.spin_offset_time.value()))
        self.spin_mvc = style.make_spinbox(0.0, 0.0, 1e6, 0.01, 4)
        self.spin_mvc.setToolTip("MVC in the raw unit of the force channel, offset removed.\n"
                                 "0 = not set (feedback shown in raw units, offset removed).")
        self.spin_mvc.valueChanged.connect(self._on_mvc_edited)
        self.spin_mvc_time = style.make_spinbox(5.0, 1.0, 30.0, 1.0, 1, "s")
        self.button_mvc = QtWidgets.QPushButton("Record MVC")
        self.button_mvc.setStyleSheet("QPushButton { font-weight: bold; }")
        self.button_mvc.clicked.connect(self._start_mvc)
        self.label_measure = QtWidgets.QLabel("")
        grid.addWidget(QtWidgets.QLabel("Offset:"), 0, 0)
        grid.addWidget(self.spin_offset, 0, 1)
        grid.addWidget(self.button_offset, 1, 0)
        grid.addWidget(self.spin_offset_time, 1, 1)
        grid.addWidget(QtWidgets.QLabel("MVC:"), 2, 0)
        grid.addWidget(self.spin_mvc, 2, 1)
        grid.addWidget(self.button_mvc, 3, 0)
        grid.addWidget(self.spin_mvc_time, 3, 1)
        grid.addWidget(self.label_measure, 4, 0, 1, 2)
        return group

    def _build_trajectory_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Target trajectory")
        form = QtWidgets.QFormLayout(group)
        self.trajectory_form = form
        self.combo_shape = QtWidgets.QComboBox()
        for value, text in TARGET_SHAPES.items():
            self.combo_shape.addItem(text, value)
        self.combo_shape.setToolTip(
            "Trapezoid: rest, ramp up, plateau, ramp down, rest.\n"
            "Triangle: the same without plateau.\n"
            "Straight line: one constant level.\n"
            "Noise: random fluctuations around the level, between two ramps. Same target as the\n"
            "lab's MATLAB feedback tool for the same settings and seed.")
        self.spin_target = style.make_spinbox(20.0, 0.0, 200.0, 5.0, 1, "%MVC")
        self.spin_rest_start = style.make_spinbox(5.0, 0.0, 600.0, 1.0, 1, "s")
        self.spin_ramp_up = style.make_spinbox(5.0, 0.0, 600.0, 1.0, 1, "s")
        self.spin_plateau = style.make_spinbox(10.0, 0.0, 600.0, 1.0, 1, "s")
        self.spin_ramp_down = style.make_spinbox(5.0, 0.0, 600.0, 1.0, 1, "s")
        self.spin_rest_end = style.make_spinbox(5.0, 0.0, 600.0, 1.0, 1, "s")
        self.spin_repetitions = QtWidgets.QSpinBox()
        self.spin_repetitions.setRange(1, 50)
        # Noise target only
        self.combo_noise_setting = QtWidgets.QComboBox()
        self.combo_noise_setting.addItem(CUSTOM_NOISE_SETTING)
        self.combo_noise_setting.addItems(list(MATLAB_NOISE_SETTINGS))
        self.combo_noise_setting.setToolTip(
            "The two noise settings built into the MATLAB feedback tool (its parameter 1 or 2).\n"
            "Choosing one fills in level, ramps, steady time, duration, SD, cut-off and seed;\n"
            "the rests are left as they are.")
        self.spin_noise_hold = style.make_spinbox(1.0, 0.0, 60.0, 0.5, 1, "s")
        self.spin_noise_hold.setToolTip("Steady level between each ramp and the fluctuations (1 s in the MATLAB tool).")
        self.spin_noise_duration = style.make_spinbox(30.0, 1.0, 600.0, 5.0, 1, "s")
        self.spin_noise_duration.setToolTip("Duration of the fluctuating part\n"
                                            "(exactly 0.02 s less, as in the MATLAB tool).")
        self.spin_noise_sd = style.make_spinbox(1.0, 0.0, 100.0, 0.5, 2, "%MVC")
        self.spin_noise_sd.setToolTip("Standard deviation of the fluctuations around the target level:\n"
                                      "how high and low they go.")
        self.spin_noise_cutoff = style.make_spinbox(1.5, 0.1, 20.0, 0.5, 2, "Hz")
        self.spin_noise_cutoff.setToolTip("The fluctuations contain only frequencies below this value.\n"
                                          "Lower = slower and smoother, higher = faster and rougher.")
        self.spin_noise_seed = QtWidgets.QSpinBox()
        self.spin_noise_seed.setRange(0, MAX_SEED_IN_BOX)
        self.spin_noise_seed.setValue(8)
        self.spin_noise_seed.setKeyboardTracking(False)
        self.spin_noise_seed.setToolTip("Whole number that selects the random fluctuations.\n"
                                        "The same seed always gives the same target, here and in the MATLAB tool.")
        for box in (self.spin_target, self.spin_rest_start, self.spin_ramp_up, self.spin_plateau,
                    self.spin_ramp_down, self.spin_rest_end, self.spin_repetitions, self.spin_noise_hold,
                    self.spin_noise_duration, self.spin_noise_sd, self.spin_noise_cutoff, self.spin_noise_seed):
            box.valueChanged.connect(self._update_trajectory_preview)
        self.combo_shape.currentIndexChanged.connect(self._on_shape_changed)
        self.combo_noise_setting.activated.connect(self._on_noise_setting_chosen)
        self.label_total = QtWidgets.QLabel("")
        self.check_record_with_trajectory = QtWidgets.QCheckBox("Record during the trajectory (auto stop)")
        self.check_record_with_trajectory.setChecked(True)
        self.check_record_with_trajectory.setToolTip(
            "Starts a recording (Recording panel settings) on the same sample as the trajectory,\n"
            "with the same duration. The target is saved in AUXchannels.force{1}.path_target.")
        self.button_start_traj = QtWidgets.QPushButton("Start trajectory")
        style.set_role(self.button_start_traj, "go")
        self.button_stop_traj = QtWidgets.QPushButton("Stop / back to free view")
        self.button_start_traj.clicked.connect(self._start_trajectory)
        self.button_stop_traj.clicked.connect(self._stop_trajectory)
        # Every row of the group, in order (label text or None for a full-width row, widget).
        # _layout_trajectory_rows puts in the form only the rows the selected shape uses.
        self.label_plateau = QtWidgets.QLabel("Plateau:")
        rows = [("Target type:", self.combo_shape), ("Ready-made setting:", self.combo_noise_setting),
                ("Target level:", self.spin_target), ("Rest at start:", self.spin_rest_start),
                ("Ramp up:", self.spin_ramp_up), (self.label_plateau, self.spin_plateau),
                ("Steady before/after:", self.spin_noise_hold), ("Fluctuations for:", self.spin_noise_duration),
                ("Variability (SD):", self.spin_noise_sd), ("Cut-off frequency:", self.spin_noise_cutoff),
                ("Seed:", self.spin_noise_seed), ("Ramp down:", self.spin_ramp_down),
                ("Rest at end:", self.spin_rest_end), ("Repetitions:", self.spin_repetitions),
                ("Total duration:", self.label_total), (None, self.check_record_with_trajectory),
                (None, self.button_start_traj), (None, self.button_stop_traj)]
        self._trajectory_rows = []
        for label, field in rows:
            if isinstance(label, str):
                label = QtWidgets.QLabel(label)
            for widget in (label, field):
                if widget is not None:
                    widget.setParent(group)          # so a row left out of the form is not a window
            self._trajectory_rows.append((label, field))
        self._layout_trajectory_rows(set())          # all rows: the width of the column fits every shape
        return group

    def _layout_trajectory_rows(self, hidden: set) -> None:
        """Rebuild the form of the trajectory group without the rows of ``hidden`` widgets.

        (Rows are taken out rather than hidden: a hidden row of a QFormLayout keeps its spacing.)
        """
        form = self.trajectory_form
        while form.rowCount():
            form.takeRow(0)                          # the widgets are kept
        previous = None
        for label, field in self._trajectory_rows:
            visible = field not in hidden
            if visible:
                if label is None:
                    form.addRow(field)
                else:
                    form.addRow(label, field)
                if previous is not None:
                    QtWidgets.QWidget.setTabOrder(previous, field)
                previous = field
            for widget in (label, field):
                if widget is not None:
                    widget.setVisible(visible)

    def _build_display_group(self) -> QtWidgets.QGroupBox:
        group = QtWidgets.QGroupBox("Feedback display")
        form = QtWidgets.QFormLayout(group)
        self.check_auto_y = QtWidgets.QCheckBox("Automatic y-axis")
        self.spin_y_max = style.make_spinbox(40.0, 1.0, 1e6, 5.0, 1)
        self.spin_free_window = style.make_spinbox(10.0, 1.0, 120.0, 1.0, 1, "s")
        self.check_free_target = QtWidgets.QCheckBox("Show target level line in free view")
        for widget in (self.check_auto_y, self.spin_y_max, self.spin_free_window, self.check_free_target):
            signal = widget.toggled if isinstance(widget, QtWidgets.QCheckBox) else widget.valueChanged
            signal.connect(self._apply_display_settings)
        self.combo_traj_view = QtWidgets.QComboBox()
        self.combo_traj_view.addItem("Scrolling (now in the middle)", "scroll")
        self.combo_traj_view.addItem("Whole trial (fixed axis)", "full")
        self.combo_traj_view.setToolTip("Scrolling: the target moves from right to left and the current\n"
                                        "instant stays in the middle -> finer control in long trials.")
        self.spin_half_window = style.make_spinbox(5.0, 1.0, 60.0, 1.0, 1, "s")
        self.spin_half_window.setToolTip("Seconds shown before AND after the current instant")
        self.combo_traj_view.currentIndexChanged.connect(self._refresh_trajectory_view)
        self.spin_half_window.valueChanged.connect(self._refresh_trajectory_view)
        self.button_fullscreen = QtWidgets.QPushButton("Detached panel full screen (F11)")
        self.button_fullscreen.clicked.connect(self._toggle_full_screen)
        form.addRow("Y-axis maximum:", self.spin_y_max)
        form.addRow(self.check_auto_y)
        form.addRow("Trajectory view:", self.combo_traj_view)
        form.addRow("View before/after now:", self.spin_half_window)
        form.addRow("Free view window:", self.spin_free_window)
        form.addRow(self.check_free_target)
        form.addRow(self.button_fullscreen)
        return group

    def _connect_processor(self) -> None:
        p = self.processor
        p.offset_measured.connect(self._on_offset_measured)
        p.mvc_measured.connect(self._on_mvc_measured)
        p.measurement_progress.connect(self._on_measurement_progress)
        p.trajectory_started.connect(self._on_trajectory_started)
        p.trajectory_finished.connect(self._on_trajectory_finished)

    # =======================================================================
    # Plot helpers
    # =======================================================================
    def _plots(self) -> list[ForceFeedbackPlot]:
        """The feedback plot(s) to update (one panel, docked or detached)."""
        return [self.panel.plot]

    def _set_trajectory_view(self, params: TrajectoryParameters) -> None:
        """Show ``params`` with the selected view (scrolling / whole trial)."""
        t, y = build_trajectory_breakpoints(params)
        for plot in self._plots():
            plot.set_trajectory_mode(t, y, view=self.combo_traj_view.currentData(),
                                     half_window_s=self.spin_half_window.value())

    def _refresh_trajectory_view(self) -> None:
        """View settings changed while a trajectory is displayed -> redraw it."""
        if self.panel.plot.is_trajectory_mode and self.processor.last_trajectory is not None:
            self._set_trajectory_view(self.processor.last_trajectory)
            self._apply_display_settings()

    def _apply_display_settings(self) -> None:
        """Push y-limit / free-view settings to both feedback plots."""
        y_max = None if self.check_auto_y.isChecked() or not self.processor.is_normalized \
            else self.spin_y_max.value()
        target = self.spin_target.value() if self.check_free_target.isChecked() else None
        for plot in self._plots():
            plot.set_units_label(self.processor.output_unit)
            plot.set_y_limit(y_max)
            if plot.mode == "free":
                plot.set_free_mode(self.spin_free_window.value(), target)

    def _trajectory_parameters(self) -> TrajectoryParameters:
        """The target as set in the boxes (the settings a shape does not use become 0)."""
        shape = self.combo_shape.currentData()
        return TrajectoryParameters(
            target_level=self.spin_target.value(), rest_start_s=self.spin_rest_start.value(),
            ramp_up_s=self.spin_ramp_up.value(), plateau_s=self.spin_plateau.value(),
            ramp_down_s=self.spin_ramp_down.value(), rest_end_s=self.spin_rest_end.value(),
            repetitions=1 if shape == SHAPE_LINE else self.spin_repetitions.value(),
            shape=shape, noise_sd=self.spin_noise_sd.value(), noise_cutoff_hz=self.spin_noise_cutoff.value(),
            noise_duration_s=self.spin_noise_duration.value(), noise_hold_s=self.spin_noise_hold.value(),
            noise_seed=self.spin_noise_seed.value())

    def _on_shape_changed(self) -> None:
        """Target type chosen: show only the settings that shape uses."""
        shape = self.combo_shape.currentData()
        noise, line = shape == SHAPE_NOISE, shape == SHAPE_LINE
        shown = {self.spin_rest_start: not line, self.spin_ramp_up: not line, self.spin_ramp_down: not line,
                 self.spin_rest_end: not line, self.spin_repetitions: not line,
                 self.spin_plateau: shape in (SHAPE_TRAPEZOID, SHAPE_LINE),
                 self.combo_noise_setting: noise, self.spin_noise_hold: noise, self.spin_noise_duration: noise,
                 self.spin_noise_sd: noise, self.spin_noise_cutoff: noise, self.spin_noise_seed: noise}
        self.label_plateau.setText("Duration:" if line else "Plateau:")
        self._layout_trajectory_rows({field for field, visible in shown.items() if not visible})
        self._update_trajectory_preview()

    def _noise_setting_boxes(self, setting: dict) -> dict:
        """Box -> value of one ready-made noise setting (MATLAB_NOISE_SETTINGS)."""
        return {self.spin_target: setting["target_level"], self.spin_ramp_up: setting["ramp_s"],
                self.spin_ramp_down: setting["ramp_s"], self.spin_noise_hold: setting["noise_hold_s"],
                self.spin_noise_duration: setting["noise_duration_s"], self.spin_noise_sd: setting["noise_sd"],
                self.spin_noise_cutoff: setting["noise_cutoff_hz"], self.spin_noise_seed: setting["noise_seed"]}

    def _on_noise_setting_chosen(self, index: int) -> None:
        """A ready-made noise setting was picked from the list: fill in its values."""
        setting = MATLAB_NOISE_SETTINGS.get(self.combo_noise_setting.itemText(index))
        if setting is not None:
            for box, value in self._noise_setting_boxes(setting).items():
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
        self._update_trajectory_preview()

    def _show_matching_noise_setting(self) -> None:
        """Name of the ready-made setting the boxes currently match, else 'Custom'."""
        name = CUSTOM_NOISE_SETTING
        for candidate, setting in MATLAB_NOISE_SETTINGS.items():
            if all(abs(box.value() - value) < 1e-9 for box, value in self._noise_setting_boxes(setting).items()):
                name = candidate
        self.combo_noise_setting.setCurrentIndex(self.combo_noise_setting.findText(name))

    def _update_trajectory_preview(self) -> None:
        params = self._trajectory_parameters()
        noise = params.shape == SHAPE_NOISE
        if noise:
            self._show_matching_noise_setting()
        t, y = build_trajectory_breakpoints(params)
        self.trajectory_curve.setData(t, y)
        self.label_total.setText(f"{params.total_duration_s:.2f} s" if noise else f"{params.total_duration_s:.1f} s")
        if not self.check_auto_y.isChecked():
            highest = max(params.target_level * 1.5, float(np.max(y)) * 1.1)
            self.spin_y_max.setValue(max(self.spin_y_max.value(), highest))

    # =======================================================================
    # Public API (main_window)
    # =======================================================================
    def configure(self, config: AcquisitionConfig) -> None:
        """New configuration: force channel and sampling frequency."""
        self.config = config
        force = config.force_channel()
        self.label_channel.setText(force.display_label if force else
                                   "No force channel (select it in the Setup tab)")
        for widget in (self.button_offset, self.button_mvc, self.button_start_traj):
            widget.setEnabled(force is not None)
        self._rebuild_display_chain()

    def _rebuild_display_chain(self) -> None:
        """Low-pass filter + decimator used for the feedback display."""
        if self.config is None:
            return
        fs = self.config.sampling_frequency
        factor = decimation_factor(fs, FEEDBACK_RATE_HZ)
        self._display_fs = fs / factor
        self._decimator = StreamDecimator(factor)
        self._lowpass = filters.CausalFilter(filters.design_lowpass(fs, self.spin_lowpass.value()), 1) \
            if self.check_lowpass.isChecked() else None

    def set_streaming(self, streaming: bool) -> None:
        if streaming:
            self._buffer.clear()
            self._rebuild_display_chain()
        else:
            self.label_measure.setText("")

    def on_chunk(self, processed: ProcessedChunk) -> None:
        """Store the decimated normalised force with its absolute sample index."""
        if processed.force_normalized is None:
            return
        force = processed.force_normalized
        if self._lowpass is not None:
            force = self._lowpass.process(force[:, None])[:, 0]
        indices = processed.first_sample_index + np.arange(processed.n_samples)
        pairs = np.column_stack([indices, force])
        self._buffer.append(self._decimator.process(pairs))
        self._latest_raw = float(processed.force_raw[-1])
        self._latest_norm = float(force[-1])

    # -- docking of the feedback panel ------------------------------------------
    @property
    def is_detached(self) -> bool:
        return self.feedback_window is not None

    def toggle_detached(self) -> None:
        if self.is_detached:
            self.attach_feedback()
        else:
            self.detach_feedback()

    def detach_feedback(self) -> None:
        """Move the feedback panel into its own top-level window.

        The window is placed on a second screen if there is one (or where it was
        the last time). The operator keeps full use of the main window.
        Called by: 'Detach' button, toolbar 'Subject feedback window' (main_window).
        """
        if self.is_detached:
            self.feedback_window.raise_()
            self.feedback_window.activateWindow()
            return
        window = ForceFeedbackWindow()
        window.closed.connect(self.attach_feedback)
        self.panel_holder.removeWidget(self.panel)
        window.set_panel(self.panel)
        self.panel.set_big(True)
        self.feedback_window = window
        if self._window_geometry is not None:
            window.restoreGeometry(self._window_geometry)
        else:
            self._place_on_secondary_screen(window)
        window.show()
        self.placeholder.show()
        self.button_detach.setText("Dock feedback panel  \u2199")
        self._apply_display_settings()

    def attach_feedback(self) -> None:
        """Bring the panel back into the tab (also when the detached window is closed)."""
        window, self.feedback_window = self.feedback_window, None
        if window is None:
            return
        self._window_geometry = window.saveGeometry()
        self.panel.set_big(False)
        self.panel_holder.insertWidget(0, self.panel, 1)
        self.panel.show()
        self.placeholder.hide()
        self.button_detach.setText("Detach feedback panel  \u2197")
        if window.isVisible():
            window.close()                 # emits closed -> attach_feedback returns at once
        window.deleteLater()
        self._apply_display_settings()

    def _place_on_secondary_screen(self, window: QtWidgets.QWidget) -> None:
        """First detach: put the window on a screen different from the main window's."""
        screens = QtWidgets.QApplication.screens()
        handle = self.window().windowHandle() if self.window() is not None else None
        main_screen = handle.screen() if handle is not None else None
        main_name = main_screen.name() if main_screen is not None else ""
        others = [sc for sc in screens if sc.name() != main_name]
        target = others[0] if others else (main_screen or QtWidgets.QApplication.primaryScreen())
        area = target.availableGeometry()
        window.resize(int(area.width() * 0.8), int(area.height() * 0.8))
        window.move(area.x() + area.width() // 10, area.y() + area.height() // 10)

    # Names kept for main_window (toolbar action / closeEvent)
    def open_subject_window(self) -> None:
        self.detach_feedback()

    def close_subject_window(self) -> None:
        self.attach_feedback()

    # =======================================================================
    # Button handlers
    # =======================================================================
    def _on_invert_toggled(self, checked: bool) -> None:
        self.processor.invert_polarity = checked

    def _on_mvc_edited(self, value: float) -> None:
        self.processor.mvc = value
        self._apply_display_settings()

    def _start_mvc(self) -> None:
        self.processor.start_mvc_measurement(self.spin_mvc_time.value())

    def _start_trajectory(self) -> None:
        if not self.processor.is_normalized:
            answer = QtWidgets.QMessageBox.question(
                self, "MVC not set", "MVC is not set: the trajectory levels (%MVC) will be compared with "
                "the raw force (offset removed).\nContinue anyway?")
            if answer != QtWidgets.QMessageBox.Yes:
                return
        params = self._trajectory_parameters()
        self._recording_with_trajectory = self.check_record_with_trajectory.isChecked()
        if self._recording_with_trajectory:
            # Recording and trajectory both begin with the next received chunk
            self.record_with_trajectory_requested.emit(params.total_duration_s)
        self.processor.start_trajectory(params)
        self._set_trajectory_view(params)
        self._apply_display_settings()

    def _stop_trajectory(self) -> None:
        was_running = self.processor.trajectory_running
        self.processor.stop_trajectory()
        if was_running and self._recording_with_trajectory:
            self.stop_recording_requested.emit()
        self._recording_with_trajectory = False
        for plot in self._plots():
            plot.set_free_mode(self.spin_free_window.value(), None)
            plot.set_message("")
        self._apply_display_settings()

    # =======================================================================
    # Processor signal handlers
    # =======================================================================
    def _on_offset_measured(self, value: float) -> None:
        self.spin_offset.blockSignals(True)
        self.spin_offset.setValue(value)
        self.spin_offset.blockSignals(False)
        self.label_measure.setText(f"Offset measured: {value:.4f}")

    def _on_mvc_measured(self, value: float) -> None:
        self.spin_mvc.blockSignals(True)
        self.spin_mvc.setValue(max(0.0, value))
        self.spin_mvc.blockSignals(False)
        self.label_measure.setText(f"MVC measured: {value:.4f}")
        for plot in self._plots():
            plot.set_message("")
        self._apply_display_settings()

    def _on_measurement_progress(self, kind: str, remaining_s: float) -> None:
        text = "Measuring offset - stay relaxed" if kind == "offset" else "MVC - PUSH AS HARD AS YOU CAN!"
        self.label_measure.setText(f"{text}  ({remaining_s:.1f} s)")
        for plot in self._plots():
            plot.set_message(f"{text}\n{remaining_s:.1f} s" if remaining_s > 0 else "")

    def _on_trajectory_started(self, duration_s: float) -> None:
        self.label_measure.setText(f"Trajectory running ({duration_s:.1f} s)")

    def _on_trajectory_finished(self) -> None:
        self.label_measure.setText("Trajectory finished")
        self._recording_with_trajectory = False

    def _toggle_full_screen(self) -> None:
        self.detach_feedback()
        self.feedback_window.toggle_full_screen()

    # =======================================================================
    # Periodic redraw
    # =======================================================================
    def _refresh(self) -> None:
        """Redraw both feedback plots (QTimer, ~30 Hz)."""
        if self._buffer.n_valid == 0:
            return
        unit = self.processor.output_unit
        self.label_raw.setText(f"{self._latest_raw:.4f}")
        self.label_norm.setText(f"{self._latest_norm:.1f} {unit}")
        self.panel.label_value.setText(f"{self._latest_norm:.1f} {unit}")
        fs = self.config.sampling_frequency if self.config else 2000
        for plot in self._plots():
            if plot.is_trajectory_mode:
                start = self.processor.trajectory_start_index
                shown_s = plot.total_duration_s if plot.mode == "full" else plot.half_window_s
                n_needed = int(shown_s * self._display_fs) + 2
                data = self._buffer.get_last(n_needed)
                data = data[data[:, 0] >= start]
                t = (data[:, 0] - start) / fs
                keep = t <= plot.total_duration_s
                plot.update_force(t[keep], data[keep, 1])
            else:
                data = self._buffer.get_last(int(plot.window_s * self._display_fs))
                t = (data[:, 0] - data[-1, 0]) / fs
                plot.update_force(t, data[:, 1])
