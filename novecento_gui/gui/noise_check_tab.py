"""
noise_check_tab.py  -  TAB 5: noise of every EMG channel
========================================================

Shows the RMS of every channel in microvolts (processing/noise_check.py):

* probes whose electrode grid has a channel map (config/grid_definitions.py) are
  drawn as a MAP laid out like the grid on the skin: one cell per electrode,
  coloured by its RMS, with the channel number and the value inside;
* the other probes (no grid chosen, linear arrays, bipolar probes) are drawn as
  a BAR chart, one bar per channel.

Two views
---------
* Live        : RMS of the last second, refreshed twice per second.
* Rest check  : "Start rest check" measures a fixed duration while the subject
                relaxes; the result is then frozen on screen and (optionally)
                saved with the next recordings in Info.noise_check.

Channels above the threshold are framed in red, marked with a triangle and
listed in the left panel.

Data input : NoiseMonitor (owned by the controller, fed with every chunk)
Rebuild    : configure(AcquisitionConfig) <- controller.configuration_changed
Start/stop : set_streaming(bool)          <- controller.streaming_changed
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets

from ..config.acquisition_config import AcquisitionConfig
from ..config.grid_definitions import GRID_BY_NAME, NO_GRID_SELECTED
from ..processing.noise_check import NoiseCheckResult, NoiseMonitor, format_uv
from . import style

REFRESH_MS = 500
MAX_LISTED_CHANNELS = 12        # worst channels listed per probe in the left panel
# Sizes in screen pixels (logical pixels, the unit of the font sizes)
CELL_GAP_PX = 1.5               # white gap around every cell, each side
FLAGGED_RING_PX = 4.0           # from the red frame to the smaller cell inside it (white ring)
MAX_INSET = 0.3                 # gaps and rings never take more than this fraction of a cell


def _relative_luminance(rgb: np.ndarray) -> np.ndarray:
    """WCAG relative luminance of (n, 3) sRGB bytes."""
    c = np.asarray(rgb, dtype=float) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return linear @ np.array([0.2126, 0.7152, 0.0722])


class NoiseColorScale:
    """Value (uV) -> cell colour and readable text colour."""

    def __init__(self):
        colors = style.NOISE_SCALE_COLORS
        self.colormap = pg.ColorMap(np.linspace(0.0, 1.0, len(colors)), [pg.mkColor(c) for c in colors])
        self._light_text = _relative_luminance(np.array([pg.mkColor(style.NOISE_TEXT_ON_DARK).getRgb()[:3]]))[0]
        self._dark_text = _relative_luminance(np.array([pg.mkColor(style.NOISE_TEXT_ON_LIGHT).getRgb()[:3]]))[0]

    def colors(self, values: np.ndarray, scale_max: float) -> tuple[list, list]:
        """Return (fill QColors, text colour names) for ``values``; NaN -> NOISE_NO_DATA."""
        values = np.asarray(values, dtype=float)
        finite = np.isfinite(values)
        position = np.clip(np.where(finite, values, 0.0) / max(scale_max, 1e-9), 0.0, 1.0)
        rgba = self.colormap.map(position, mode="byte")
        luminance = _relative_luminance(rgba[:, :3])
        contrast_dark = (luminance + 0.05) / (self._dark_text + 0.05)
        contrast_light = (self._light_text + 0.05) / (luminance + 0.05)
        fills, texts = [], []
        for i in range(values.size):
            if finite[i]:
                fills.append(QtGui.QColor(int(rgba[i, 0]), int(rgba[i, 1]), int(rgba[i, 2])))
                texts.append(style.NOISE_TEXT_ON_LIGHT if contrast_dark[i] >= contrast_light[i]
                             else style.NOISE_TEXT_ON_DARK)
            else:
                fills.append(QtGui.QColor(style.NOISE_NO_DATA))
                texts.append(style.NOISE_TEXT_ON_LIGHT)
        return fills, texts


def _statistics(values: np.ndarray, threshold: float) -> str:
    """'median 6.2 uV . highest 31.0 uV . 3 above 15 uV' (or 'no data')."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return "no data"
    above = int(np.count_nonzero(finite > threshold))
    return (f"median {format_uv(float(np.median(finite)))} µV · "
            f"highest {format_uv(float(finite.max()))} µV · {above} above {threshold:g} µV")


def _panel_title(probe, values: np.ndarray, threshold: float, width: float) -> str:
    """Two-line title of a panel, with as much as fits in ``width`` screen pixels.

    A title wider than its panel would widen the whole column and push the other
    panels out of the window, so it is shortened instead: label + statistics,
    label only, or just 'IN1'. The width test uses a fixed worst-case text, so the
    title does not change while the values are updated.
    """
    font = QtGui.QFont(QtWidgets.QApplication.font())
    font.setPointSizeF(style.PLOT_TITLE_PT)
    metrics = QtGui.QFontMetricsF(font)
    label = probe.display_label
    widest = f"median 888.8 µV · highest 888.8 µV · 888 above {threshold:g} µV"
    margin = 2 * metrics.averageCharWidth()
    if width >= max(metrics.horizontalAdvance(label), metrics.horizontalAdvance(widest)) + margin:
        return f"{label}<br>{_statistics(values, threshold)}"
    if width >= metrics.horizontalAdvance(label) + margin:
        return f"{label}<br>&nbsp;"
    return f"{probe.name}<br>&nbsp;"


def _freeze_view(plot: pg.PlotItem) -> None:
    """No zoom / pan / context menu: the panels are read-outs, not explorable plots."""
    plot.setMouseEnabled(x=False, y=False)
    plot.setMenuEnabled(False)
    plot.hideButtons()
    plot.disableAutoRange()


# ===========================================================================
class GridMapPanel:
    """RMS of one probe drawn on the layout of its electrode grid."""

    def __init__(self, plot: pg.PlotItem, probe, channel_map: np.ndarray, scale: NoiseColorScale):
        self.plot, self.probe, self.scale = plot, probe, scale
        self.note_text = ""                     # shown under the panels by the tab (label_notes)
        self.channel_map = channel_map
        self.values = np.full(probe.n_bio_channels, np.nan)
        self.threshold = math.inf
        self._pixel = None                      # view units per screen pixel at the last redraw
        rows, cols = channel_map.shape
        plot.invertY(True)                      # first row of the map at the top
        plot.hideAxis("left")
        plot.hideAxis("bottom")
        _freeze_view(plot)
        plot.setRange(xRange=(0, cols), yRange=(0, rows), padding=0.01)
        frame_pen = pg.mkPen(style.NOISE_OVER_THRESHOLD, width=3)
        self.cells = []
        for r in range(rows):
            for c in range(cols):
                fill = QtWidgets.QGraphicsRectItem()
                fill.setPen(pg.mkPen(None))
                frame = QtWidgets.QGraphicsRectItem()
                frame.setPen(frame_pen)
                frame.setBrush(QtGui.QBrush(QtCore.Qt.NoBrush))
                frame.setVisible(False)
                text = pg.TextItem(anchor=(0.5, 0.5))
                text.setPos(c + 0.5, r + 0.5)
                for item in (fill, frame, text):
                    plot.addItem(item, ignoreBounds=True)
                self.cells.append({"channel": int(channel_map[r, c]), "row": r, "col": c, "fill": fill,
                                   "frame": frame, "text": text, "flagged": None, "html": None})
        # The stored maps are not always one cell per channel: a 13 x 5 grid has 65
        # positions for 64 channels (one channel is repeated), and a channel can be absent.
        on_map = [cell["channel"] for cell in self.cells]
        self.off_map = [ch for ch in range(1, probe.n_bio_channels + 1) if ch not in on_map]
        self.repeated = sorted({ch for ch in on_map if on_map.count(ch) > 1})
        # Text sizes needed to decide what fits in a cell
        self._value_metrics = QtGui.QFontMetricsF(self._font(style.NOISE_VALUE_PT, bold=True))
        self._small_metrics = QtGui.QFontMetricsF(self._font(style.NOISE_CHANNEL_PT, bold=True))
        self._channel_metrics = QtGui.QFontMetricsF(self._font(style.NOISE_CHANNEL_PT))

    @staticmethod
    def _font(point_size: float, bold: bool = False) -> QtGui.QFont:
        font = QtGui.QFont(QtWidgets.QApplication.font())
        font.setPointSizeF(point_size)
        font.setBold(bold)
        return font

    @staticmethod
    def _cell_rect(row: int, col: int, inset_x: float, inset_y: float) -> QtCore.QRectF:
        return QtCore.QRectF(col + inset_x, row + inset_y, 1 - 2 * inset_x, 1 - 2 * inset_y)

    def _logical_pixel(self) -> tuple:
        """Size of one screen pixel in map units (x, y)."""
        rect = self.plot.vb.sceneBoundingRect()
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        if rect.width() <= 0 or rect.height() <= 0:
            return (1e-3, 1e-3)
        return (abs(x1 - x0) / rect.width(), abs(y1 - y0) / rect.height())

    def _text_layout(self, marked: str, plain: str, pixel: tuple) -> str:
        """Richest text that fits inside the smallest (framed) cell.

        marked / plain: longest value text with / without the triangle.
        'A' channel over value, 'B' channel beside value, 'C' channel over value in
        small print, 'D' value only, 'E' value only in small print, '' nothing.
        """
        margin = 2 * (CELL_GAP_PX + FLAGGED_RING_PX)
        width, height = 1 / pixel[0] - margin, 1 / pixel[1] - margin
        big, small, chan = self._value_metrics, self._small_metrics, self._channel_metrics
        w_big, w_small = big.horizontalAdvance(marked), small.horizontalAdvance(plain)
        w_chan = chan.horizontalAdvance(str(int(self.channel_map.max())))
        # digits have no descender: the ascent is the visible height of a line
        candidates = (
            ("A", max(w_big, w_chan), chan.lineSpacing() + big.ascent()),
            ("B", w_chan + chan.horizontalAdvance("  ") + w_big, big.ascent()),
            ("C", max(w_small, w_chan), chan.lineSpacing() + small.ascent()),
            ("D", w_big, big.ascent()),
            ("E", w_small, small.ascent()),
        )
        for name, needed_width, needed_height in candidates:
            if width >= needed_width and height >= needed_height:
                return name
        return ""

    def update(self, values: np.ndarray, threshold: float, scale_max: float, title_width: float) -> None:
        """Redraw the cells. ``values``: (n_channels,) RMS in microvolts (NaN = no data)."""
        self.values, self.threshold = np.asarray(values, dtype=float), threshold
        per_cell = np.array([self.values[cell["channel"] - 1] if cell["channel"] <= self.values.size else np.nan
                             for cell in self.cells])
        flags = np.isfinite(per_cell) & (per_cell > threshold)
        fills, text_colors = self.scale.colors(per_cell, scale_max)
        plain = [format_uv(value) for value in per_cell]
        marked = [(f"{style.NOISE_OVER_THRESHOLD_MARK} " if flag else "") + value
                  for value, flag in zip(plain, flags)]
        # Gaps, frames and text follow the size of the cells on screen
        pixel = self._logical_pixel()
        resized = pixel != self._pixel
        self._pixel = pixel
        gap = [min(MAX_INSET / 2, CELL_GAP_PX * size) for size in pixel]
        ring = [min(MAX_INSET, (CELL_GAP_PX + FLAGGED_RING_PX) * size) for size in pixel]
        layout = self._text_layout(max(marked, key=len), max(plain, key=len), pixel)
        for i, cell in enumerate(self.cells):
            flagged = bool(flags[i])
            if resized or flagged != cell["flagged"]:
                cell["flagged"] = flagged
                cell["fill"].setRect(self._cell_rect(cell["row"], cell["col"], *(ring if flagged else gap)))
                cell["frame"].setRect(self._cell_rect(cell["row"], cell["col"], *gap))
                cell["frame"].setVisible(flagged)
            cell["fill"].setBrush(QtGui.QBrush(fills[i]))
            html = self._cell_html(cell["channel"], marked[i], plain[i], text_colors[i], layout)
            if html != cell["html"]:
                cell["html"] = html
                cell["text"].setHtml(html)
        self.plot.setTitle(_panel_title(self.probe, self.values, threshold, title_width))
        notes = []
        if self.off_map:
            listed = ", ".join(f"ch {ch} ({format_uv(self.values[ch - 1])} µV)" for ch in self.off_map[:6])
            more = f" and {len(self.off_map) - 6} more" if len(self.off_map) > 6 else ""
            notes.append(f"{self.probe.name}: not in the stored map of {self.probe.grid_name}: {listed}{more}")
        if self.repeated:
            listed = ", ".join(str(ch) for ch in self.repeated[:6])
            notes.append(f"{self.probe.name}: ch {listed} drawn twice (repeated in the stored map of "
                         f"{self.probe.grid_name})")
        self.note_text = "; ".join(notes)

    @staticmethod
    def _cell_html(channel: int, marked: str, plain: str, color: str, layout: str) -> str:
        if not layout:
            return ""
        big, small = style.NOISE_VALUE_PT, style.NOISE_CHANNEL_PT
        number = f'<span style="font-size:{small}pt">{channel}</span>'
        value_big = f'<span style="font-size:{big}pt; font-weight:bold">{marked}</span>'
        value_small = f'<span style="font-size:{small}pt; font-weight:bold">{plain}</span>'
        text = {"A": f"{number}<br>{value_big}", "B": f"{number}&nbsp;&nbsp;{value_big}",
                "C": f"{number}<br>{value_small}", "D": value_big, "E": value_small}[layout]
        return f'<div style="text-align:center; color:{color}">{text}</div>'

    def describe(self, scene_position: QtCore.QPointF) -> str | None:
        """Tooltip text for the cell under the mouse (None outside the map)."""
        if not self.plot.vb.sceneBoundingRect().contains(scene_position):
            return None
        point = self.plot.vb.mapSceneToView(scene_position)
        row, col = int(math.floor(point.y())), int(math.floor(point.x()))
        rows, cols = self.channel_map.shape
        if not (0 <= row < rows and 0 <= col < cols):
            return None
        channel = int(self.channel_map[row, col])
        value = self.values[channel - 1] if channel <= self.values.size else np.nan
        return _describe_channel(self.probe.name, channel, value, self.threshold)


# ===========================================================================
class BarPanel:
    """RMS of one probe as one bar per channel (probes without a grid map)."""

    def __init__(self, plot: pg.PlotItem, probe, scale: NoiseColorScale, hint: str):
        self.plot, self.probe, self.scale = plot, probe, scale
        self.note_text = hint                   # shown under the panels by the tab
        self.values = np.full(probe.n_bio_channels, np.nan)
        self.threshold = math.inf
        n = probe.n_bio_channels
        _freeze_view(plot)
        # Label hidden first: enableAutoSIPrefix(False) would otherwise freeze a scale
        # computed from the current axis range (see evoked_potentials_tab._decorate_epoch_plot)
        axis = plot.getAxis("left")
        axis.showLabel(False)
        axis.enableAutoSIPrefix(False)
        plot.setLabel("left", "RMS (µV)")
        plot.setLabel("bottom", "Channel")
        plot.showGrid(x=False, y=True, alpha=0.15)
        plot.setXRange(0.3, n + 0.7, padding=0)
        step = max(1, int(math.ceil(n / 16)))
        plot.getAxis("bottom").setTicks([[(ch, str(ch)) for ch in range(1, n + 1)
                                          if ch == 1 or ch % step == 0]])
        self.bars = pg.BarGraphItem(x=np.arange(1, n + 1), height=np.zeros(n), width=0.7)
        plot.addItem(self.bars, ignoreBounds=True)
        label_fill = pg.mkColor(style.PLOT_BACKGROUND)
        label_fill.setAlpha(235)
        self.line = pg.InfiniteLine(angle=0, movable=False,
                                    pen=pg.mkPen(style.NOISE_OVER_THRESHOLD, width=1.5, style=QtCore.Qt.DashLine),
                                    label="threshold", labelOpts={"position": 0.97, "anchors": [(1, 1), (1, 1)],
                                                                  "color": style.NOISE_OVER_THRESHOLD,
                                                                  "fill": label_fill})
        plot.addItem(self.line, ignoreBounds=True)

    def update(self, values: np.ndarray, threshold: float, scale_max: float, title_width: float) -> None:
        self.values, self.threshold = np.asarray(values, dtype=float), threshold
        finite = np.isfinite(self.values)
        fills, _text = self.scale.colors(self.values, scale_max)
        no_pen, over_pen = pg.mkPen(None), pg.mkPen(style.NOISE_OVER_THRESHOLD, width=2)
        self.bars.setOpts(height=np.where(finite, self.values, 0.0), brushes=fills,
                          pens=[over_pen if (ok and v > threshold) else no_pen
                                for ok, v in zip(finite, self.values)])
        self.line.setValue(threshold)
        highest = float(self.values[finite].max()) if finite.any() else 0.0
        self.plot.setYRange(0, max(scale_max, 1.1 * highest), padding=0)
        self.plot.setTitle(_panel_title(self.probe, self.values, threshold, title_width))

    def describe(self, scene_position: QtCore.QPointF) -> str | None:
        if not self.plot.vb.sceneBoundingRect().contains(scene_position):
            return None
        channel = int(round(self.plot.vb.mapSceneToView(scene_position).x()))
        if not 1 <= channel <= self.values.size:
            return None
        return _describe_channel(self.probe.name, channel, self.values[channel - 1], self.threshold)


def _describe_channel(probe_name: str, channel: int, value: float, threshold: float) -> str:
    text = f"{probe_name} channel {channel}: {format_uv(value)} µV RMS"
    if np.isfinite(value) and value > threshold:
        text += f"  ({style.NOISE_OVER_THRESHOLD_MARK} above {threshold:g} µV)"
    return text


# ===========================================================================
class NoiseCheckTab(QtWidgets.QWidget):
    """Tab 5 - RMS of every EMG channel, live or measured at rest."""

    def __init__(self, monitor: NoiseMonitor, parent=None):
        super().__init__(parent)
        self.monitor = monitor
        self.config: AcquisitionConfig | None = None
        self.scale = NoiseColorScale()
        self._panels: dict = {}               # input index -> GridMapPanel | BarPanel
        self._stretch: dict = {}              # input index -> stretch factor of its column
        self._color_bar: pg.ColorBarItem | None = None
        self._streaming = False
        self._build_ui()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._refresh)
        monitor.rest_check_finished.connect(self._on_rest_check_finished)
        monitor.rest_check_cancelled.connect(self._on_rest_check_cancelled)
        self._update_controls()

    # =======================================================================
    # UI
    # =======================================================================
    def _build_ui(self) -> None:
        controls = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(controls)

        form.addWidget(style.make_bold_label("Noise of every channel"))
        intro = QtWidgets.QLabel("RMS in µV, measured on the full-rate signal. It is noise only "
                                 "while the muscle is relaxed.")
        intro.setWordWrap(True)
        form.addWidget(intro)

        grid = QtWidgets.QFormLayout()
        self.spin_duration = style.make_spinbox(5.0, 1.0, 60.0, 1.0, 0, "s")
        self.spin_threshold = style.make_spinbox(self.monitor.threshold_uv, 1.0, 1000.0, 1.0, 0, "µV")
        self.spin_threshold.setToolTip("Channels above this RMS are framed in red and listed below,\n"
                                       "and marked beside their trace in the Streaming tab.\n"
                                       "The colour scale runs from 0 to twice this value.")
        grid.addRow("Rest check duration:", self.spin_duration)
        grid.addRow("Threshold:", self.spin_threshold)
        form.addLayout(grid)
        self.check_bandpass = QtWidgets.QCheckBox("Band-pass 20-450 Hz before measuring")
        self.check_bandpass.setChecked(self.monitor.bandpass_enabled)
        self.check_bandpass.setToolTip("Ticked: noise inside the EMG band. Unticked: raw signal, mean removed.\n"
                                       "Power-line interference is never removed: it is part of the noise.\n"
                                       "The recorded data are not affected.")
        form.addWidget(self.check_bandpass)

        self.button_check = QtWidgets.QPushButton("Start rest check")
        style.set_role(self.button_check, "go")
        self.button_check.setToolTip("Ask the subject to relax completely, then press.\n"
                                     "The result stays on screen until the next rest check.")
        form.addWidget(self.button_check)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        form.addWidget(self.progress)
        self.label_status = QtWidgets.QLabel("")
        self.label_status.setWordWrap(True)
        form.addWidget(self.label_status)

        form.addWidget(style.make_bold_label("Show"))
        self.radio_live = QtWidgets.QRadioButton("Live (last 1 s)")
        self.radio_result = QtWidgets.QRadioButton("Last rest check")
        self.radio_live.setChecked(True)
        form.addWidget(self.radio_live)
        form.addWidget(self.radio_result)
        self.check_save = QtWidgets.QCheckBox("Save the last rest check with the recordings")
        self.check_save.setChecked(self.monitor.save_with_recordings)
        self.check_save.setToolTip("Stored in Info.noise_check of every recording saved afterwards.")
        form.addWidget(self.check_save)

        form.addWidget(style.make_bold_label("Summary"))
        self.label_summary = QtWidgets.QLabel("")
        self.label_summary.setWordWrap(True)
        self.label_summary.setTextFormat(QtCore.Qt.RichText)
        self.label_summary.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.label_summary.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(self.label_summary)
        scroll.viewport().setAutoFillBackground(False)      # same background as the rest of the panel
        self.label_summary.setAutoFillBackground(False)
        form.addWidget(scroll, 1)

        self.spin_threshold.valueChanged.connect(self._on_threshold_changed)
        self.check_bandpass.toggled.connect(self._on_bandpass_toggled)
        self.button_check.clicked.connect(self._toggle_rest_check)
        self.radio_live.toggled.connect(self._refresh)
        self.check_save.toggled.connect(self._on_save_toggled)

        self.label_banner = QtWidgets.QLabel("")
        self.label_banner.setTextFormat(QtCore.Qt.RichText)
        self.graphics = pg.GraphicsLayoutWidget()
        # The plots are rebuilt at every streaming start. Without a spatial index the scene
        # cannot keep a stale entry of a discarded plot (seen as a crash at the next repaint
        # in a rebuilt pyqtgraph layout); with a few hundred items the index is not needed.
        self.graphics.scene().setItemIndexMethod(QtWidgets.QGraphicsScene.NoIndex)
        self.graphics.scene().sigMouseMoved.connect(self._on_mouse_moved)
        # Notes about the panels (channels missing from a stored map, probes shown as bars).
        # A wrapping label outside the plot layout, so that a long note cannot push the
        # panels out of the window.
        self.label_notes = QtWidgets.QLabel("")
        self.label_notes.setWordWrap(True)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.label_banner)
        right.addWidget(self.graphics, 1)
        right.addWidget(self.label_notes)

        layout = QtWidgets.QHBoxLayout(self)
        self._controls = controls
        controls.setFixedWidth(controls.sizeHint().width())   # no clipped labels with large fonts
        layout.addWidget(controls)
        layout.addLayout(right, 1)

    def apply_theme(self) -> None:
        """Colours of the current theme: a new colour scale, and the panels drawn again with it
        (called by the main window when the theme changes)."""
        self.scale = NoiseColorScale()
        self.graphics.setBackground(style.PLOT_BACKGROUND)
        self._controls.setFixedWidth(self._controls.sizeHint().width())
        if self.config is not None:
            self.configure(self.config)

    # =======================================================================
    # Configuration
    # =======================================================================
    def configure(self, config: AcquisitionConfig) -> None:
        """Rebuild one panel per active probe (map or bars) and the colour scale."""
        self.config = config
        self.graphics.clear()
        self._panels, self._stretch, self._color_bar = {}, {}, None
        probes = config.active_probes()
        for col, probe in enumerate(probes):
            plot = self.graphics.addPlot(row=0, col=col)
            style.compact_plot(plot)
            grid = GRID_BY_NAME.get(probe.grid_name)
            channel_map = grid.map_as_array() if grid is not None else None
            if channel_map is not None and channel_map.shape[1] > 1:
                self._panels[probe.input_index] = GridMapPanel(plot, probe, channel_map, self.scale)
                stretch = 3 * channel_map.shape[1]              # room for the value in every cell
            else:
                if probe.grid_name == NO_GRID_SELECTED:
                    hint = f"{probe.name}: no electrode grid chosen in the Setup tab, shown as bars"
                elif channel_map is None:
                    hint = f"{probe.name}: no channel map stored for {probe.grid_name}, shown as bars"
                else:
                    hint = ""
                self._panels[probe.input_index] = BarPanel(plot, probe, self.scale, hint)
                stretch = int(min(14, max(5, probe.n_bio_channels / 2)))
            self.graphics.ci.layout.setColumnStretchFactor(col, stretch)
            self._stretch[probe.input_index] = stretch
        if probes:
            self._color_bar = pg.ColorBarItem(values=(0.0, 1.0), width=16, colorMap=self.scale.colormap,
                                              label="RMS (µV)", interactive=False, colorMapMenu=False)
            style.compact_plot(self._color_bar)
            self.graphics.addItem(self._color_bar, row=0, col=len(probes))
        else:
            self.graphics.addLabel("No EMG probe is enabled.", row=0, col=0, color=style.PLOT_FOREGROUND)
        if self.monitor.last_result is None:
            self.radio_live.setChecked(True)
        self._update_controls()
        self._refresh()

    # =======================================================================
    # Streaming and rest check
    # =======================================================================
    def set_streaming(self, streaming: bool) -> None:
        """Start/stop the refresh timer."""
        self._streaming = streaming
        if streaming:
            self._timer.start()
        else:
            self._timer.stop()
        self._update_controls()
        self._refresh()

    def _toggle_rest_check(self) -> None:
        if self.monitor.rest_check_running:
            self.monitor.cancel_rest_check()
            return
        if self.monitor.start_rest_check(self.spin_duration.value()):
            self.radio_live.setChecked(True)          # watch the signal while it is measured
            self.label_status.setText("Measuring: keep the muscle relaxed.")
            self._update_controls()

    def _on_rest_check_finished(self, result: NoiseCheckResult) -> None:
        self.label_status.setText(f"Rest check done at {result.start_datetime:%H:%M:%S}.")
        self._update_controls()
        self.radio_result.setChecked(True)
        self._refresh()

    def _on_rest_check_cancelled(self) -> None:
        self.label_status.setText("Rest check cancelled.")
        self._update_controls()

    def _on_threshold_changed(self, value: float) -> None:
        self.monitor.threshold_uv = float(value)       # shared with the Streaming tab
        self._refresh()

    def _on_bandpass_toggled(self, checked: bool) -> None:
        self.monitor.set_bandpass(checked)

    def _on_save_toggled(self, checked: bool) -> None:
        self.monitor.save_with_recordings = bool(checked)

    def _update_controls(self) -> None:
        """Enable / label the widgets according to the streaming and rest-check state."""
        running = self.monitor.rest_check_running
        has_probes = bool(self._panels)
        self.button_check.setEnabled(self._streaming and has_probes)
        self.button_check.setText("Cancel rest check" if running else "Start rest check")
        style.set_role(self.button_check, "stop" if running else "go")
        self.spin_duration.setEnabled(not running)
        self.check_bandpass.setEnabled(not running)
        self.progress.setVisible(running)
        if not running:
            self.progress.setValue(0)
        has_result = self.monitor.last_result is not None
        self.radio_result.setEnabled(has_result)
        self.check_save.setEnabled(has_result)
        if not has_result and self.radio_result.isChecked():
            self.radio_live.setChecked(True)
        if not self._streaming and not running and not has_result:
            self.label_status.setText("Start streaming to measure.")
        elif self._streaming and self.label_status.text() == "Start streaming to measure.":
            self.label_status.setText("")

    # =======================================================================
    # Display
    # =======================================================================
    def _showing_result(self) -> bool:
        return self.radio_result.isChecked() and self.monitor.last_result is not None

    def _current_values(self) -> dict:
        """input index -> RMS (uV) of what is shown: last rest check or live."""
        if self._showing_result():
            return self.monitor.last_result.rms_uv()
        if self._streaming:
            return self.monitor.live_rms_uv()
        return {}

    def _banner_html(self) -> str:
        if self._showing_result():
            result = self.monitor.last_result
            band = (f"band-pass {result.bandpass_hz[0]:g}-{result.bandpass_hz[1]:g} Hz"
                    if result.bandpass_hz else "raw signal")
            text = (f"REST CHECK &middot; {result.start_datetime:%H:%M:%S} &middot; "
                    f"{result.duration_s:g} s &middot; {band}")
            return (f'<span style="background-color:{style.NOISE_RESULT_BANNER_BACKGROUND}; '
                    f'color:{style.NOISE_RESULT_BANNER_TEXT}; font-weight:bold">&nbsp;&nbsp;{text}&nbsp;&nbsp;</span>'
                    "&nbsp;&nbsp;frozen result, not the live signal")
        if not self._streaming:
            return "<b>Not streaming</b>"
        band = "band-pass 20-450 Hz" if self.monitor.bandpass_enabled else "raw signal"
        return f"<b>LIVE</b> &middot; RMS of the last second &middot; {band}"

    def _refresh(self, *_args) -> None:
        """Redraw the panels, the colour scale and the list (timer, and after every change)."""
        if self.monitor.rest_check_running:
            self.progress.setValue(int(round(100 * self.monitor.rest_check_progress)))
        if not self.isVisible():
            return
        threshold = self.spin_threshold.value()
        scale_max = style.NOISE_SCALE_THRESHOLDS * threshold
        values = self._current_values()
        self.label_banner.setText(self._banner_html())
        if self._color_bar is not None:
            self._color_bar.setLevels((0.0, scale_max))
            self._color_bar.axis.setTicks([[(0.0, "0"), (threshold / 2, f"{threshold / 2:g}"),
                                            (threshold, f"{threshold:g}"), (1.5 * threshold, f"{1.5 * threshold:g}"),
                                            (scale_max, f"≥{scale_max:g}")]])
        # Width every panel gets from the layout (plot area minus the colour scale, shared
        # in proportion to the column stretch factors)
        scale_width = self._color_bar.sceneBoundingRect().width() if self._color_bar is not None else 0.0
        shared_width = max(0.0, self.graphics.viewport().width() - scale_width)
        total_stretch = max(1, sum(self._stretch.values()))
        summary = []
        for idx, panel in self._panels.items():
            data = values.get(idx)
            if data is None or len(data) != panel.probe.n_bio_channels:
                data = np.full(panel.probe.n_bio_channels, np.nan)
            panel.update(np.asarray(data, dtype=float), threshold, scale_max,
                         shared_width * self._stretch[idx] / total_stretch)
            summary.append(self._probe_summary(panel.probe.display_label, panel.values, threshold))
        self.label_summary.setText("<br><br>".join(summary))
        notes = "; ".join(panel.note_text for panel in self._panels.values() if panel.note_text)
        if notes != self.label_notes.text():
            self.label_notes.setText(notes)
        self.label_notes.setVisible(bool(notes))

    @staticmethod
    def _probe_summary(label: str, values: np.ndarray, threshold: float) -> str:
        """Left-panel text of one probe: channels above the threshold, worst first."""
        finite = np.isfinite(values)
        if not finite.any():
            return f"<b>{label}</b><br>no data"
        head = (f"<b>{label}</b><br>median {format_uv(float(np.median(values[finite])))} µV · "
                f"highest {format_uv(float(values[finite].max()))} µV<br>")
        above = [int(i) for i in np.argsort(-np.where(finite, values, -np.inf))
                 if finite[i] and values[i] > threshold]
        if not above:
            return head + f"none of {int(finite.sum())} channels above {threshold:g} µV"
        listed = ", ".join(f"ch {i + 1} ({format_uv(values[i])})" for i in above[:MAX_LISTED_CHANNELS])
        more = f" and {len(above) - MAX_LISTED_CHANNELS} more" if len(above) > MAX_LISTED_CHANNELS else ""
        return (head + f"{len(above)} of {int(finite.sum())} channels above {threshold:g} µV, "
                f"worst first:<br>{listed}{more}")

    def _on_mouse_moved(self, scene_position) -> None:
        """Tooltip with the channel and value under the mouse."""
        for panel in self._panels.values():
            text = panel.describe(scene_position)
            if text:
                QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), text, self.graphics)
                return
        QtWidgets.QToolTip.hideText()

    def showEvent(self, event: QtGui.QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._refresh)      # after the layout, so the cell sizes are known

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self._refresh)
