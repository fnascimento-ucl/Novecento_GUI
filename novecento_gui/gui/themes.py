"""
themes.py
=========

Colour themes of the program: what a theme contains, the built-in themes, the
checks that tell whether its colours can be read, and the file that keeps the
user's choice and the user's own themes.

A Theme is a plain list of colours plus a few shape options. There is no Qt in
this module: gui/style.py turns the chosen theme into Qt colours (apply_theme)
and gui/appearance_dialog.py lets the user choose and change themes.

Built-in themes
---------------
UCL                white layout with the UCL purples (the default)
UCL pale purple    the same on a pale purple background
UCL dark purple    dark layout, for a dim room
Paediatric         bright and friendly; the subject keeps a star on a yellow path
Classic            the original look (version 1.0.0)

The UCL colours, and the pairs of text and background colour that may be used
with them, are those of the UCL visual guidelines (colour and typography pages):
https://www.ucl.ac.uk/brand-and-experience/brand/visual-guidelines/colour
The trace colours of the new themes were chosen with a palette validator: they
stay distinguishable with red-green colour blindness and clear 3:1 against the
plot background (TRACES_ON_LIGHT, TRACES_ON_DARK). Classic keeps the colours of
version 1.0.0, in which traces 2 and 3 (red, green) do not.

Where the settings are kept
---------------------------
One JSON file per user, ``appearance.json``: on Windows in %APPDATA%\\NovecentoGUI,
elsewhere in ~/.config/NovecentoGUI (or in the folder named by the environment
variable NOVECENTO_GUI_SETTINGS_DIR). It holds the name of the chosen theme, the
text size, and the user's own themes. A theme can also be saved alone to a
``.json`` file and loaded on another computer (export_theme / import_theme).

Used by: gui/style.py, gui/appearance_dialog.py, gui/main_window.py, main.py
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

# --- UCL brand colours (hex codes "for web" of the visual guidelines) -----------
UCL_DARK_PURPLE = "#361a54"
UCL_WHITE = "#fafafa"
UCL_BRIGHT_PURPLE = "#993bff"       # signature colour; readable only with white
UCL_MID_PURPLE = "#ba82ff"          # replaces bright purple on dark purple
UCL_LIGHT_PURPLE = "#ddbdff"
UCL_PALE_PURPLE = "#eedeff"
UCL_HERITAGE_BLUE = "#30d6ff"       # highlight, on dark purple only

# --- Trace colours (one per probe / channel) --------------------------------------
# Eight hues in an order in which neighbours stay apart with red-green colour
# blindness; every colour clears 3:1 against its background (thin traces).
TRACES_ON_LIGHT = ["#1f6fd0", "#d4541a", "#008f74", "#b57a00", "#d6498a", "#1e8a2c", "#6a4ce2", "#d93036"]
TRACES_ON_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
TRACES_CLASSIC = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e",
                  "#17becf", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22"]

# Cursor shapes of the subject feedback: pyqtgraph symbol -> name shown to the user
CURSOR_SYMBOLS = {"o": "Circle", "star": "Star", "d": "Diamond", "t1": "Triangle",
                  "s": "Square", "p": "Pentagon", "h": "Hexagon"}

TEXT_CONTRAST = 4.5         # WCAG AA for normal text
MARK_CONTRAST = 3.0         # lines and symbols against their background
LOOK_ALIKE = 8.0            # colour difference below which two lines can be confused

_HEX = re.compile(r"#[0-9a-fA-F]{6}")


# ===========================================================================
# Colour arithmetic
# ===========================================================================
def is_color(value) -> bool:
    """True for '#rrggbb'."""
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def _linear_rgb(color: str) -> tuple:
    channels = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)


def relative_luminance(color: str) -> float:
    """WCAG relative luminance, 0 (black) to 1 (white)."""
    r, g, b = _linear_rgb(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(color_a: str, color_b: str) -> float:
    """WCAG contrast ratio of two colours, 1 (same) to 21 (black on white)."""
    high, low = sorted((relative_luminance(color_a), relative_luminance(color_b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def is_dark(color: str) -> bool:
    return relative_luminance(color) < 0.18


def blend(color_a: str, color_b: str, amount: float) -> str:
    """Mix of two colours: amount 0 gives color_a, 1 gives color_b."""
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def readable_on(color: str, background: str, minimum: float = MARK_CONTRAST) -> str:
    """``color``, moved towards black or white until it has ``minimum`` contrast on ``background``."""
    towards = "#ffffff" if is_dark(background) else "#000000"
    for step in range(11):
        candidate = blend(color, towards, step / 10)
        if contrast(candidate, background) >= minimum:
            return candidate
    return towards


# Machado, Oliveira & Fernandes (2009) simulation of colour blindness, severity 1 (linear RGB)
_COLOR_BLIND = {
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
}


def _oklab(r: float, g: float, b: float) -> tuple:
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def color_difference(color_a: str, color_b: str, vision: str | None = None) -> float:
    """Distance of two colours in OKLab x 100 (about 2 = just visible, 8 = safely different).

    vision = 'protan' or 'deutan': as seen with that kind of red-green colour blindness.
    """
    def seen(color: str) -> tuple:
        rgb = _linear_rgb(color)
        if vision:
            rgb = tuple(min(1.0, max(0.0, sum(k * c for k, c in zip(row, rgb)))) for row in _COLOR_BLIND[vision])
        return _oklab(*rgb)

    return 100 * math.dist(seen(color_a), seen(color_b))


def colorblind_difference(color_a: str, color_b: str) -> float:
    """The smaller of the protan and deutan differences."""
    return min(color_difference(color_a, color_b, kind) for kind in _COLOR_BLIND)


def lightness(color: str) -> float:
    """OKLab lightness, 0 to 1."""
    return _oklab(*_linear_rgb(color))[0]


# ===========================================================================
# Theme
# ===========================================================================
@dataclass
class Theme:
    """Colours and shapes of the program. Colours are '#rrggbb'. The defaults are those of Classic."""

    name: str = "Classic"
    description: str = ""
    # False: windows, buttons and tabs keep the standard look (only plots and feedback are coloured)
    styled: bool = False
    # --- interface ---
    window: str = "#efefef"
    surface: str = "#ffffff"            # entry fields, lists, tables
    text: str = "#000000"
    header: str = "#efefef"             # menu bar and toolbar
    header_text: str = "#000000"
    accent: str = "#308cc6"             # selected tab, selection, progress
    accent_text: str = "#ffffff"
    button: str = "#efefef"
    button_text: str = "#000000"
    go: str = "#2e7d32"                 # start buttons
    go_text: str = "#ffffff"
    stop: str = "#c62828"               # stop / recording in progress
    stop_text: str = "#ffffff"
    warning: str = "#c62828"            # channels above the noise threshold
    corner_radius: int = 3              # of buttons and tabs, in pixels
    # --- plots ---
    plot_background: str = "#ffffff"
    plot_foreground: str = "#303030"    # axes and text
    traces: list = field(default_factory=lambda: list(TRACES_CLASSIC))
    highlight: list = field(default_factory=lambda: [UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE,
                                                     UCL_HERITAGE_BLUE, UCL_MID_PURPLE])
    highlight_banner: str = UCL_BRIGHT_PURPLE      # title of the newest stimulus, rest-check banner
    highlight_banner_text: str = UCL_WHITE
    noise_scale: list = field(default_factory=lambda: [UCL_PALE_PURPLE, UCL_LIGHT_PURPLE, UCL_MID_PURPLE,
                                                       UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE])
    # --- subject feedback ---
    feedback_background: str = "#3c3f41"   # dark grey, not black: less tiring in long sessions
    feedback_axis: str = "#b0b0b0"
    feedback_target: str = "#f5c242"
    feedback_force: str = "#4fc3f7"
    feedback_cursor: str = "#ffffff"
    cursor_symbol: str = "o"            # one of CURSOR_SYMBOLS
    cursor_scale: float = 1.0           # size of the cursor, 1 = as in version 1.0.0
    feedback_line_scale: float = 1.0    # thickness of the target and force lines

    # -- colours worked out from the ones above ------------------------------------
    @property
    def muted_text(self) -> str:
        """Hints and secondary text."""
        return blend(self.text, self.window, 0.3)

    @property
    def disabled_text(self) -> str:
        return blend(self.text, self.window, 0.6)

    @property
    def border(self) -> str:
        return blend(self.window, self.text, 0.28)

    @property
    def is_dark(self) -> bool:
        return is_dark(self.window)

    @property
    def no_data(self) -> str:
        """Noise map cell without a value."""
        return blend(self.plot_background, self.plot_foreground, 0.1)

    @property
    def target_on_plot(self) -> str:
        """The feedback target colour, made visible on the plot background (trajectory preview)."""
        return readable_on(self.feedback_target, self.plot_background)

    # -- conversion ---------------------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Theme":
        """Theme from a dictionary read from a file.

        Unknown entries are ignored and missing ones take the Classic value, so files
        written by other versions can be read. A wrong value raises ValueError naming it.
        """
        if not isinstance(data, dict):
            raise ValueError("a theme must be a dictionary of settings")
        theme = cls()
        for item in fields(cls):
            if item.name not in data:
                continue
            value, default = data[item.name], getattr(theme, item.name)
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, list):
                if not isinstance(value, list) or not value or not all(is_color(c) for c in value):
                    raise ValueError(f"'{item.name}' must be a list of colours like \"#993bff\"")
                value = [c.lower() for c in value[:12]]
            elif isinstance(default, (int, float)):
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"'{item.name}' must be a number")
                low, high = _NUMBER_LIMITS[item.name]
                value = type(default)(min(high, max(low, value)))
            elif item.name in ("name", "description"):
                value = str(value).strip()[:200]
            elif item.name == "cursor_symbol":
                if value not in CURSOR_SYMBOLS:
                    raise ValueError(f"'cursor_symbol' must be one of {', '.join(CURSOR_SYMBOLS)}")
            else:
                if not is_color(value):
                    raise ValueError(f"'{item.name}' must be a colour like \"#993bff\", not {value!r}")
                value = value.lower()
            setattr(theme, item.name, value)
        if not theme.name:
            raise ValueError("the theme has no name")
        return theme

    def copy(self, **changes) -> "Theme":
        duplicate = replace(self, **changes)
        for name in LIST_FIELD_NAMES:
            if name not in changes:
                setattr(duplicate, name, list(getattr(self, name)))
        return duplicate

    # -- checks ---------------------------------------------------------------------------
    def problems(self) -> list:
        """Sentences about colours that are hard to read or to tell apart (empty list: none)."""
        found = []
        text_pairs = [("text", "window", "Text on the window background"),
                      ("text", "surface", "Text in entry fields"),
                      ("plot_foreground", "plot_background", "Axis text on the plot background"),
                      ("warning", "plot_background", "Above-threshold values on the plot background"),
                      ("highlight_banner_text", "highlight_banner", "Text on the newest-stimulus banner"),
                      ("go_text", "go", "Text on the start buttons"),
                      ("stop_text", "stop", "Text on the stop button")]
        if self.styled:
            text_pairs += [("header_text", "header", "Menu and toolbar text"),
                           ("accent_text", "accent", "Text on the selected tab"),
                           ("button_text", "button", "Button text")]
        for front, back, what in text_pairs:
            ratio = contrast(getattr(self, front), getattr(self, back))
            if ratio < TEXT_CONTRAST:
                found.append(f"{what}: contrast {ratio:.1f}:1 ({TEXT_CONTRAST:g}:1 is needed to read it easily).")
        for front, what in (("feedback_axis", "axes"), ("feedback_target", "target"),
                            ("feedback_force", "force"), ("feedback_cursor", "cursor")):
            ratio = contrast(getattr(self, front), self.feedback_background)
            if ratio < MARK_CONTRAST:
                found.append(f"Subject feedback, {what}: faint on its background (contrast {ratio:.1f}:1).")
        if colorblind_difference(self.feedback_target, self.feedback_force) < LOOK_ALIKE:
            found.append("Subject feedback: target and force look alike with red-green colour blindness.")
        faint = [str(i + 1) for i, c in enumerate(self.traces) if contrast(c, self.plot_background) < MARK_CONTRAST]
        if faint:
            found.append(f"Trace colour{'s' if len(faint) > 1 else ''} {', '.join(faint)}: faint on the plot "
                         f"background (contrast below {MARK_CONTRAST:g}:1).")
        alike = [f"{i + 1} and {i + 2}" for i in range(len(self.traces) - 1)
                 if colorblind_difference(self.traces[i], self.traces[i + 1]) < LOOK_ALIKE]
        if alike:
            found.append(f"Trace colours {', '.join(alike)}: look alike with red-green colour blindness.")
        steps = [lightness(c) for c in self.noise_scale]
        differences = [b - a for a, b in zip(steps, steps[1:])]
        if differences and not (all(d < 0 for d in differences) or all(d > 0 for d in differences)):
            found.append("Noise map: the colours should get steadily darker (or steadily lighter) from low to high.")
        return found


LIST_FIELD_NAMES = ("traces", "highlight", "noise_scale")
_NUMBER_LIMITS = {"corner_radius": (0, 16), "cursor_scale": (0.5, 4.0), "feedback_line_scale": (0.5, 2.0)}

# What the Appearance window shows: (group, ((field, label), ...))
COLOR_GROUPS = (
    ("Interface", (("window", "Window background"), ("surface", "Entry fields and lists"), ("text", "Text"),
                   ("header", "Menu and toolbar"), ("header_text", "Menu and toolbar text"),
                   ("accent", "Selected tab and selection"), ("accent_text", "Text on the selected tab"),
                   ("button", "Buttons"), ("button_text", "Button text"),
                   ("go", "Start buttons"), ("go_text", "Start button text"),
                   ("stop", "Stop / recording button"), ("stop_text", "Stop button text"),
                   ("warning", "Above the noise threshold"))),
    ("Plots", (("plot_background", "Plot background"), ("plot_foreground", "Axes and text"),
               ("highlight_banner", "Newest stimulus banner"), ("highlight_banner_text", "Banner text"))),
    ("Subject feedback", (("feedback_background", "Background"), ("feedback_axis", "Axes and text"),
                          ("feedback_target", "Target"), ("feedback_force", "Force"),
                          ("feedback_cursor", "Cursor"))),
)
LIST_LABELS = {"traces": "Traces (probe or channel 1, 2, 3...)",
               "highlight": "Newest stimulus (channel 1, 2...)",
               "noise_scale": "Noise map, from low to high"}
# Interface colours that only take effect in a styled theme (not in Classic)
STYLED_ONLY = ("window", "surface", "text", "header", "header_text", "accent", "accent_text",
               "button", "button_text")


# ===========================================================================
# Built-in themes
# ===========================================================================
def _ucl(name: str, description: str, **colors) -> Theme:
    """UCL themes share the dark purple subject feedback: mid purple target, heritage blue force."""
    base = dict(
        styled=True, text=UCL_DARK_PURPLE, header=UCL_DARK_PURPLE, header_text=UCL_WHITE,
        accent=UCL_BRIGHT_PURPLE, accent_text=UCL_WHITE, button_text=UCL_DARK_PURPLE, corner_radius=4,
        plot_background="#ffffff", plot_foreground=UCL_DARK_PURPLE, traces=list(TRACES_ON_LIGHT),
        highlight=[UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE, UCL_MID_PURPLE],
        highlight_banner=UCL_BRIGHT_PURPLE, highlight_banner_text=UCL_WHITE,
        noise_scale=[UCL_PALE_PURPLE, UCL_LIGHT_PURPLE, UCL_MID_PURPLE, UCL_BRIGHT_PURPLE, UCL_DARK_PURPLE],
        feedback_background=UCL_DARK_PURPLE, feedback_axis="#c9b3e6", feedback_target=UCL_MID_PURPLE,
        feedback_force=UCL_HERITAGE_BLUE, feedback_cursor=UCL_WHITE)
    base.update(colors)
    return Theme(name=name, description=description, **base)


BUILT_IN = {theme.name: theme for theme in (
    _ucl("UCL",
         "White layout with the UCL purples: dark purple text and header, bright purple for what is selected.",
         window=UCL_WHITE, surface="#ffffff", button=UCL_PALE_PURPLE),
    _ucl("UCL pale purple",
         "The UCL purples on a pale purple background.",
         window=UCL_PALE_PURPLE, surface=UCL_WHITE, button=UCL_LIGHT_PURPLE),
    _ucl("UCL dark purple",
         "Dark purple layout for a dim room: white text, mid purple for what is selected, heritage blue highlights.",
         window=UCL_DARK_PURPLE, surface="#2a1342", text=UCL_WHITE, header="#24103a", header_text=UCL_WHITE,
         accent=UCL_MID_PURPLE, accent_text=UCL_DARK_PURPLE, button="#4d2e75", button_text=UCL_WHITE,
         warning="#ff8a80", plot_background="#2a1342", plot_foreground=UCL_WHITE, traces=list(TRACES_ON_DARK),
         highlight=[UCL_HERITAGE_BLUE, UCL_WHITE, UCL_MID_PURPLE],
         highlight_banner=UCL_HERITAGE_BLUE, highlight_banner_text=UCL_DARK_PURPLE,
         noise_scale=["#45276a", "#6a3fa6", UCL_BRIGHT_PURPLE, UCL_MID_PURPLE, UCL_LIGHT_PURPLE, UCL_PALE_PURPLE]),
    Theme(name="Paediatric",
          description="Bright and friendly, with rounder buttons. On the subject's screen a star follows "
                      "a yellow path across a night sky.",
          styled=True, window="#fff9ec", surface="#ffffff", text="#1d2b4f", header="#1565c0", header_text="#ffffff",
          accent="#ffc83d", accent_text="#1d2b4f", button="#d9efff", button_text="#1d2b4f", corner_radius=10,
          plot_background="#ffffff", plot_foreground="#1d2b4f", traces=list(TRACES_ON_LIGHT),
          highlight=["#d6336c", "#1d2b4f", "#e8590c"], highlight_banner="#d6336c", highlight_banner_text="#ffffff",
          noise_scale=["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"],
          feedback_background="#14224a", feedback_axis="#9db4e0", feedback_target="#ffd23f",
          feedback_force="#5ce1ff", feedback_cursor="#ff8fc7", cursor_symbol="star", cursor_scale=2.2,
          feedback_line_scale=1.3),
    Theme(name="Classic",
          description="The original look (version 1.0.0): standard grey windows, dark grey subject feedback."),
)}
DEFAULT_THEME = "UCL"


# ===========================================================================
# Settings file
# ===========================================================================
TEXT_SCALES = (0.85, 1.0, 1.15, 1.3, 1.5)
SETTINGS_FILE = "appearance.json"
THEME_FILE_KIND = "Novecento+ GUI theme"


def settings_folder() -> Path:
    """Folder of the per-user settings (not created here)."""
    chosen = os.environ.get("NOVECENTO_GUI_SETTINGS_DIR")
    if chosen:
        return Path(chosen)
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "NovecentoGUI"
    return Path.home() / ".config" / "NovecentoGUI"


@dataclass
class AppearanceSettings:
    """The user's choice: theme, text size, own themes.

    ``path`` is the file they are kept in; None keeps them in memory only (tests,
    and MainWindow when it is not started from main.py).
    """

    theme: str = DEFAULT_THEME
    text_scale: float = 1.0             # applied when the program starts
    font_family: str = ""               # "" = the system font; applied when the program starts
    custom_themes: dict = field(default_factory=dict)      # name -> Theme
    path: Path | None = None
    problem: str = ""                   # why the file could not be read (shown once to the user)

    def themes(self) -> dict:
        """Every theme by name: built-in first, then the user's own."""
        return {**BUILT_IN, **self.custom_themes}

    def active(self) -> Theme:
        return self.themes().get(self.theme, BUILT_IN[DEFAULT_THEME])

    def is_built_in(self, name: str) -> bool:
        return name in BUILT_IN

    def free_name(self, wanted: str) -> str:
        """``wanted``, or ``wanted 2``, ``wanted 3``... if a theme already has that name."""
        taken, name, number = self.themes(), wanted, 1
        while name in taken:
            number += 1
            name = f"{wanted} {number}"
        return name

    def add_custom(self, theme: Theme) -> Theme:
        """Keep ``theme`` as one of the user's own (never under the name of a built-in theme)."""
        if not theme.name or theme.name in BUILT_IN:
            theme = theme.copy(name=self.free_name(theme.name or "My theme"))
        self.custom_themes[theme.name] = theme
        return theme

    def remove_custom(self, name: str) -> None:
        self.custom_themes.pop(name, None)
        if self.theme == name:
            self.theme = DEFAULT_THEME

    def save(self) -> None:
        """Write the file (nothing happens when the settings are kept in memory only)."""
        if self.path is None:
            return
        data = {"theme": self.theme, "text_scale": self.text_scale, "font_family": self.font_family,
                "custom_themes": [t.to_dict() for t in self.custom_themes.values()]}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.path)


def load_settings(path: Path | None = None) -> AppearanceSettings:
    """Read the settings file. Never fails: without a readable file the defaults are used
    (and ``problem`` says why, when the file exists but cannot be understood)."""
    path = Path(path) if path is not None else settings_folder() / SETTINGS_FILE
    settings = AppearanceSettings(path=path)
    if not path.exists():
        return settings
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a settings file")
        for entry in data.get("custom_themes", []):
            try:
                theme = Theme.from_dict(entry)
            except ValueError as error:
                settings.problem = f"One of your themes was skipped: {error}"
                continue
            if theme.name not in BUILT_IN:
                settings.custom_themes[theme.name] = theme
        scale = data.get("text_scale", 1.0)
        if isinstance(scale, (int, float)) and not isinstance(scale, bool) and math.isfinite(scale):
            settings.text_scale = float(min(2.0, max(0.7, scale)))
        if isinstance(data.get("font_family"), str):
            settings.font_family = data["font_family"][:100]
        if data.get("theme") in settings.themes():
            settings.theme = data["theme"]
    except (OSError, ValueError) as error:
        settings.problem = f"The appearance settings could not be read ({error}); the default theme is used."
    return settings


def export_theme(theme: Theme, path) -> None:
    """Save one theme to a .json file that import_theme reads on any computer."""
    data = {"kind": THEME_FILE_KIND, **theme.to_dict()}
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def import_theme(path) -> Theme:
    """Read a theme file. Raises ValueError with a sentence for the user when it is not one."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"The file could not be read: {error}") from error
    if not isinstance(data, dict) or data.get("kind") != THEME_FILE_KIND:
        raise ValueError("This is not a theme file of the Novecento+ GUI.")
    return Theme.from_dict(data)
