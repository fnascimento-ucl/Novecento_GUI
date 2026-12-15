"""
style.py
========

Colours, pens and small widget helpers shared by all GUI modules, so the look
of the application can be changed in one place.

Used by: every module in gui/
"""

from __future__ import annotations

import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets

# --- Main window plots (light background, many traces) ----------------------
PLOT_BACKGROUND = "#ffffff"
PLOT_FOREGROUND = "#303030"
TRACE_COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e",
                "#17becf", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22"]

# --- Force feedback window (dark GREY, not black, to reduce visual fatigue) --
FEEDBACK_BACKGROUND = "#3c3f41"
FEEDBACK_AXIS = "#b0b0b0"
FEEDBACK_TARGET = "#f5c242"        # trajectory to follow
FEEDBACK_FORCE = "#4fc3f7"         # force produced by the subject
FEEDBACK_CURSOR = "#ffffff"

# --- UCL brand colours --------------------------------------------------------
# Main palette of the UCL visual guidelines (hex codes "for web"):
# https://www.ucl.ac.uk/brand-and-experience/brand/visual-guidelines/colour
# Bright purple is the signature colour (accessible on white, or with white text
# on it); mid purple is its substitute on dark purple backgrounds only.
UCL_DARK_PURPLE = "#361a54"
UCL_WHITE = "#fafafa"
UCL_BRIGHT_PURPLE = "#993bff"
UCL_MID_PURPLE = "#ba82ff"
UCL_LIGHT_PURPLE = "#ddbdff"
UCL_PALE_PURPLE = "#eedeff"
UCL_HERITAGE_BLUE = "#30d6ff"

# --- Evoked potentials -------------------------------------------------------
EVOKED_CURRENT = "#1f77b4"
EVOKED_HISTORY = (150, 150, 150, 90)
EVOKED_AVERAGE = "#d62728"
EVOKED_WINDOW_BRUSH = (255, 200, 0, 40)
# Newest stimulus (highlighted subplot): traces in these colours, one per channel
# (channels beyond the list keep their usual TRACE_COLORS), drawn thicker, and
# the title on a filled banner. Older subplots use TRACE_COLORS and a plain title.
EVOKED_NEWEST_COLORS = [UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE, UCL_HERITAGE_BLUE, UCL_MID_PURPLE]
EVOKED_NEWEST_TITLE_BACKGROUND = UCL_BRIGHT_PURPLE
EVOKED_NEWEST_TITLE_TEXT = UCL_WHITE
EVOKED_NEWEST_TITLE_PT = 11
EVOKED_TRACE_WIDTH = 2
EVOKED_NEWEST_TRACE_WIDTH = 3

# --- Noise check ----------------------------------------------------------------
# Colour scale of the per-channel RMS map: one hue (the UCL purples), light = low,
# dark = high, with lightness decreasing at every step. The scale runs from 0 to
# NOISE_SCALE_THRESHOLDS x the threshold chosen in the tab.
NOISE_SCALE_COLORS = [UCL_PALE_PURPLE, UCL_LIGHT_PURPLE, UCL_MID_PURPLE, UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE]
NOISE_SCALE_THRESHOLDS = 2.0
NOISE_NO_DATA = "#ececec"               # cell / bar without a value
# Channels above the threshold: red frame with a white ring around a smaller
# cell, and a triangle before the value (never the colour alone).
NOISE_OVER_THRESHOLD = "#c62828"
NOISE_OVER_THRESHOLD_MARK = "▲"
NOISE_TEXT_ON_LIGHT = "#1a1a1a"
NOISE_TEXT_ON_DARK = "#ffffff"
NOISE_CHANNEL_PT = 7                    # channel number inside a cell
NOISE_VALUE_PT = 9                      # RMS value inside a cell
NOISE_RESULT_BANNER_BACKGROUND = UCL_BRIGHT_PURPLE
NOISE_RESULT_BANNER_TEXT = UCL_WHITE

RECORDING_BUTTON_STYLE ="QPushButton { background-color: #c62828; color: white; font-weight: bold; }"
IDLE_BUTTON_STYLE = "QPushButton { background-color: #2e7d32; color: white; font-weight: bold; }"


def configure_pyqtgraph() -> None:
    """Global pyqtgraph options (called once in main.py)."""
    pg.setConfigOptions(antialias=False, background=PLOT_BACKGROUND, foreground=PLOT_FOREGROUND)


# --- Plot font sizes (points) ---------------------------------------------------
# pyqtgraph uses the application font by default, which is large when Windows
# text scaling is high and wastes plot space. These sizes are applied by
# compact_plot() to every plot in the GUI.
PLOT_TICK_PT = 8
PLOT_LABEL_PT = 9
PLOT_TITLE_PT = 9
# Detached subject feedback window: larger, readable from a distance
FEEDBACK_BIG_TICK_PT = 14
FEEDBACK_BIG_LABEL_PT = 14


def compact_plot(plot, tick_pt: float = PLOT_TICK_PT, label_pt: float = PLOT_LABEL_PT,
                 title_pt: float = PLOT_TITLE_PT) -> None:
    """Set small fonts for tick labels, axis labels and title of a plot.

    ``plot`` can be a pg.PlotWidget or a pg.PlotItem. Must be called right after
    creating the plot; later setLabel()/setTitle() calls keep these sizes
    (the sizes are stored in the axis labelStyle and in the title options).
    Called by: streaming_tab, force_feedback_tab, force_feedback_window, evoked_potentials_tab.
    """
    item = plot.getPlotItem() if hasattr(plot, "getPlotItem") else plot
    tick_font = QtGui.QFont()
    tick_font.setPointSizeF(tick_pt)
    for name in ("left", "bottom", "right", "top"):
        axis = item.getAxis(name)
        axis.setStyle(tickFont=tick_font)
        axis.labelStyle = {**axis.labelStyle, "font-size": f"{label_pt}pt"}
        if axis.labelText or axis.labelUnits:
            axis.setLabel(axis.labelText, axis.labelUnits)      # refresh with the new size
    item.titleLabel.opts["size"] = f"{title_pt}pt"
    if item.titleLabel.text:
        item.setTitle(item.titleLabel.text)


def trace_color(index: int) -> str:
    return TRACE_COLORS[index % len(TRACE_COLORS)]


def evoked_trace_color(index: int, newest: bool) -> str:
    """Colour of channel ``index`` in an evoked-potential subplot.

    The subplot holding the newest stimulus uses EVOKED_NEWEST_COLORS, the
    others (and the average plot) the usual TRACE_COLORS.
    Called by: evoked_potentials_tab.
    """
    if newest and index < len(EVOKED_NEWEST_COLORS):
        return EVOKED_NEWEST_COLORS[index]
    return trace_color(index)


def make_spinbox(value: float, minimum: float, maximum: float, step: float = 1.0,
                 decimals: int = 1, suffix: str = "") -> QtWidgets.QDoubleSpinBox:
    """QDoubleSpinBox with the usual settings."""
    box = QtWidgets.QDoubleSpinBox()
    box.setDecimals(decimals)
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    box.setValue(value)
    if suffix:
        box.setSuffix(" " + suffix)
    box.setKeyboardTracking(False)
    return box


def make_bold_label(text: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


REFERENCE_POINT_SIZE = 9.0      # Qt default font size on Windows


def set_big_font(widget: QtWidgets.QWidget, point_size: int) -> None:
    """Enlarge a widget font. ``point_size`` is relative to a 9 pt default, so the
    result follows the user's Windows text-size / scaling settings."""
    app_font = QtWidgets.QApplication.font()
    base = app_font.pointSizeF() if app_font.pointSizeF() > 0 else REFERENCE_POINT_SIZE
    font = widget.font()
    font.setPointSizeF(base * point_size / REFERENCE_POINT_SIZE)
    widget.setFont(font)


def color(name: str) -> QtGui.QColor:
    return QtGui.QColor(name)


ALIGN_CENTER = QtCore.Qt.AlignCenter
