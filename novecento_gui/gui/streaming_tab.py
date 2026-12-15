"""
streaming_tab.py  -  TAB 2: live signal visualisation
=====================================================

Shows the last N seconds of the selected probes (all channels stacked
vertically, one column per probe) and of the recorded auxiliary channels.

Noise beside the traces
-----------------------
The right axis of every probe shows the RMS of each channel in µV (last second),
next to its trace. The values and the threshold are those of the Noise check tab
(processing/noise_check.NoiseMonitor): full-rate signal, not affected by the
display filters of this tab. Channels above the threshold are marked (▲, red).

Performance strategy
--------------------
* Data are decimated for display only (default 500 Hz) with StreamDecimator.
* All channels of one probe are drawn as ONE pyqtgraph curve (channels
  separated by NaN, connect='finite'), which is ~50x faster than one curve
  per channel when there are 64-96 channels.
* The plots are redrawn by a QTimer (10 Hz by default), independent of the
  rate at which chunks arrive (25 Hz).
* The RMS values are rewritten twice per second only.

Data input : on_chunk(ProcessedChunk)  <- controller.chunk_processed (main_window)
Rebuild    : configure(AcquisitionConfig) <- controller.configuration_changed
Start/stop : set_streaming(bool)        <- controller.streaming_changed
"""

from __future__ import annotations

import math
import time

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets

from ..config.acquisition_config import AcquisitionConfig, TRIGGER_SOURCE_NONE
from ..data.data_chunk import ProcessedChunk
from ..processing import filters
from ..processing.downsampling import StreamDecimator, decimation_factor
from ..processing.noise_check import NoiseMonitor, format_uv
from ..processing.ring_buffer import RingBuffer
from . import style

AUX_KEY = "aux"                 # key used in the probe list for the AUX panel
MAX_WINDOW_S = 20.0
NOISE_LABEL_PERIOD_S = 0.5      # the RMS values beside the traces are rewritten at this pace
NOISE_LABEL_MIN_PT = 6.0        # smallest font used for them; below it, channels are skipped
NOISE_LABEL_GAP_PX = 1.5        # free space kept between the values of two consecutive rows


class ChannelValueAxis(pg.AxisItem):
    """Right axis of a probe plot: one value per channel, next to its trace.

    The values are ordinary tick labels (setTicks), so they stay aligned with
    the traces. A label that starts with style.NOISE_OVER_THRESHOLD_MARK is
    drawn in the over-threshold colour, the others in the normal text colour,
    indented by the width of the mark so that all the numbers form one column.
    """

    def drawPicture(self, p, axisSpec, tickSpecs, textSpecs):  # noqa: N803 (pyqtgraph API)
        mark = style.NOISE_OVER_THRESHOLD_MARK
        font = self.style["tickFont"] if self.style["tickFont"] is not None else p.font()
        indent = QtGui.QFontMetricsF(font).horizontalAdvance(mark + " ")
        marked = [spec for spec in textSpecs if spec[2].startswith(mark)]
        plain = [(rect.translated(indent, 0), flags, text)
                 for rect, flags, text in textSpecs if not text.startswith(mark)]
        super().drawPicture(p, axisSpec, tickSpecs, plain)
        p.setPen(pg.mkPen(style.NOISE_OVER_THRESHOLD))
        for rect, flags, text in marked:
            p.drawText(rect, int(flags), text)


class StreamingTab(QtWidgets.QWidget):
    """Tab 2 - live display of EMG and auxiliary channels."""

    def __init__(self, noise_monitor: NoiseMonitor | None = None, parent=None):
        super().__init__(parent)
        self.noise_monitor = noise_monitor      # None: no RMS values beside the traces
        self._noise_labels_time = 0.0           # time.monotonic() of the last rewrite
        self._noise_label_pt: dict = {}         # input index -> font size in use
        self.config: AcquisitionConfig | None = None
        self.display_fs = 500
        self._buffers: dict = {}          # key (input index or AUX_KEY) -> RingBuffer
        self._decimators: dict = {}
        self._display_filters: dict = {}
        self._probe_plots: dict = {}      # input index -> (PlotWidget, PlotDataItem)
        self._aux_curves: list = []
        self._aux_labels: list = []       # row labels of the AUX panel
        self._build_ui()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._refresh_plots)

    # =======================================================================
    # UI
    # =======================================================================
    def _build_ui(self) -> None:
        controls = QtWidgets.QWidget()
        # (width set from the content at the end of _build_ui, to follow the system font size)
        form = QtWidgets.QVBoxLayout(controls)

        form.addWidget(style.make_bold_label("Signals to display"))
        self.list_sources = QtWidgets.QListWidget()
        self.list_sources.setMaximumHeight(220)
        self.list_sources.itemChanged.connect(self._layout_plots)
        form.addWidget(self.list_sources)

        grid = QtWidgets.QFormLayout()
        self.spin_window = style.make_spinbox(5.0, 0.5, MAX_WINDOW_S, 0.5, 1, "s")
        self.combo_display_fs = QtWidgets.QComboBox()
        for fs in (250, 500, 1000, 2000):
            self.combo_display_fs.addItem(f"{fs} Hz", fs)
        self.combo_display_fs.setCurrentIndex(1)
        self.combo_display_fs.setToolTip("Signals are decimated for display only.\n"
                                         "Recorded data always keep the full sampling frequency.")
        self.spin_spacing = style.make_spinbox(0.5, 0.001, 50.0, 0.1, 3, "mV")
        self.spin_spacing.setToolTip("Vertical distance between consecutive channels")
        self.combo_refresh = QtWidgets.QComboBox()
        for hz in (5, 10, 20, 30):
            self.combo_refresh.addItem(f"{hz} Hz", hz)
        self.combo_refresh.setCurrentIndex(1)
        grid.addRow("Time window:", self.spin_window)
        grid.addRow("Display rate:", self.combo_display_fs)
        grid.addRow("Channel spacing:", self.spin_spacing)
        grid.addRow("Screen refresh:", self.combo_refresh)
        form.addLayout(grid)

        auto = QtWidgets.QPushButton("Auto spacing")
        auto.setToolTip("Set the spacing to 6 x the median standard deviation of the visible channels")
        auto.clicked.connect(self._auto_spacing)
        form.addWidget(auto)

        self.check_bandpass = QtWidgets.QCheckBox("Band-pass 20-450 Hz (display only)")
        self.check_notch = QtWidgets.QCheckBox("Notch 50 Hz (display only)")
        self.check_pause = QtWidgets.QCheckBox("Freeze display")
        for box in (self.check_bandpass, self.check_notch):
            box.toggled.connect(self._rebuild_display_filters)
        self.check_noise = QtWidgets.QCheckBox("RMS beside each channel (µV)")
        self.check_noise.setChecked(True)
        self.check_noise.setToolTip(
            "RMS of the last second of every channel, next to its trace.\n"
            "Same measurement and threshold as the Noise check tab: full-rate signal,\n"
            "not affected by the display filters above. It is noise only while the\n"
            f"muscle is relaxed. ▲ red = above the threshold.\n"
            "When the rows are too close, only every 2nd, 3rd... channel gets a value.")
        self.check_noise.setVisible(self.noise_monitor is not None)
        self.check_noise.toggled.connect(self._on_noise_toggled)
        form.addWidget(self.check_bandpass)
        form.addWidget(self.check_notch)
        form.addWidget(self.check_noise)
        form.addWidget(self.check_pause)
        self.label_info = QtWidgets.QLabel("Configure and start streaming.")
        self.label_info.setWordWrap(True)
        form.addWidget(self.label_info)
        form.addStretch(1)

        self.spin_window.valueChanged.connect(self._update_x_range)
        self.combo_display_fs.currentIndexChanged.connect(self._rebuild_buffers)
        self.combo_refresh.currentIndexChanged.connect(self._update_timer_interval)

        # Plot area: probes side by side on top, AUX below
        self.probe_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.aux_widget = pg.GraphicsLayoutWidget()
        # The AUX rows are discarded and rebuilt at every streaming start (_create_plots).
        # With Qt's default spatial index the scene can keep an entry of a discarded row,
        # and the program then crashes at the next repaint (access violation, seen after
        # Stop -> Start streaming in a large window). No index = nothing stale to keep; the
        # scene holds a few dozen items, so the index is not needed for speed.
        self.aux_widget.scene().setItemIndexMethod(QtWidgets.QGraphicsScene.NoIndex)
        self.plot_splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.plot_splitter.addWidget(self.probe_splitter)
        self.plot_splitter.addWidget(self.aux_widget)
        self.plot_splitter.setStretchFactor(0, 4)
        self.plot_splitter.setStretchFactor(1, 1)

        layout = QtWidgets.QHBoxLayout(self)
        self._controls = controls
        controls.setFixedWidth(controls.sizeHint().width())   # no clipped labels with large fonts
        layout.addWidget(controls)
        layout.addWidget(self.plot_splitter, 1)

    def apply_theme(self) -> None:
        """Colours of the current theme on the plots that exist (called by the main window
        when the theme changes). Nothing is rebuilt: the traces keep running."""
        for i, (widget, curve) in enumerate(self._probe_plots.values()):
            style.restyle_plot(widget)
            curve.setPen(pg.mkPen(style.trace_color(i), width=1))
        self.aux_widget.setBackground(style.PLOT_BACKGROUND)
        for label in self._aux_labels:
            label.setText(label.text, color=style.PLOT_FOREGROUND)
        for row, (_key, plot, curve) in enumerate(self._aux_curves):
            style.restyle_plot(plot)
            curve.setPen(pg.mkPen(style.trace_color(row + 3), width=1.5))
        self._controls.setFixedWidth(self._controls.sizeHint().width())

    # =======================================================================
    # Configuration
    # =======================================================================
    def configure(self, config: AcquisitionConfig) -> None:
        """Rebuild the source list, buffers and plots for a new configuration."""
        self.config = config
        self.list_sources.blockSignals(True)
        self.list_sources.clear()
        for probe in config.active_probes():
            item = QtWidgets.QListWidgetItem(f"{probe.display_label}  [{probe.n_bio_channels} ch]")
            item.setData(QtCore.Qt.UserRole, probe.input_index)
            item.setCheckState(QtCore.Qt.Checked)
            self.list_sources.addItem(item)
        if config.enabled_aux_channels() or config.trigger.source != TRIGGER_SOURCE_NONE:
            item = QtWidgets.QListWidgetItem("Auxiliary channels / trigger")
            item.setData(QtCore.Qt.UserRole, AUX_KEY)
            item.setCheckState(QtCore.Qt.Checked)
            self.list_sources.addItem(item)
        self.list_sources.blockSignals(False)
        self._create_plots()
        self._rebuild_buffers()
        self._layout_plots()

    def _restore_plot_split(self) -> None:
        """Give the EMG plots 4/5 of the height (and the auxiliary rows 1/5) again.

        While there is no EMG plot (before the first streaming start) the splitter gives
        the whole height to the auxiliary panel as soon as the tab is laid out, for
        example when the tab is opened before streaming, and it does not give it back
        when the plots appear: the EMG traces were then squashed into a thin strip at the
        top. Called by _create_plots only when plots appear in an empty panel, so a split
        changed by hand is kept from one streaming start to the next.
        """
        total = sum(self.plot_splitter.sizes())
        if total > 0:                                # 0: not laid out yet, the stretch factors apply
            self.plot_splitter.setSizes([total * 4 // 5, total - total * 4 // 5])

    def _create_plots(self) -> None:
        """One PlotWidget per probe + one row per AUX channel."""
        had_probe_plots = bool(self._probe_plots)
        for widget, _curve in self._probe_plots.values():
            widget.setParent(None)
            widget.deleteLater()
        self._probe_plots = {}
        self._noise_label_pt = {}
        for i, probe in enumerate(self.config.active_probes()):
            widget = pg.PlotWidget(title=probe.display_label, axisItems={"right": ChannelValueAxis("right")})
            style.compact_plot(widget)
            widget.setLabel("bottom", "Time", "s")
            widget.showGrid(x=True, y=False, alpha=0.3)
            widget.setMouseEnabled(x=False, y=True)
            widget.getPlotItem().getAxis("left").setWidth(32)
            # Right axis: RMS of every channel (filled by _update_noise_labels)
            value_axis = widget.getPlotItem().getAxis("right")
            value_axis.setStyle(tickLength=0)
            value_axis.setGrid(False)
            widget.setLabel("right", "RMS (µV)")
            value_axis.setWidth(self._noise_axis_width())
            widget.showAxis("right", self._noise_labels_wanted())
            curve = widget.plot(pen=pg.mkPen(style.trace_color(i), width=1), connect="finite")
            self.probe_splitter.addWidget(widget)
            self._probe_plots[probe.input_index] = (widget, curve)
        if self._probe_plots and not had_probe_plots:
            self._restore_plot_split()

        self.aux_widget.clear()
        self._aux_curves = []
        self._aux_labels = []
        cfg = self.config
        aux_rows = [(a.display_label, a.index) for a in cfg.enabled_aux_channels()]
        if cfg.trigger.source != TRIGGER_SOURCE_NONE:
            aux_rows.append(("Binary trigger", "trigger"))
        previous = None
        for row, (label, key) in enumerate(aux_rows):
            # Horizontal label to the left of each row (a rotated axis label does
            # not fit in the thin AUX rows)
            self._aux_labels.append(self.aux_widget.addLabel(
                label, row=row, col=0, size=f"{style.PLOT_LABEL_PT}pt", color=style.PLOT_FOREGROUND,
                justify="right"))
            plot = self.aux_widget.addPlot(row=row, col=1)
            style.compact_plot(plot)
            plot.getAxis("left").enableAutoSIPrefix(False)
            plot.showGrid(x=True, y=True, alpha=0.3)
            if previous is not None:
                plot.setXLink(previous)
            curve = plot.plot(pen=pg.mkPen(style.trace_color(row + 3), width=1.5))
            self._aux_curves.append((key, plot, curve))
            previous = plot
        self._update_x_range()

    def _rebuild_buffers(self) -> None:
        """(Re)create the display ring buffers and decimators."""
        if self.config is None:
            return
        self.display_fs = int(self.combo_display_fs.currentData())
        factor = decimation_factor(self.config.sampling_frequency, self.display_fs)
        self.display_fs = self.config.sampling_frequency / factor
        capacity = int(MAX_WINDOW_S * self.display_fs) + 10
        self._buffers, self._decimators = {}, {}
        for probe in self.config.active_probes():
            self._buffers[probe.input_index] = RingBuffer(capacity, probe.n_bio_channels)
            self._decimators[probe.input_index] = StreamDecimator(factor)
        n_aux = len(self.config.enabled_aux_channels()) + 1          # +1 for the binary trigger
        self._buffers[AUX_KEY] = RingBuffer(capacity, n_aux)
        self._decimators[AUX_KEY] = StreamDecimator(factor)
        self._rebuild_display_filters()
        self.label_info.setText(f"Sampling {self.config.sampling_frequency} Hz, displayed at "
                                f"{self.display_fs:g} Hz (1 of {factor} samples).")

    def _rebuild_display_filters(self) -> None:
        """Causal filters applied to the displayed EMG only."""
        self._display_filters = {}
        if self.config is None:
            return
        fs = self.config.sampling_frequency
        sos = filters.combine_sos(
            filters.design_bandpass(fs, 20, 450) if self.check_bandpass.isChecked() else None,
            filters.design_notch(fs, 50) if self.check_notch.isChecked() else None)
        if sos is not None:
            for probe in self.config.active_probes():
                self._display_filters[probe.input_index] = filters.CausalFilter(sos, probe.n_bio_channels)

    def _layout_plots(self) -> None:
        """Show / hide plots according to the checked items."""
        checked = {self.list_sources.item(i).data(QtCore.Qt.UserRole)
                   for i in range(self.list_sources.count())
                   if self.list_sources.item(i).checkState() == QtCore.Qt.Checked}
        for idx, (widget, _curve) in self._probe_plots.items():
            widget.setVisible(idx in checked)
        self.aux_widget.setVisible(AUX_KEY in checked and bool(self._aux_curves))

    def _update_x_range(self) -> None:
        window = self.spin_window.value()
        for widget, _curve in self._probe_plots.values():
            widget.setXRange(-window, 0, padding=0)
        for _key, plot, _curve in self._aux_curves:
            plot.setXRange(-window, 0, padding=0)

    def _update_timer_interval(self) -> None:
        self._timer.setInterval(int(1000 / self.combo_refresh.currentData()))

    # =======================================================================
    # RMS values beside the traces
    # =======================================================================
    def _noise_labels_wanted(self) -> bool:
        return self.noise_monitor is not None and self.check_noise.isChecked()

    def _on_noise_toggled(self, _checked: bool) -> None:
        for widget, _curve in self._probe_plots.values():
            widget.showAxis("right", self._noise_labels_wanted())
        self._update_noise_labels(force=True)

    @staticmethod
    def _noise_font(point_size: float) -> QtGui.QFont:
        font = QtGui.QFont(QtWidgets.QApplication.font())
        font.setPointSizeF(point_size)
        return font

    def _noise_axis_width(self) -> int:
        """Room for the widest value in the largest font, plus the axis label."""
        widest = f"{style.NOISE_OVER_THRESHOLD_MARK} 888.8"
        text = QtGui.QFontMetricsF(self._noise_font(style.PLOT_TICK_PT)).horizontalAdvance(widest)
        label = QtGui.QFontMetricsF(self._noise_font(style.PLOT_LABEL_PT)).height()
        return int(math.ceil(text + label + 12))

    @staticmethod
    def _channel_number_step(n_channels: int) -> int:
        """Every how many channels the left axis writes a channel number."""
        return max(1, n_channels // 16)

    def _noise_label_fit(self, row_px: float, number_step: int = 1) -> tuple:
        """(font size in points, channel step) so that the values of consecutive rows do not touch.

        ``row_px``: distance between two traces on screen. The font shrinks down to
        NOISE_LABEL_MIN_PT; if that is still too large, only every ``step``-th channel
        gets a value. ``number_step``: step of the channel numbers on the left axis; the
        step is a divisor or a multiple of it, so that the numbered channels keep a value
        (or, when even fewer fit, every value sits on a numbered channel).
        """
        cap_per_pt = QtGui.QFontMetricsF(self._noise_font(style.PLOT_TICK_PT)).capHeight() / style.PLOT_TICK_PT
        step = 1
        if row_px > 0 and (row_px - NOISE_LABEL_GAP_PX) / cap_per_pt < NOISE_LABEL_MIN_PT:
            needed = int(math.ceil((NOISE_LABEL_MIN_PT * cap_per_pt + NOISE_LABEL_GAP_PX) / row_px))
            divisors = [d for d in range(1, number_step + 1) if number_step % d == 0 and d >= needed]
            step = divisors[0] if divisors else number_step * int(math.ceil(needed / number_step))
        fitted = (step * row_px - NOISE_LABEL_GAP_PX) / cap_per_pt
        size = min(float(style.PLOT_TICK_PT), max(NOISE_LABEL_MIN_PT, math.floor(fitted * 4) / 4))
        return size, step

    def _update_noise_labels(self, force: bool = False) -> None:
        """Write the RMS of every channel on the right axis of its probe (twice per second)."""
        if not self._noise_labels_wanted():
            return
        now = time.monotonic()
        if not force and now - self._noise_labels_time < NOISE_LABEL_PERIOD_S:
            return
        self._noise_labels_time = now
        rms = self.noise_monitor.live_rms_uv()
        threshold = self.noise_monitor.threshold_uv
        spacing = self.spin_spacing.value()
        for idx, (widget, _curve) in self._probe_plots.items():
            values = rms.get(idx)
            if values is None or not widget.isVisible():
                continue
            n_ch = values.size
            axis = widget.getPlotItem().getAxis("right")
            size, step = self._noise_label_fit(widget.getPlotItem().vb.height() / (n_ch + 1),
                                               self._channel_number_step(n_ch))
            if size != self._noise_label_pt.get(idx):
                self._noise_label_pt[idx] = size
                axis.setStyle(tickFont=self._noise_font(size))
            offsets = (n_ch - 1 - np.arange(n_ch)) * spacing
            ticks = []
            for ch in range(0, n_ch, step):
                above = bool(np.isfinite(values[ch]) and values[ch] > threshold)
                mark = f"{style.NOISE_OVER_THRESHOLD_MARK} " if above else ""
                ticks.append((float(offsets[ch]), mark + format_uv(values[ch])))
            axis.setTicks([ticks])

    # =======================================================================
    # Streaming
    # =======================================================================
    def set_streaming(self, streaming: bool) -> None:
        """Start/stop the redraw timer; clear buffers when streaming starts."""
        if streaming:
            for buf in self._buffers.values():
                buf.clear()
            for dec in self._decimators.values():
                dec.reset()
            self._rebuild_display_filters()
            self._update_timer_interval()
            self._timer.start()
        else:
            self._timer.stop()

    def on_chunk(self, processed: ProcessedChunk) -> None:
        """Decimate and store the new samples (called for every chunk)."""
        if self.config is None:
            return
        chunk = processed.chunk
        for idx, emg in chunk.emg.items():
            if idx not in self._buffers:
                continue
            data = emg
            if idx in self._display_filters:
                data = self._display_filters[idx].process(emg)
            self._buffers[idx].append(self._decimators[idx].process(data))
        aux_cols = [a.index for a in self.config.enabled_aux_channels()]
        aux = np.column_stack([chunk.aux[:, aux_cols], processed.trigger.astype(np.float32)]) \
            if aux_cols else processed.trigger.astype(np.float32)[:, None]
        self._buffers[AUX_KEY].append(self._decimators[AUX_KEY].process(aux))

    def _refresh_plots(self) -> None:
        """Redraw the visible plots (QTimer)."""
        if self.check_pause.isChecked() or self.config is None:
            return
        n_window = int(self.spin_window.value() * self.display_fs)
        spacing = self.spin_spacing.value()
        for idx, (widget, curve) in self._probe_plots.items():
            if not widget.isVisible():
                continue
            data = self._buffers[idx].get_last(n_window)
            if data.shape[0] < 2:
                continue
            n, n_ch = data.shape
            t = (np.arange(n) - n + 1) / self.display_fs
            offsets = (n_ch - 1 - np.arange(n_ch)) * spacing
            y = np.vstack([data + offsets[None, :], np.full((1, n_ch), np.nan)])
            x = np.append(t, np.nan)
            curve.setData(np.tile(x, n_ch), y.T.ravel(), connect="finite")
            step = self._channel_number_step(n_ch)
            widget.getPlotItem().getAxis("left").setTicks(
                [[(offsets[ch], str(ch + 1)) for ch in range(0, n_ch, step)]])
            widget.setYRange(-spacing, n_ch * spacing, padding=0)
        self._update_noise_labels()
        if self.aux_widget.isVisible() and self._aux_curves:
            data = self._buffers[AUX_KEY].get_last(n_window)
            if data.shape[0] >= 2:
                t = (np.arange(data.shape[0]) - data.shape[0] + 1) / self.display_fs
                for col, (_key, _plot, curve) in enumerate(self._aux_curves):
                    column = col if _key != "trigger" else data.shape[1] - 1
                    curve.setData(t, data[:, column])

    def _auto_spacing(self) -> None:
        """Choose a channel spacing from the signal amplitude of the visible probes."""
        stds = []
        for idx, (widget, _curve) in self._probe_plots.items():
            if widget.isVisible():
                data = self._buffers[idx].get_last(int(self.display_fs * 2))
                if data.size:
                    stds.append(np.nanmedian(np.nanstd(data, axis=0)))
        if stds and np.isfinite(np.median(stds)) and np.median(stds) > 0:
            self.spin_spacing.setValue(float(6 * np.median(stds)))
