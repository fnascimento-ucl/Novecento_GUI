"""
evoked_potentials_tab.py  -  TAB 4: stimulus-triggered responses (MEP / H-reflex)
================================================================================

Every time a trigger is detected (source defined in the Setup tab: TRIGGER
BNC or an AUX channel + threshold) the selected EMG channels are shown in a
window around the trigger (default -5 ... +50 ms).

Display
-------
top    : 4 or 6 subplots used in rotation. Stimulus 1 goes to subplot 1, stimulus 2
         to subplot 2 ... when all are used the oldest is overwritten. Each subplot
         overlays ALL selected channels (one colour per channel); its title gives the
         stimulus number and the p2p of every channel in the same colours. The newest
         stimulus is highlighted: its traces change to the UCL purple colours of
         style.EVOKED_NEWEST_COLORS (thicker line) and its title is shown on a
         filled purple banner ("NEW"). When the next stimulus arrives it goes back
         to the usual colours and plain title (_style_slot).
bottom : running average of all stimuli since the last reset, all channels
         overlaid with the same colours, p2p of each average in the title.

Options: 50 Hz notch, 10-500 Hz band-pass, baseline removal, display
window, p2p window (shaded in yellow), adaptive or fixed y-axis, refractory
time between triggers, "Reset averages" button.

Channels can be monopolar (one channel) or VIRTUAL BIPOLAR (channel A - B of
the same monopolar grid): choose the type per row in the channel table.

The analysis itself is done by processing/evoked_potentials.EvokedPotentialProcessor
(owned by the controller); this tab configures it and plots its results
(slot _on_response_ready <- processor.response_ready).
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtWidgets

from ..config.acquisition_config import AcquisitionConfig
from ..config.grid_definitions import grid_map_as_text
from ..processing.evoked_potentials import (EvokedChannelSpec,
                                            EvokedPotentialProcessor,
                                            EvokedResponse, EvokedSettings)
from . import style

MONOPOLAR = "Monopolar"
VIRTUAL_BIPOLAR = "Virtual bipolar (A - B)"
MAX_CHANNELS = 8


class EvokedPotentialsTab(QtWidgets.QWidget):
    """Tab 4 - evoked potentials display."""

    def __init__(self, processor: EvokedPotentialProcessor, parent=None):
        super().__init__(parent)
        self.processor = processor
        self.config: AcquisitionConfig | None = None
        self._rows: list[dict] = []          # widgets of the channel table
        self._slots: list[dict] = []         # rotating stimulus subplots
        self._average_curves: list = []      # one curve per channel in the average plot
        self._next_slot = 0                  # subplot that receives the next stimulus
        self._specs: list[EvokedChannelSpec] = []
        self._average_summary = None         # (number of stimuli, p2p of the average) shown in its title
        self._build_ui()
        processor.response_ready.connect(self._on_response_ready)
        processor.averages_reset.connect(self._clear_plots)

    # =======================================================================
    # UI
    # =======================================================================
    def _build_ui(self) -> None:
        controls = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(controls)

        self.check_enable = QtWidgets.QCheckBox("Enable evoked potential detection")
        self.check_enable.setStyleSheet("QCheckBox { font-weight: bold; }")
        self.check_enable.toggled.connect(self._on_enable_toggled)
        self.label_trigger = QtWidgets.QLabel("Trigger: -")
        self.label_trigger.setWordWrap(True)
        col.addWidget(self.check_enable)
        col.addWidget(self.label_trigger)

        # Windows ----------------------------------------------------------
        win = QtWidgets.QGroupBox("Windows (ms, relative to trigger)")
        form = QtWidgets.QFormLayout(win)
        self.spin_pre = style.make_spinbox(5.0, 0.0, 500.0, 1.0, 1, "ms")
        self.spin_post = style.make_spinbox(50.0, 1.0, 1000.0, 5.0, 1, "ms")
        self.spin_p2p_start = style.make_spinbox(10.0, -500.0, 1000.0, 1.0, 1, "ms")
        self.spin_p2p_end = style.make_spinbox(45.0, -500.0, 1000.0, 1.0, 1, "ms")
        self.spin_refractory = style.make_spinbox(200.0, 0.0, 10000.0, 50.0, 0, "ms")
        self.spin_refractory.setToolTip("Triggers closer than this to the previous one are ignored")
        form.addRow("Display from (before):", self.spin_pre)
        form.addRow("Display to (after):", self.spin_post)
        form.addRow("Peak-to-peak from:", self.spin_p2p_start)
        form.addRow("Peak-to-peak to:", self.spin_p2p_end)
        form.addRow("Min. interval:", self.spin_refractory)
        col.addWidget(win)

        # Pre-processing ----------------------------------------------------
        pre = QtWidgets.QGroupBox("Pre-processing (zero-phase)")
        form = QtWidgets.QFormLayout(pre)
        self.check_notch = QtWidgets.QCheckBox("Notch")
        self.check_notch.setChecked(True)
        self.combo_notch = QtWidgets.QComboBox()
        self.combo_notch.addItem("50 Hz", 50.0)
        self.combo_notch.addItem("60 Hz", 60.0)
        self.check_band = QtWidgets.QCheckBox("Band-pass")
        self.check_band.setChecked(True)
        self.spin_low = style.make_spinbox(10.0, 0.1, 1000.0, 1.0, 1, "Hz")
        self.spin_high = style.make_spinbox(500.0, 10.0, 4000.0, 10.0, 0, "Hz")
        self.check_baseline = QtWidgets.QCheckBox("Remove pre-trigger baseline")
        self.check_baseline.setChecked(True)
        band_row = QtWidgets.QHBoxLayout()
        band_row.addWidget(self.spin_low)
        band_row.addWidget(QtWidgets.QLabel("-"))
        band_row.addWidget(self.spin_high)
        form.addRow(self.check_notch, self.combo_notch)
        form.addRow(self.check_band, band_row)
        form.addRow(self.check_baseline)
        col.addWidget(pre)

        # Y axis ----------------------------------------------------------
        yaxis = QtWidgets.QGroupBox("Display")
        form = QtWidgets.QFormLayout(yaxis)
        self.radio_adaptive = QtWidgets.QRadioButton("Adaptive to each stimulus")
        self.radio_fixed = QtWidgets.QRadioButton("Fixed  +/-")
        self.radio_adaptive.setChecked(True)
        self.spin_y_fixed = style.make_spinbox(2.0, 0.001, 100.0, 0.5, 3, "mV")
        fixed_row = QtWidgets.QHBoxLayout()
        fixed_row.addWidget(self.radio_fixed)
        fixed_row.addWidget(self.spin_y_fixed)
        form.addRow(self.radio_adaptive)
        form.addRow(fixed_row)
        self.combo_slots = QtWidgets.QComboBox()
        self.combo_slots.addItem("4 (2 x 2)", 4)
        self.combo_slots.addItem("6 (2 x 3)", 6)
        self.combo_slots.setToolTip("Each new stimulus is drawn in the next subplot;\n"
                                    "when all are used, the oldest one is overwritten.")
        self.combo_slots.currentIndexChanged.connect(lambda _i: self._build_plots(self._channel_specs()))
        form.addRow("Stimulus subplots:", self.combo_slots)
        self.radio_adaptive.toggled.connect(self._apply_y_axis)
        self.spin_y_fixed.valueChanged.connect(self._apply_y_axis)
        col.addWidget(yaxis)

        # Channels -----------------------------------------------------------
        chan = QtWidgets.QGroupBox("Channels to display")
        lay = QtWidgets.QVBoxLayout(chan)
        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Probe", "Type", "Ch A", "Ch B", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.table.setMinimumHeight(170)
        add = QtWidgets.QPushButton("Add channel")
        add.clicked.connect(lambda: self._add_channel_row())
        lay.addWidget(self.table)
        lay.addWidget(add)
        col.addWidget(chan)

        apply = QtWidgets.QPushButton("Apply settings (resets averages)")
        apply.clicked.connect(self.apply_settings)
        reset = QtWidgets.QPushButton("Reset averages and stimulus count")
        reset.setStyleSheet("QPushButton { font-weight: bold; }")
        reset.clicked.connect(self.processor.reset_averages)
        col.addWidget(apply)
        col.addWidget(reset)
        col.addStretch(1)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls)
        self._controls, self._controls_scroll = controls, scroll
        self._fit_controls_width()
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        # Top: N rotating stimulus subplots. Bottom: running averages (all channels overlaid)
        self.stimulus_plots = pg.GraphicsLayoutWidget()
        self.average_plot = pg.PlotWidget()
        right = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        right.addWidget(self.stimulus_plots)
        right.addWidget(self.average_plot)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)

        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(scroll)
        layout.addWidget(right, 1)

    def _fit_controls_width(self) -> None:
        """Width of the settings column from its content (avoids clipped widgets at high DPI)."""
        scroll = self._controls_scroll
        scroll.setFixedWidth(self._controls.sizeHint().width() + scroll.verticalScrollBar().sizeHint().width() + 8)

    def apply_theme(self) -> None:
        """Colours of the current theme on the plots that exist (called by the main window
        when the theme changes). The stimuli on screen stay."""
        self.stimulus_plots.setBackground(style.PLOT_BACKGROUND)
        style.restyle_plot(self.average_plot)
        newest = (self._next_slot - 1) % len(self._slots) if self._slots else None
        for i, slot in enumerate(self._slots):
            style.restyle_plot(slot["plot"])
            self._style_slot(slot, newest=i == newest and slot["p2p"] is not None)
        for ch, curve in enumerate(self._average_curves):
            curve.setPen(pg.mkPen(style.trace_color(ch), width=2.5))
        self._show_average_title()
        self._fit_controls_width()

    # =======================================================================
    # Channel table
    # =======================================================================
    def _add_channel_row(self, spec: EvokedChannelSpec | None = None) -> None:
        """Append a row Probe | Type | Ch A | Ch B | remove."""
        if self.config is None or not self.config.active_probes():
            QtWidgets.QMessageBox.information(self, "Evoked potentials",
                                              "Configure at least one probe in the Setup tab first.")
            return
        if len(self._rows) >= MAX_CHANNELS:
            return
        row = self.table.rowCount()
        self.table.insertRow(row)
        widgets = {"probe": QtWidgets.QComboBox(), "type": QtWidgets.QComboBox(),
                   "a": QtWidgets.QSpinBox(), "b": QtWidgets.QSpinBox(),
                   "remove": QtWidgets.QPushButton("x")}
        for probe in self.config.active_probes():
            widgets["probe"].addItem(probe.display_label, probe.input_index)
        widgets["type"].addItems([MONOPOLAR, VIRTUAL_BIPOLAR])
        widgets["remove"].setFixedWidth(24)
        style.set_role(widgets["remove"], "compact")
        widgets["probe"].currentIndexChanged.connect(lambda _i, w=widgets: self._update_row_limits(w))
        widgets["type"].currentIndexChanged.connect(lambda _i, w=widgets: self._update_row_limits(w))
        widgets["remove"].clicked.connect(lambda _c, w=widgets: self._remove_row(w))
        if spec is not None:
            widgets["probe"].setCurrentIndex(max(0, widgets["probe"].findData(spec.input_index)))
            widgets["type"].setCurrentIndex(1 if spec.is_virtual_bipolar else 0)
        self._update_row_limits(widgets)
        if spec is not None:
            widgets["a"].setValue(spec.channel_a)
            widgets["b"].setValue(spec.channel_b or 1)
        for col, key in enumerate(("probe", "type", "a", "b", "remove")):
            self.table.setCellWidget(row, col, widgets[key])
        self._rows.append(widgets)

    def _update_row_limits(self, widgets: dict) -> None:
        """Channel spin boxes limited to the probe channel count; Ch B only for virtual bipolar."""
        idx = widgets["probe"].currentData()
        probe = self.config.probes[idx] if self.config and idx is not None else None
        n_ch = probe.n_bio_channels if probe else 1
        for key in ("a", "b"):
            widgets[key].setRange(1, max(1, n_ch))
        widgets["b"].setEnabled(widgets["type"].currentText() == VIRTUAL_BIPOLAR)
        tip = grid_map_as_text(probe.grid_name) if probe else ""
        widgets["a"].setToolTip(tip)
        widgets["b"].setToolTip(tip)

    def _remove_row(self, widgets: dict) -> None:
        row = self._rows.index(widgets)
        self._rows.pop(row)
        self.table.removeRow(row)

    def _channel_specs(self) -> list[EvokedChannelSpec]:
        specs = []
        for w in self._rows:
            idx = w["probe"].currentData()
            bipolar = w["type"].currentText() == VIRTUAL_BIPOLAR
            specs.append(EvokedChannelSpec(idx, w["a"].value(), w["b"].value() if bipolar else None,
                                           probe_label=self.config.probes[idx].name))
        return specs

    def _settings(self) -> EvokedSettings:
        return EvokedSettings(
            pre_trigger_ms=self.spin_pre.value(), post_trigger_ms=self.spin_post.value(),
            p2p_start_ms=self.spin_p2p_start.value(), p2p_end_ms=self.spin_p2p_end.value(),
            notch_enabled=self.check_notch.isChecked(), notch_frequency_hz=self.combo_notch.currentData(),
            bandpass_enabled=self.check_band.isChecked(), bandpass_low_hz=self.spin_low.value(),
            bandpass_high_hz=self.spin_high.value(), remove_baseline=self.check_baseline.isChecked(),
            refractory_ms=self.spin_refractory.value())

    # =======================================================================
    # Public API
    # =======================================================================
    def configure(self, config: AcquisitionConfig) -> None:
        """New configuration from the controller: refresh probe lists and trigger label."""
        previous = self._channel_specs() if self.config is not None else []
        self.config = config
        self.label_trigger.setText("Trigger: " + config.trigger.description(config.aux_channels)
                                   + "\n(change it in the Setup tab)")
        self.table.setRowCount(0)
        self._rows = []
        valid_inputs = {p.input_index for p in config.active_probes()}
        kept = [s for s in previous if s.input_index in valid_inputs]
        if not kept and config.active_probes():
            first = config.active_probes()[0]
            kept = [EvokedChannelSpec(first.input_index, max(1, first.n_bio_channels // 2))]
        for spec in kept:
            self._add_channel_row(spec)
        self.apply_settings()

    def apply_settings(self) -> None:
        """Send channels and settings to the processor and rebuild the plots."""
        if self.config is None:
            return
        specs = self._channel_specs()
        self.processor.configure(specs, self._settings(), self.config.sampling_frequency)
        self.processor.enabled = self.check_enable.isChecked()
        self._build_plots(specs)

    def _on_enable_toggled(self, enabled: bool) -> None:
        if enabled:
            self.apply_settings()
        self.processor.enabled = enabled

    # =======================================================================
    # Plots
    # =======================================================================
    def _build_plots(self, specs: list[EvokedChannelSpec]) -> None:
        """Create the N stimulus subplots (used in rotation) and the average plot.

        Every subplot overlays ALL selected channels (one colour per channel,
        the same colours in every subplot and in the average plot).
        """
        self.stimulus_plots.clear()
        self.average_plot.clear()
        self._slots = []
        self._average_curves = []
        self._next_slot = 0
        self._average_summary = None
        self._specs = list(specs)
        s = self._settings()
        n_slots = int(self.combo_slots.currentData())
        n_cols = 2 if n_slots == 4 else 3
        last_row = (n_slots - 1) // n_cols
        for slot in range(n_slots):
            plot = self.stimulus_plots.addPlot(row=slot // n_cols, col=slot % n_cols)
            self._decorate_epoch_plot(plot, s, show_x_label=slot // n_cols == last_row)
            curves, markers = [], []
            for ch in range(len(specs)):
                color = style.trace_color(ch)
                curves.append(plot.plot(pen=pg.mkPen(color, width=style.EVOKED_TRACE_WIDTH)))
                marker = pg.ScatterPlotItem(size=7, brush=pg.mkBrush(color), pen=pg.mkPen(None))
                plot.addItem(marker)
                markers.append(marker)
            plot.setTitle(f"subplot {slot + 1} - waiting for stimulus")
            # stimulus_number / p2p: content of the title, None until a stimulus is drawn here
            self._slots.append({"plot": plot, "curves": curves, "markers": markers,
                                "stimulus_number": None, "p2p": None})

        self._decorate_epoch_plot(self.average_plot.getPlotItem(), s, show_x_label=True)
        self.average_plot.addLegend(offset=(-10, 10))
        for ch, spec in enumerate(specs):
            self._average_curves.append(self.average_plot.plot(
                pen=pg.mkPen(style.trace_color(ch), width=2.5), name=spec.label))
        self.average_plot.setTitle("Average - waiting for stimulus")
        self._apply_y_axis()

    @staticmethod
    def _decorate_epoch_plot(plot: pg.PlotItem, s: EvokedSettings, show_x_label: bool) -> None:
        """Common look: p2p window shading, trigger line, x range, values in mV / ms."""
        style.compact_plot(plot)
        plot.showGrid(x=True, y=True, alpha=0.3)
        # Keep the tick values in mV. enableAutoSIPrefix(False) alone is not enough on a
        # plot that already holds data (the average plot is decorated again at every
        # "Apply settings"): it still computes an SI scale once from the CURRENT axis
        # range (x1000 below 1 mV with pyqtgraph 0.14), which then stays while the
        # label still says "mV". pyqtgraph resets the scale to 1 when the axis label is
        # hidden, so: hide it, switch the automatic prefix off, then set the label.
        axis = plot.getAxis("left")
        axis.showLabel(False)
        axis.enableAutoSIPrefix(False)
        plot.setLabel("left", "mV")
        if show_x_label:
            plot.setLabel("bottom", "Time from trigger (ms)")
        plot.addItem(pg.LinearRegionItem((s.p2p_start_ms, s.p2p_end_ms), movable=False,
                                         brush=pg.mkBrush(*style.EVOKED_WINDOW_BRUSH)))
        plot.addItem(pg.InfiniteLine(0, angle=90, pen=pg.mkPen(style.EVOKED_TRIGGER_LINE, style=QtCore.Qt.DashLine)))
        plot.setXRange(-s.pre_trigger_ms, s.post_trigger_ms, padding=0)

    def _all_epoch_plots(self) -> list[pg.PlotItem]:
        return [slot["plot"] for slot in self._slots] + [self.average_plot.getPlotItem()]

    def _apply_y_axis(self) -> None:
        fixed = self.radio_fixed.isChecked()
        value = self.spin_y_fixed.value()
        for plot in self._all_epoch_plots():
            if fixed:
                plot.setYRange(-value, value, padding=0)
            else:
                plot.enableAutoRange(axis="y")

    def _clear_plots(self) -> None:
        """Called when the processor resets the averages: empty every subplot."""
        self._next_slot = 0
        for i, slot in enumerate(self._slots):
            for curve, marker in zip(slot["curves"], slot["markers"]):
                curve.setData([], [])
                marker.setData([], [])
            slot["stimulus_number"] = slot["p2p"] = None
            self._style_slot(slot, newest=False)
            slot["plot"].setTitle(f"subplot {i + 1} - waiting for stimulus")
        for curve in self._average_curves:
            curve.setData([], [])
        self._average_summary = None
        self._show_average_title()

    def _show_average_title(self) -> None:
        """Title of the average plot: number of stimuli and peak-to-peak of every channel."""
        if self._average_summary is None:
            self.average_plot.setTitle("Average - waiting for stimulus")
            return
        count, p2p = self._average_summary
        colors = [style.trace_color(ch) for ch in range(len(p2p))]
        self.average_plot.setTitle(f"Average of {count} stimuli - {self._p2p_html(p2p, colors)}")

    @staticmethod
    def _p2p_html(values: np.ndarray, colors: list[str] | None = None) -> str:
        """Peak-to-peak values for plot titles, in channel order.

        With ``colors`` every value is coloured like its trace; without, the
        values keep the colour of the surrounding text (newest-stimulus banner).
        """
        if colors is None:
            parts = [f"{v:.3f}" for v in values]
        else:
            parts = [f'<span style="color:{c}">{v:.3f}</span>' for c, v in zip(colors, values)]
        return "p2p " + " | ".join(parts) + " mV"

    def _style_slot(self, slot: dict, newest: bool) -> None:
        """Set the trace colours and the title of one stimulus subplot.

        newest=True : highlighted - UCL purple traces (style.EVOKED_NEWEST_COLORS),
                      thicker lines, title on a filled purple banner.
        newest=False: usual look - one TRACE_COLORS colour per channel, plain title.
        Called by _on_response_ready (new stimulus, and the one that stops being
        the newest) and _clear_plots.
        """
        width = style.EVOKED_NEWEST_TRACE_WIDTH if newest else style.EVOKED_TRACE_WIDTH
        colors = [style.evoked_trace_color(ch, newest) for ch in range(len(slot["curves"]))]
        for curve, marker, color in zip(slot["curves"], slot["markers"], colors):
            curve.setPen(pg.mkPen(color, width=width))
            marker.setBrush(pg.mkBrush(color))
        if slot["p2p"] is None:
            return                                   # nothing drawn here yet: keep "waiting" title
        stimulus = f"Stimulus #{slot['stimulus_number']}"
        if newest:
            banner = (f"background-color:{style.EVOKED_NEWEST_TITLE_BACKGROUND}; "
                      f"color:{style.EVOKED_NEWEST_TITLE_TEXT}; "
                      f"font-size:{style.EVOKED_NEWEST_TITLE_PT}pt; font-weight:bold")
            slot["plot"].setTitle(f'<span style="{banner}">&nbsp;&nbsp;&#9654; NEW &middot; {stimulus} &middot; '
                                  f'{self._p2p_html(slot["p2p"])}&nbsp;&nbsp;</span>')
        else:
            slot["plot"].setTitle(f"{stimulus} - {self._p2p_html(slot['p2p'], colors)}")

    @QtCore.pyqtSlot(object)
    def _on_response_ready(self, response: EvokedResponse) -> None:
        """Draw a new stimulus in the next subplot (rotating) and update the average.

        Slot of processor.response_ready. With 4 subplots: stimulus 1 -> subplot 1,
        ..., stimulus 4 -> subplot 4, stimulus 5 overwrites subplot 1, and so on.
        """
        if not self._slots:
            return
        t = response.time_ms
        n_ch = min(response.epochs.shape[1], len(self._average_curves))
        # The previously newest subplot loses its highlight (usual colours, plain title)
        self._style_slot(self._slots[(self._next_slot - 1) % len(self._slots)], newest=False)
        slot = self._slots[self._next_slot]
        for ch in range(n_ch):
            epoch = response.epochs[:, ch]
            slot["curves"][ch].setData(t, epoch)
            i_min, i_max = response.p2p_min_max_index[ch]
            if i_min >= 0:
                slot["markers"][ch].setData([t[i_min], t[i_max]], [epoch[i_min], epoch[i_max]])
            self._average_curves[ch].setData(t, response.average[:, ch])
        slot["stimulus_number"] = response.stimulus_number
        slot["p2p"] = np.array(response.p2p[:n_ch], dtype=float)
        self._style_slot(slot, newest=True)          # newest: purple traces + title banner
        self._average_summary = (response.stimulus_number, np.array(response.p2p_average[:n_ch], dtype=float))
        self._show_average_title()
        self._next_slot = (self._next_slot + 1) % len(self._slots)
