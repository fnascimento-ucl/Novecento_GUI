"""
force_feedback_window.py
========================

Visual force feedback shown to the subject.

ForceFeedbackPlot    The plot itself (dark grey background, thick lines). Three modes:
                     * 'free'        : scrolling force of the last N seconds, optional
                                       horizontal target line (no trajectory running)
                     * 'scroll'      : trajectory running, SCROLLING view. The current
                                       instant is fixed in the middle of the plot (x = 0);
                                       the target trajectory moves from right to left
                                       ("comes towards" the subject) and the produced
                                       force is drawn on the left half. Default +/-5 s,
                                       which gives fine time resolution for long trials.
                     * 'full'        : trajectory running, whole trial on a fixed axis
                                       (the previous behaviour, still selectable).
FeedbackPanel        Plot + big value label. This is the widget that can be DOCKED in
                     the Force feedback tab or DETACHED into its own window.
ForceFeedbackWindow  Top-level window that hosts the FeedbackPanel when detached, so it
                     can be moved to the subject's screen (F11 = full screen, Esc leaves
                     full screen). Closing it docks the panel back into the tab.

The colours, the cursor shape and the line thickness come from the theme (style.FEEDBACK_*).
In the Classic theme the background is dark GREY, not black, to reduce visual fatigue
during long sessions. apply_theme() of the three classes recolours them while they are shown.

All three are created and driven by gui/force_feedback_tab.ForceFeedbackTab.
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets

from . import style

N_TARGET_POINTS = 400          # resolution of the moving target line in scroll mode
# A noise target has one breakpoint every 10 ms (thousands of points); the others have a few.
DENSE_TARGET_POINTS = 400      # a target with more breakpoints than this is "dense"
DENSE_TARGET_STEP_S = 0.01     # scroll mode, dense target: one point per 10 ms ...
MAX_SCROLL_POINTS = 2001       # ... but never more points than this
MAX_FULL_VIEW_POINTS = 2000    # whole-trial view: a dense target is drawn with about this many points


def thin_for_drawing(time_s: np.ndarray, level: np.ndarray,
                     max_points: int = MAX_FULL_VIEW_POINTS) -> tuple[np.ndarray, np.ndarray]:
    """Fewer points of a long target for DRAWING it whole (thick lines with thousands of
    points are slow to redraw 30 times per second).

    The points are taken in groups; of each group the lowest and the highest are kept,
    in the order they occur, so no peak and no step of the target is lost. Targets with
    up to ``max_points`` points are returned unchanged. Only the picture is thinned:
    the target used for the recording is not touched.
    """
    if time_s.size <= max_points:
        return time_s, level
    group = int(np.ceil(time_s.size / (max_points / 2)))
    n_groups = time_s.size // group
    t = time_s[:n_groups * group].reshape(n_groups, group)
    y = level[:n_groups * group].reshape(n_groups, group)
    lowest, highest = y.argmin(axis=1), y.argmax(axis=1)
    first, second = np.minimum(lowest, highest), np.maximum(lowest, highest)
    rows = np.arange(n_groups)
    thin_t = np.column_stack([t[rows, first], t[rows, second]]).ravel()
    thin_y = np.column_stack([y[rows, first], y[rows, second]]).ravel()
    return (np.concatenate([thin_t, time_s[n_groups * group:]]),
            np.concatenate([thin_y, level[n_groups * group:]]))


class ForceFeedbackPlot(pg.PlotWidget):
    """Force feedback plot (free / scroll / full modes)."""

    def __init__(self, big: bool = False, parent=None):
        super().__init__(parent=parent, background=style.FEEDBACK_BACKGROUND)
        self.mode = "free"
        self.window_s = 10.0            # free mode: seconds shown
        self.half_window_s = 5.0        # scroll mode: seconds before and after "now"
        self.total_duration_s = 0.0
        self._bp_t = np.array([0.0])    # trajectory breakpoints (time, level)
        self._bp_y = np.array([0.0])
        plot = self.getPlotItem()
        plot.showGrid(x=False, y=True, alpha=0.15)
        plot.setMouseEnabled(x=False, y=False)
        plot.hideButtons()
        self.setMenuEnabled(False)
        self._big = big
        self.target_curve = plot.plot()
        self.force_curve = plot.plot()
        self.cursor = pg.ScatterPlotItem(pen=pg.mkPen(None))
        plot.addItem(self.cursor)
        self.target_line = pg.InfiniteLine(angle=0)          # free mode target level
        plot.addItem(self.target_line)
        self.target_line.hide()
        self.now_line = pg.InfiniteLine(0, angle=90)         # scroll mode "now" marker
        plot.addItem(self.now_line)
        self.now_line.hide()
        self.message = pg.TextItem("", color=style.FEEDBACK_CURSOR, anchor=(0.5, 0))
        plot.addItem(self.message, ignoreBounds=True)
        self.set_big(big)
        self.set_units_label("%MVC")

    # -- appearance --------------------------------------------------------------
    def set_big(self, big: bool) -> None:
        """Line widths and fonts: big when detached for the subject, normal when docked.
        The colours, cursor shape and thickness are those of the current theme."""
        self._big = big
        base_width = 6 if big else 3
        line_width = base_width * style.FEEDBACK_LINE_SCALE
        tick_pt = style.FEEDBACK_BIG_TICK_PT if big else style.PLOT_TICK_PT
        self._label_pt = style.FEEDBACK_BIG_LABEL_PT if big else style.PLOT_LABEL_PT
        plot = self.getPlotItem()
        style.compact_plot(plot, tick_pt, self._label_pt)
        for axis_name in ("left", "bottom"):
            axis = plot.getAxis(axis_name)
            axis.setPen(pg.mkPen(style.FEEDBACK_AXIS))
            axis.setTextPen(pg.mkPen(style.FEEDBACK_AXIS))
            if axis.labelText:                       # re-apply colour + new size
                self._set_axis_label(axis_name, axis.labelText)
        self.target_curve.setPen(pg.mkPen(style.FEEDBACK_TARGET, width=(base_width + 2) * style.FEEDBACK_LINE_SCALE))
        self.force_curve.setPen(pg.mkPen(style.FEEDBACK_FORCE, width=line_width))
        self.cursor.setSymbol(style.FEEDBACK_CURSOR_SYMBOL)
        self.cursor.setBrush(pg.mkBrush(style.FEEDBACK_CURSOR))
        self.cursor.setSize(4 * base_width * style.FEEDBACK_CURSOR_SCALE)
        self.message.setColor(style.FEEDBACK_CURSOR)
        self.target_line.setPen(pg.mkPen(style.FEEDBACK_TARGET, width=line_width, style=QtCore.Qt.DashLine))
        self.now_line.setPen(pg.mkPen(style.FEEDBACK_AXIS, width=1, style=QtCore.Qt.DashLine))
        font = QtGui.QFont()
        font.setPointSize(28 if big else 14)
        font.setBold(True)
        self.message.setFont(font)

    def apply_theme(self) -> None:
        """Colours, cursor and line thickness of the current theme."""
        self.setBackground(style.FEEDBACK_BACKGROUND)
        self.set_big(self._big)

    def _set_axis_label(self, axis_name: str, text: str) -> None:
        """Axis label with the feedback colour and the current font size.

        (pyqtgraph replaces the whole label style when setLabel gets style
        arguments, so colour and size are always passed together.)
        """
        self.getPlotItem().setLabel(axis_name, text, **{"color": style.FEEDBACK_AXIS,
                                                        "font-size": f"{self._label_pt}pt"})

    def set_units_label(self, text: str) -> None:
        self._set_axis_label("left", text)

    def set_y_limit(self, y_max: float | None) -> None:
        """Fixed y range [-5%, y_max] or automatic if None."""
        plot = self.getPlotItem()
        if y_max is None:
            plot.enableAutoRange(axis="y")
        else:
            plot.setYRange(-0.05 * y_max, y_max, padding=0)

    def set_message(self, text: str) -> None:
        """Big centred message (e.g. countdown during the MVC)."""
        self.message.setText(text)
        view = self.getPlotItem().viewRange()
        self.message.setPos((view[0][0] + view[0][1]) / 2, view[1][1])

    # -- modes ----------------------------------------------------------------------
    def set_free_mode(self, window_s: float, target_level: float | None) -> None:
        """Scrolling display of the last ``window_s`` seconds (no trajectory)."""
        self.mode = "free"
        self.window_s = window_s
        self.target_curve.setData([], [])
        self.cursor.setData([], [])
        self.now_line.hide()
        if target_level is None:
            self.target_line.hide()
        else:
            self.target_line.setValue(target_level)
            self.target_line.show()
        self.getPlotItem().setXRange(-window_s, 0, padding=0)
        self._set_axis_label("bottom", "Time (s)")

    def set_trajectory_mode(self, time_s: np.ndarray, level: np.ndarray, view: str = "scroll",
                            half_window_s: float = 5.0) -> None:
        """Prepare the display of a trajectory given by its breakpoints.

        view = 'scroll' -> current instant in the middle, trajectory moves (default)
        view = 'full'   -> whole trial on a fixed axis
        """
        self._bp_t, self._bp_y = np.asarray(time_s, float), np.asarray(level, float)
        self.total_duration_s = float(self._bp_t[-1])
        self.half_window_s = float(half_window_s)
        self.target_line.hide()
        self.force_curve.setData([], [])
        self.cursor.setData([], [])
        plot = self.getPlotItem()
        if view == "full":
            self.mode = "full"
            self.now_line.hide()
            self.target_curve.setData(*thin_for_drawing(self._bp_t, self._bp_y))
            plot.setXRange(0, self.total_duration_s, padding=0.01)
            self._set_axis_label("bottom", "Time (s)")
        else:
            self.mode = "scroll"
            self.now_line.show()
            plot.setXRange(-self.half_window_s, self.half_window_s, padding=0)
            self._set_axis_label("bottom", "Time relative to now (s)")
            self._draw_scrolling_target(0.0)

    @property
    def is_trajectory_mode(self) -> bool:
        return self.mode in ("scroll", "full")

    def _draw_scrolling_target(self, now_s: float) -> None:
        """Target between now-half and now+half (NaN outside the trial: line ends there)."""
        n_points = N_TARGET_POINTS
        if self._bp_t.size > DENSE_TARGET_POINTS:        # noise target: follow its 10 ms grid
            n_points = int(min(MAX_SCROLL_POINTS, max(N_TARGET_POINTS,
                                                      round(2 * self.half_window_s / DENSE_TARGET_STEP_S) + 1)))
        x = np.linspace(-self.half_window_s, self.half_window_s, n_points)
        t = now_s + x
        y = np.interp(t, self._bp_t, self._bp_y)
        y[(t < 0) | (t > self.total_duration_s)] = np.nan
        self.target_curve.setData(x, y, connect="finite")

    # -- data -----------------------------------------------------------------------
    def update_force(self, time_s: np.ndarray, force: np.ndarray) -> None:
        """Draw the force.

        free mode       : time_s <= 0, seconds before the newest sample
        scroll / full   : time_s = seconds since the trajectory started
        """
        if self.mode == "scroll":
            now = float(time_s[-1]) if time_s.size else 0.0
            self._draw_scrolling_target(now)
            relative = time_s - now
            keep = relative >= -self.half_window_s
            self.force_curve.setData(relative[keep], force[keep])
            if time_s.size:
                self.cursor.setData([0.0], [force[-1]])
            return
        self.force_curve.setData(time_s, force)
        if self.mode == "full" and time_s.size:
            self.cursor.setData([time_s[-1]], [force[-1]])


class FeedbackPanel(QtWidgets.QWidget):
    """Plot + value label. Docked in the Force feedback tab or hosted by ForceFeedbackWindow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoFillBackground(True)
        self.plot = ForceFeedbackPlot(big=False)
        self.label_value = QtWidgets.QLabel("")
        self.label_value.setAlignment(QtCore.Qt.AlignRight)
        self.label_value.setContentsMargins(0, 0, 8, 2)        # not against the edge of the screen
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.plot, 1)
        layout.addWidget(self.label_value)
        self.set_big(False)
        self.apply_theme()

    def set_big(self, big: bool) -> None:
        self.plot.set_big(big)
        style.set_big_font(self.label_value, 18 if big else 11)

    def apply_theme(self) -> None:
        self.setStyleSheet(f"background-color: {style.FEEDBACK_BACKGROUND};")
        self.label_value.setStyleSheet(f"color: {style.FEEDBACK_AXIS};")
        self.plot.apply_theme()


class ForceFeedbackWindow(QtWidgets.QWidget):
    """Top-level window that hosts the detached FeedbackPanel.

    F11 toggles full screen, Esc leaves full screen. Closing the window emits
    ``closed`` and the tab docks the panel back (ForceFeedbackTab.attach_feedback).
    """

    closed = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setWindowTitle("Force feedback  (F11: full screen - close to dock it back)")
        self.apply_theme()
        self._layout = QtWidgets.QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self.resize(1000, 650)

    def apply_theme(self) -> None:
        self.setStyleSheet(f"background-color: {style.FEEDBACK_BACKGROUND};")

    def set_panel(self, panel: FeedbackPanel) -> None:
        self._layout.addWidget(panel)

    def toggle_full_screen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == QtCore.Qt.Key_F11:
            self.toggle_full_screen()
        elif event.key() == QtCore.Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        self.closed.emit()
        super().closeEvent(event)
