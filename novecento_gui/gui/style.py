"""
style.py
========

Colours, pens and small widget helpers shared by all GUI modules, so the look
of the application can be changed in one place.

The colours come from a theme (gui/themes.py). apply_theme() copies the theme
into the names below (PLOT_BACKGROUND, TRACE_COLORS, FEEDBACK_TARGET...), which
the GUI modules read when they draw, gives the application its palette and style
sheet, and then emits ``theme_notifier.changed`` so that the main window can ask
every tab to recolour what is already on screen (their apply_theme methods).
Until apply_theme() is called the names hold the Classic colours.

Used by: every module in gui/
"""

from __future__ import annotations

import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets

from . import themes
from .themes import (UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE, UCL_HERITAGE_BLUE,  # noqa: F401 (kept as style.UCL_*)
                     UCL_LIGHT_PURPLE, UCL_MID_PURPLE, UCL_PALE_PURPLE, UCL_WHITE)

current_theme = themes.BUILT_IN["Classic"]

# --- Main window plots (many traces) ------------------------------------------
PLOT_BACKGROUND = "#ffffff"
PLOT_FOREGROUND = "#303030"
TRACE_COLORS = list(themes.TRACES_CLASSIC)
MUTED_TEXT = "#484848"             # hints and secondary text of the windows

# --- Force feedback window (dark GREY in Classic, not black, to reduce visual fatigue)
FEEDBACK_BACKGROUND = "#3c3f41"
FEEDBACK_AXIS = "#b0b0b0"
FEEDBACK_TARGET = "#f5c242"        # trajectory to follow
FEEDBACK_FORCE = "#4fc3f7"         # force produced by the subject
FEEDBACK_CURSOR = "#ffffff"
FEEDBACK_CURSOR_SYMBOL = "o"       # pyqtgraph symbol (themes.CURSOR_SYMBOLS)
FEEDBACK_CURSOR_SCALE = 1.0
FEEDBACK_LINE_SCALE = 1.0
TARGET_PREVIEW = "#ac882e"         # the target colour, visible on PLOT_BACKGROUND (trajectory preview)

# --- Evoked potentials -------------------------------------------------------
EVOKED_WINDOW_BRUSH = (255, 200, 0, 40)
EVOKED_TRIGGER_LINE = "#888888"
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
# Colour scale of the per-channel RMS map: one hue, with the lightness changing in
# one direction from low to high. The scale runs from 0 to NOISE_SCALE_THRESHOLDS x
# the threshold chosen in the tab.
NOISE_SCALE_COLORS = [UCL_PALE_PURPLE, UCL_LIGHT_PURPLE, UCL_MID_PURPLE, UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE]
NOISE_SCALE_THRESHOLDS = 2.0
NOISE_NO_DATA = "#ececec"               # cell / bar without a value
# Channels above the threshold: frame in this colour with a ring of background
# around a smaller cell, and a triangle before the value (never the colour alone).
NOISE_OVER_THRESHOLD = "#c62828"
NOISE_OVER_THRESHOLD_MARK = "▲"
NOISE_TEXT_ON_LIGHT = "#1a1a1a"
NOISE_TEXT_ON_DARK = "#ffffff"
NOISE_CHANNEL_PT = 7                    # channel number inside a cell
NOISE_VALUE_PT = 9                      # RMS value inside a cell
NOISE_RESULT_BANNER_BACKGROUND = UCL_BRIGHT_PURPLE
NOISE_RESULT_BANNER_TEXT = UCL_WHITE


# ===========================================================================
# Themes
# ===========================================================================
class _ThemeNotifier(QtCore.QObject):
    """``changed`` is emitted after every apply_theme()."""

    changed = QtCore.pyqtSignal()


theme_notifier = _ThemeNotifier()


def _use(theme: themes.Theme) -> None:
    """Copy the colours of ``theme`` into the names the GUI modules read."""
    global current_theme
    current_theme = theme
    globals().update(
        PLOT_BACKGROUND=theme.plot_background, PLOT_FOREGROUND=theme.plot_foreground,
        TRACE_COLORS=list(theme.traces), MUTED_TEXT=theme.muted_text,
        FEEDBACK_BACKGROUND=theme.feedback_background, FEEDBACK_AXIS=theme.feedback_axis,
        FEEDBACK_TARGET=theme.feedback_target, FEEDBACK_FORCE=theme.feedback_force,
        FEEDBACK_CURSOR=theme.feedback_cursor, FEEDBACK_CURSOR_SYMBOL=theme.cursor_symbol,
        FEEDBACK_CURSOR_SCALE=theme.cursor_scale, FEEDBACK_LINE_SCALE=theme.feedback_line_scale,
        TARGET_PREVIEW=theme.target_on_plot,
        EVOKED_NEWEST_COLORS=list(theme.highlight), EVOKED_TRIGGER_LINE=theme.muted_text,
        EVOKED_NEWEST_TITLE_BACKGROUND=theme.highlight_banner, EVOKED_NEWEST_TITLE_TEXT=theme.highlight_banner_text,
        NOISE_SCALE_COLORS=list(theme.noise_scale), NOISE_NO_DATA=theme.no_data,
        NOISE_OVER_THRESHOLD=theme.warning,
        NOISE_RESULT_BANNER_BACKGROUND=theme.highlight_banner, NOISE_RESULT_BANNER_TEXT=theme.highlight_banner_text)


_standard_palette = None            # palette of the application before any theme (kept at the first apply_theme)


def standard_palette() -> QtGui.QPalette:
    """The palette the program had before any theme was applied (the original look)."""
    global _standard_palette
    if _standard_palette is None:
        _standard_palette = QtGui.QPalette(QtWidgets.QApplication.palette())
    return _standard_palette


def _palette(theme: themes.Theme) -> QtGui.QPalette:
    """Qt palette of a theme (the standard one for a theme that is not styled)."""
    if not theme.styled:
        return standard_palette()
    color, role = QtGui.QColor, QtGui.QPalette
    palette = QtGui.QPalette(color(theme.button), color(theme.window))
    link = theme.accent if themes.contrast(theme.accent, theme.window) >= themes.TEXT_CONTRAST else theme.text
    for which, value in ((role.Window, theme.window), (role.WindowText, theme.text), (role.Base, theme.surface),
                         (role.AlternateBase, themes.blend(theme.surface, theme.text, 0.05)),
                         (role.Text, theme.text), (role.Button, theme.button), (role.ButtonText, theme.button_text),
                         (role.ToolTipBase, theme.surface), (role.ToolTipText, theme.text),
                         (role.Highlight, theme.accent), (role.HighlightedText, theme.accent_text),
                         (role.Link, link), (role.PlaceholderText, theme.muted_text)):
        palette.setColor(which, color(value))
    for which in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(role.Disabled, which, color(theme.disabled_text))
    palette.setColor(role.Disabled, role.Highlight, color(themes.blend(theme.accent, theme.window, 0.5)))
    return palette


def _stylesheet(theme: themes.Theme) -> str:
    """Application style sheet: the start / stop buttons and hints of every theme, and for
    a styled theme the menu bar, toolbar, tabs and buttons."""
    t, mix = theme, themes.blend
    emphasis = "#ffffff" if t.is_dark else "#000000"
    sheet = f"""
QPushButton[role="go"] {{ background-color: {t.go}; color: {t.go_text}; font-weight: bold; }}
QPushButton[role="stop"] {{ background-color: {t.stop}; color: {t.stop_text}; font-weight: bold; }}
QPushButton[role="go"]:hover {{ background-color: {mix(t.go, emphasis, 0.12)}; }}
QPushButton[role="stop"]:hover {{ background-color: {mix(t.stop, emphasis, 0.12)}; }}
QPushButton[role="go"]:disabled, QPushButton[role="stop"]:disabled {{
    background-color: {mix(t.window, t.text, 0.1)}; color: {t.disabled_text}; }}
QLabel[role="muted"] {{ color: {t.muted_text}; }}
QLabel[role="placeholder"] {{ color: {t.muted_text}; border: 1px dashed {t.muted_text}; }}
"""
    if not t.styled:
        return sheet
    radius, border = t.corner_radius, t.border
    return f"""
QMenuBar {{ background-color: {t.header}; color: {t.header_text}; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background-color: {mix(t.header, t.header_text, 0.18)}; }}
QToolBar {{ background-color: {t.header}; border: none; padding: 3px; spacing: 3px; }}
QToolBar QToolButton {{ background: transparent; color: {t.header_text}; border: none;
    border-radius: {radius}px; padding: 4px 10px; }}
QToolBar QToolButton:hover {{ background-color: {mix(t.header, t.header_text, 0.18)}; }}
QToolBar QToolButton:pressed {{ background-color: {mix(t.header, t.header_text, 0.3)}; }}
QToolBar QToolButton:disabled {{ color: {mix(t.header_text, t.header, 0.55)}; }}
QToolBar::separator {{ background-color: {mix(t.header, t.header_text, 0.3)}; width: 1px; margin: 4px 5px; }}
QTabWidget::pane {{ border: 1px solid {border}; top: -1px; }}
QTabBar::tab {{ background-color: {t.button}; color: {t.button_text}; border: 1px solid {border};
    border-bottom: none; border-top-left-radius: {radius}px; border-top-right-radius: {radius}px;
    padding: 5px 14px; margin-right: 2px; }}
QTabBar::tab:hover {{ background-color: {mix(t.button, t.button_text, 0.1)}; }}
QTabBar::tab:selected {{ background-color: {t.accent}; color: {t.accent_text}; border-color: {t.accent}; }}
QPushButton {{ background-color: {t.button}; color: {t.button_text}; border: 1px solid {border};
    border-radius: {radius}px; padding: 4px 12px; }}
QPushButton:hover {{ background-color: {mix(t.button, t.button_text, 0.1)}; }}
QPushButton:pressed {{ background-color: {mix(t.button, t.button_text, 0.22)}; }}
QPushButton:disabled {{ background-color: {t.window}; color: {t.disabled_text};
    border-color: {mix(t.window, t.text, 0.14)}; }}
QPushButton[role="compact"] {{ padding: 1px 3px; }}
""" + sheet


def apply_theme(theme: themes.Theme | None = None) -> None:
    """Use ``theme`` (default: the built-in default theme) for everything drawn from now on,
    and tell the open windows to recolour themselves (theme_notifier.changed).

    Called by main.py at start, by the Appearance window and the View > Theme menu.
    """
    theme = theme if theme is not None else themes.BUILT_IN[themes.DEFAULT_THEME]
    _use(theme)
    pg.setConfigOptions(antialias=False, background=PLOT_BACKGROUND, foreground=PLOT_FOREGROUND)
    app = QtWidgets.QApplication.instance()
    if app is not None:
        if app.style().objectName().lower() != "fusion":
            app.setStyle("Fusion")                  # the only Qt style that follows a palette everywhere
        standard_palette()                          # remembered before the first change
        palette = _palette(theme)
        app.setPalette(palette)
        QtWidgets.QToolTip.setPalette(palette)
        app.setStyleSheet(_stylesheet(theme))
    theme_notifier.changed.emit()


def configure_pyqtgraph(theme: themes.Theme | None = None) -> None:
    """Look of the program at start: the given theme, or the default one (tests, scripts)."""
    apply_theme(theme)


def set_role(widget: QtWidgets.QWidget, role: str) -> None:
    """Give a widget a role of the application style sheet, or none with "".

    Roles: 'go' and 'stop' (start / stop buttons), 'compact' (very small buttons),
    'muted' (hint text), 'placeholder' (dashed empty area). The colours follow the theme.
    """
    if (widget.property("role") or "") == role:
        return
    widget.setProperty("role", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def restyle_plot(plot) -> None:
    """Colours of the current theme on a plot that already exists: background (for a plot
    widget), axes, tick and axis labels, title and legend. The curves are left to the caller.

    ``plot`` can be a pg.PlotWidget or a pg.PlotItem.
    """
    if hasattr(plot, "setBackground"):
        plot.setBackground(PLOT_BACKGROUND)
    item = plot.getPlotItem() if hasattr(plot, "getPlotItem") else plot
    for name in ("left", "bottom", "right", "top"):
        axis = item.getAxis(name)
        axis.setPen(pg.mkPen(PLOT_FOREGROUND))
        axis.setTextPen(pg.mkPen(PLOT_FOREGROUND))
        axis.labelStyle = {**axis.labelStyle, "color": PLOT_FOREGROUND}
        if axis.labelText or axis.labelUnits:
            axis.setLabel(axis.labelText, axis.labelUnits)      # refresh with the new colour
    item.titleLabel.opts["color"] = PLOT_FOREGROUND
    if item.titleLabel.text:
        item.setTitle(item.titleLabel.text)
    if item.legend is not None:
        item.legend.setLabelTextColor(PLOT_FOREGROUND)
        for _sample, label in item.legend.items:
            label.setText(label.text)                           # drawn again in the new colour


def apply_text_settings(scale: float = 1.0, family: str = "") -> None:
    """Text size (1 = the system size) and font of the whole program.

    Call it once, before any window is built: the windows size their panels from the
    text when they are created. Called by main.py with the saved appearance settings.
    """
    app = QtWidgets.QApplication.instance()
    font = app.font()
    if family:
        font.setFamily(family)
    base = font.pointSizeF() if font.pointSizeF() > 0 else REFERENCE_POINT_SIZE
    font.setPointSizeF(base * scale)
    app.setFont(font)
    for name in ("PLOT_TICK_PT", "PLOT_LABEL_PT", "PLOT_TITLE_PT", "FEEDBACK_BIG_TICK_PT", "FEEDBACK_BIG_LABEL_PT",
                 "NOISE_CHANNEL_PT", "NOISE_VALUE_PT", "EVOKED_NEWEST_TITLE_PT"):
        globals()[name] = round(_REFERENCE_SIZES.setdefault(name, globals()[name]) * scale, 1)


_REFERENCE_SIZES: dict = {}             # font sizes at text scale 1 (filled by apply_text_settings)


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


def compact_plot(plot, tick_pt: float | None = None, label_pt: float | None = None,
                 title_pt: float | None = None) -> None:
    """Set small fonts for tick labels, axis labels and title of a plot
    (PLOT_TICK_PT, PLOT_LABEL_PT and PLOT_TITLE_PT unless other sizes are given).

    ``plot`` can be a pg.PlotWidget or a pg.PlotItem. Must be called right after
    creating the plot; later setLabel()/setTitle() calls keep these sizes
    (the sizes are stored in the axis labelStyle and in the title options).
    Called by: streaming_tab, force_feedback_tab, force_feedback_window, evoked_potentials_tab.
    """
    tick_pt = PLOT_TICK_PT if tick_pt is None else tick_pt
    label_pt = PLOT_LABEL_PT if label_pt is None else label_pt
    title_pt = PLOT_TITLE_PT if title_pt is None else title_pt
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
