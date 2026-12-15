"""
appearance_dialog.py
====================

The Appearance window (View > Appearance...): choose a theme, change its colours
and shapes, keep your own themes, and pass them to other computers as files.

Every change is applied at once to the whole program and written to the user's
settings file (gui/themes.AppearanceSettings), so there is no OK / Cancel: the
window can stay open beside the main window while the tabs are looked at.

Built-in themes are never changed. The first change made while a built-in theme
is chosen makes a copy called "My <theme>", which becomes the chosen theme.

Text size and font are the exception: they are only read when the program starts,
because the windows size their panels from the text when they are built.

AppearanceDialog   the window; created and shown by gui/main_window.MainWindow
ColorButton        a button that shows a colour and opens the colour chooser

For tests and scripts every action has a method without questions to the user:
select_theme, set_color, set_list_color, set_option, copy_theme, rename_theme,
delete_theme, import_theme_file, export_theme_file.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from . import style, themes

SWATCH_PX = 16


class ColorButton(QtWidgets.QPushButton):
    """Button showing a colour (and its code); a click opens the colour chooser."""

    color_changed = QtCore.pyqtSignal(str)

    def __init__(self, title: str, show_code: bool = True, parent=None):
        super().__init__(parent)
        self._title, self._show_code, self._color = title, show_code, "#000000"
        self.setToolTip(title)
        self.setIconSize(QtCore.QSize(SWATCH_PX, SWATCH_PX))
        if not show_code:
            style.set_role(self, "compact")
        self.clicked.connect(self._choose)
        self.set_color(self._color)

    def color(self) -> str:
        return self._color

    def set_color(self, color: str, announce: bool = False) -> None:
        """Show ``color`` ('#rrggbb'); with announce=True also emit color_changed."""
        self._color = color.lower()
        pixmap = QtGui.QPixmap(SWATCH_PX, SWATCH_PX)
        pixmap.fill(QtGui.QColor(self._color))
        painter = QtGui.QPainter(pixmap)
        painter.setPen(QtGui.QColor("#808080"))
        painter.drawRect(0, 0, SWATCH_PX - 1, SWATCH_PX - 1)
        painter.end()
        self.setIcon(QtGui.QIcon(pixmap))
        if self._show_code:
            self.setText(self._color)
        else:
            self.setToolTip(f"{self._title}: {self._color}")
        if announce:
            self.color_changed.emit(self._color)

    def _choose(self) -> None:
        chosen = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._color), self, self._title)
        if chosen.isValid():
            self.set_color(chosen.name(), announce=True)


class AppearanceDialog(QtWidgets.QDialog):
    """Theme chooser and editor. ``themes_changed`` is emitted when the list of themes changes."""

    themes_changed = QtCore.pyqtSignal()

    def __init__(self, settings: themes.AppearanceSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._filling = False               # True while the widgets are being filled from a theme
        self._color_buttons: dict = {}      # field -> ColorButton
        self._list_buttons: dict = {}       # field -> [ColorButton, ...]
        self._list_rows: dict = {}          # field -> layout holding those buttons
        self.setWindowTitle("Appearance")
        self.setWindowFlag(QtCore.Qt.WindowContextHelpButtonHint, False)
        self._build_ui()
        self._fill_theme_list()
        self._show_theme()
        self.resize(self.sizeHint().width() + 30, 760)

    # =======================================================================
    # UI
    # =======================================================================
    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(style.make_bold_label("Theme:"))
        self.combo_theme = QtWidgets.QComboBox()
        self.combo_theme.setMinimumContentsLength(22)
        self.combo_theme.activated.connect(lambda _i: self.select_theme(self.combo_theme.currentData()))
        top.addWidget(self.combo_theme, 1)
        self.button_copy = QtWidgets.QPushButton("Copy as my theme")
        self.button_rename = QtWidgets.QPushButton("Rename...")
        self.button_delete = QtWidgets.QPushButton("Delete")
        self.button_import = QtWidgets.QPushButton("Import...")
        self.button_export = QtWidgets.QPushButton("Export...")
        self.button_copy.setToolTip("Make a copy of this theme that you can change")
        self.button_import.setToolTip("Add a theme from a file made with Export on another computer")
        self.button_export.setToolTip("Save this theme to a file, to use it on another computer")
        self.button_copy.clicked.connect(lambda: self.copy_theme())
        self.button_rename.clicked.connect(self._ask_rename)
        self.button_delete.clicked.connect(self._ask_delete)
        self.button_import.clicked.connect(self._ask_import)
        self.button_export.clicked.connect(self._ask_export)
        for button in (self.button_copy, self.button_rename, self.button_delete, self.button_import,
                       self.button_export):
            top.addWidget(button)
        layout.addLayout(top)

        self.label_description = QtWidgets.QLabel("")
        self.label_description.setWordWrap(True)
        layout.addWidget(self.label_description)
        self.label_note = QtWidgets.QLabel("")
        self.label_note.setWordWrap(True)
        style.set_role(self.label_note, "muted")
        layout.addWidget(self.label_note)

        content = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(content)
        for group_name, entries in themes.COLOR_GROUPS:
            column.addWidget(self._build_group(group_name, entries))
        column.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(content.sizeHint().width() + scroll.verticalScrollBar().sizeHint().width() + 8)
        layout.addWidget(scroll, 1)

        self.label_problems = QtWidgets.QLabel("")
        self.label_problems.setTextFormat(QtCore.Qt.RichText)
        self.label_problems.setWordWrap(True)
        layout.addWidget(self.label_problems)

        text_group = QtWidgets.QGroupBox("Text of the whole program")
        text_row = QtWidgets.QHBoxLayout(text_group)
        self.combo_text_scale = QtWidgets.QComboBox()
        for scale in themes.TEXT_SCALES:
            self.combo_text_scale.addItem(f"{round(100 * scale)} %", scale)
        self.combo_font = QtWidgets.QComboBox()
        self.combo_font.addItem("System font", "")
        for family in QtGui.QFontDatabase().families():
            self.combo_font.addItem(family, family)
        self.combo_font.setMaximumWidth(260)
        self.label_restart = QtWidgets.QLabel("")
        style.set_role(self.label_restart, "muted")
        text_row.addWidget(QtWidgets.QLabel("Size:"))
        text_row.addWidget(self.combo_text_scale)
        text_row.addSpacing(12)
        text_row.addWidget(QtWidgets.QLabel("Font:"))
        text_row.addWidget(self.combo_font)
        text_row.addSpacing(12)
        text_row.addWidget(self.label_restart, 1)
        self.combo_text_scale.setCurrentIndex(max(0, self.combo_text_scale.findData(self.settings.text_scale)))
        self.combo_font.setCurrentIndex(max(0, self.combo_font.findData(self.settings.font_family)))
        self._started_with = (self.settings.text_scale, self.settings.font_family)
        self.combo_text_scale.activated.connect(self._on_text_changed)
        self.combo_font.activated.connect(self._on_text_changed)
        layout.addWidget(text_group)
        self._show_restart_note()

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        close.rejected.connect(self.close)
        layout.addWidget(close)

    def _build_group(self, group_name: str, entries: tuple) -> QtWidgets.QGroupBox:
        """One box of colour buttons (two per row), plus the lists and options of that group."""
        group = QtWidgets.QGroupBox(group_name)
        grid = QtWidgets.QGridLayout(group)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        for i, (field, label) in enumerate(entries):
            button = ColorButton(label)
            button.color_changed.connect(lambda value, f=field: self.set_color(f, value))
            self._color_buttons[field] = button
            grid.addWidget(QtWidgets.QLabel(label + ":"), i // 2, 2 * (i % 2))
            grid.addWidget(button, i // 2, 2 * (i % 2) + 1)
        row = (len(entries) + 1) // 2
        if group_name == "Interface":
            self.check_styled = QtWidgets.QCheckBox("Colour the windows, buttons and tabs")
            self.check_styled.setToolTip("Unticked: windows, buttons and tabs keep the standard grey look;\n"
                                         "only the plots, the start / stop buttons and the subject feedback\n"
                                         "use the colours of the theme.")
            self.check_styled.toggled.connect(lambda on: self.set_option("styled", bool(on)))
            self.spin_radius = QtWidgets.QSpinBox()
            self.spin_radius.setRange(*themes._NUMBER_LIMITS["corner_radius"])
            self.spin_radius.setSuffix(" px")
            self.spin_radius.setKeyboardTracking(False)
            self.spin_radius.valueChanged.connect(lambda value: self.set_option("corner_radius", int(value)))
            grid.addWidget(self.check_styled, row, 0, 1, 2)
            grid.addWidget(QtWidgets.QLabel("Rounded corners:"), row, 2)
            grid.addWidget(self.spin_radius, row, 3)
        elif group_name == "Plots":
            for field in themes.LIST_FIELD_NAMES:
                holder = QtWidgets.QHBoxLayout()
                holder.setSpacing(3)
                self._list_rows[field] = holder
                self._list_buttons[field] = []
                grid.addWidget(QtWidgets.QLabel(themes.LIST_LABELS[field] + ":"), row, 0, 1, 2)
                grid.addLayout(holder, row, 2, 1, 2)
                row += 1
        elif group_name == "Subject feedback":
            self.combo_cursor = QtWidgets.QComboBox()
            for symbol, name in themes.CURSOR_SYMBOLS.items():
                self.combo_cursor.addItem(name, symbol)
            self.combo_cursor.activated.connect(
                lambda _i: self.set_option("cursor_symbol", self.combo_cursor.currentData()))
            self.spin_cursor = style.make_spinbox(1.0, *themes._NUMBER_LIMITS["cursor_scale"], 0.1, 1, "x")
            self.spin_line = style.make_spinbox(1.0, *themes._NUMBER_LIMITS["feedback_line_scale"], 0.1, 1, "x")
            self.spin_cursor.valueChanged.connect(lambda value: self.set_option("cursor_scale", float(value)))
            self.spin_line.valueChanged.connect(lambda value: self.set_option("feedback_line_scale", float(value)))
            grid.addWidget(QtWidgets.QLabel("Cursor shape:"), row, 0)
            grid.addWidget(self.combo_cursor, row, 1)
            grid.addWidget(QtWidgets.QLabel("Cursor size:"), row, 2)
            grid.addWidget(self.spin_cursor, row, 3)
            grid.addWidget(QtWidgets.QLabel("Line thickness:"), row + 1, 0)
            grid.addWidget(self.spin_line, row + 1, 1)
        return group

    # =======================================================================
    # Showing the chosen theme
    # =======================================================================
    def _fill_theme_list(self) -> None:
        self._filling = True
        self.combo_theme.clear()
        for name in themes.BUILT_IN:
            self.combo_theme.addItem(name, name)
        if self.settings.custom_themes:
            self.combo_theme.insertSeparator(self.combo_theme.count())
            for name in self.settings.custom_themes:
                self.combo_theme.addItem(name, name)
        self.combo_theme.setCurrentIndex(max(0, self.combo_theme.findData(self.settings.active().name)))
        self._filling = False

    def _show_theme(self) -> None:
        """Fill every widget from the chosen theme (nothing is applied or saved here)."""
        theme = self.settings.active()
        built_in = self.settings.is_built_in(theme.name)
        self._filling = True
        self.combo_theme.setCurrentIndex(max(0, self.combo_theme.findData(theme.name)))
        self.label_description.setText(theme.description)
        self.label_description.setVisible(bool(theme.description))
        self.label_note.setText(f"Built-in theme. If you change a colour here, a copy called "
                                f"\"My {theme.name}\" is made and used; the built-in theme stays as it is."
                                if built_in else "One of your own themes: every change is kept at once.")
        self.button_rename.setEnabled(not built_in)
        self.button_delete.setEnabled(not built_in)
        for field, button in self._color_buttons.items():
            button.set_color(getattr(theme, field))
            button.setEnabled(theme.styled or field not in themes.STYLED_ONLY)
        for field in themes.LIST_FIELD_NAMES:
            self._show_list(field, getattr(theme, field))
        for widget, value in ((self.spin_radius, theme.corner_radius), (self.spin_cursor, theme.cursor_scale),
                              (self.spin_line, theme.feedback_line_scale)):
            if widget.value() != value:
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        self.spin_radius.setEnabled(theme.styled)
        self.check_styled.blockSignals(True)
        self.check_styled.setChecked(theme.styled)
        self.check_styled.blockSignals(False)
        self.combo_cursor.setCurrentIndex(max(0, self.combo_cursor.findData(theme.cursor_symbol)))
        self._filling = False
        self._show_problems()

    def _show_list(self, field: str, colors: list) -> None:
        """One small colour button per entry of a list (traces, newest stimulus, noise map)."""
        buttons, holder = self._list_buttons[field], self._list_rows[field]
        while len(buttons) > len(colors):
            button = buttons.pop()
            holder.removeWidget(button)
            button.deleteLater()
        while len(buttons) < len(colors):
            index = len(buttons)
            button = ColorButton(f"{themes.LIST_LABELS[field].split(' (')[0].split(',')[0]} {index + 1}",
                                 show_code=False)
            button.setFixedWidth(SWATCH_PX + 14)
            button.color_changed.connect(lambda value, f=field, i=index: self.set_list_color(f, i, value))
            holder.insertWidget(index, button)
            buttons.append(button)
        if holder.count() == len(buttons):
            holder.addStretch(1)
        for button, color in zip(buttons, colors):
            button.set_color(color)

    def _show_problems(self) -> None:
        problems = self.settings.active().problems()
        if problems:
            self.label_problems.setText("<b>Worth checking</b><br>" + "<br>".join(f"\u26a0 {p}" for p in problems))
        else:
            self.label_problems.setText("\u2713 Text is readable on its background and the lines can be told "
                                        "apart, also with red-green colour blindness.")

    def _show_restart_note(self) -> None:
        changed = (self.settings.text_scale, self.settings.font_family) != self._started_with
        self.label_restart.setText("Used from the next start of the program." if changed
                                   else "Read when the program starts.")

    def sync(self) -> None:
        """Show the settings again after they were changed elsewhere (View > Theme menu)."""
        self._fill_theme_list()
        self._show_theme()

    # =======================================================================
    # Actions (each one applies and saves at once)
    # =======================================================================
    def _commit(self) -> None:
        """Save the settings and apply the chosen theme to the whole program."""
        self.settings.save()
        style.apply_theme(self.settings.active())
        self._show_problems()

    def select_theme(self, name: str) -> None:
        if self._filling or name not in self.settings.themes():
            return
        self.settings.theme = name
        self._commit()
        self._show_theme()
        self.themes_changed.emit()

    def _editable_theme(self) -> themes.Theme:
        """The chosen theme if it is the user's own, otherwise a new copy of it, now chosen."""
        theme = self.settings.active()
        if not self.settings.is_built_in(theme.name):
            return theme
        return self.copy_theme(announce=False)

    def copy_theme(self, name: str | None = None, announce: bool = True) -> themes.Theme:
        """Make a copy of the chosen theme, called ``name`` (default "My <theme>"), and choose it."""
        source = self.settings.active()
        wanted = (name or "").strip() or f"My {source.name}"
        copy = self.settings.add_custom(source.copy(name=self.settings.free_name(wanted),
                                                    description=f"Based on {source.name}."))
        self.settings.theme = copy.name
        self._fill_theme_list()
        if announce:
            self._commit()
            self._show_theme()
        self.themes_changed.emit()
        return copy

    def _changed(self) -> None:
        """After a change of the chosen theme: save, apply, and show it (a copy may have been made)."""
        self._commit()
        self._show_theme()

    def set_color(self, field: str, value: str) -> None:
        """Change one colour of the chosen theme, e.g. set_color('feedback_target', '#ffd23f')."""
        if self._filling or not themes.is_color(value):
            return
        setattr(self._editable_theme(), field, value.lower())
        self._changed()

    def set_list_color(self, field: str, index: int, value: str) -> None:
        """Change colour number ``index`` (from 0) of 'traces', 'highlight' or 'noise_scale'."""
        if self._filling or not themes.is_color(value):
            return
        self._editable_theme()
        getattr(self.settings.active(), field)[index] = value.lower()
        self._changed()

    def set_option(self, field: str, value) -> None:
        """Change styled, corner_radius, cursor_symbol, cursor_scale or feedback_line_scale."""
        if self._filling or getattr(self.settings.active(), field) == value:
            return
        setattr(self._editable_theme(), field, value)
        self._changed()

    def rename_theme(self, new_name: str) -> bool:
        """Rename the chosen theme (one of the user's own). False if the name cannot be used."""
        theme, new_name = self.settings.active(), new_name.strip()
        if self.settings.is_built_in(theme.name) or not new_name or new_name in self.settings.themes():
            return False
        # keep the order of the user's themes
        self.settings.custom_themes = {(new_name if key == theme.name else key): value
                                       for key, value in self.settings.custom_themes.items()}
        theme.name = new_name
        self.settings.theme = new_name
        self.settings.save()
        style.current_theme = theme
        self._fill_theme_list()
        self._show_theme()
        self.themes_changed.emit()
        return True

    def delete_theme(self) -> None:
        """Delete the chosen theme (one of the user's own) and go back to the default theme."""
        name = self.settings.active().name
        if self.settings.is_built_in(name):
            return
        self.settings.remove_custom(name)
        self._fill_theme_list()
        self._commit()
        self._show_theme()
        self.themes_changed.emit()

    def import_theme_file(self, path: str) -> themes.Theme:
        """Add the theme of a file to the user's own and choose it. Raises ValueError if it is not one."""
        theme = themes.import_theme(path)
        theme = self.settings.add_custom(theme.copy(name=self.settings.free_name(theme.name)))
        self.settings.theme = theme.name
        self._fill_theme_list()
        self._commit()
        self._show_theme()
        self.themes_changed.emit()
        return theme

    def export_theme_file(self, path: str) -> None:
        themes.export_theme(self.settings.active(), path)

    def _on_text_changed(self, _index: int) -> None:
        self.settings.text_scale = float(self.combo_text_scale.currentData())
        self.settings.font_family = self.combo_font.currentData()
        self.settings.save()
        self._show_restart_note()

    # -- the same actions, asking the user ----------------------------------------------
    def _ask_rename(self) -> None:
        current = self.settings.active().name
        name, accepted = QtWidgets.QInputDialog.getText(self, "Rename theme", "New name:", text=current)
        if accepted and name.strip() != current and not self.rename_theme(name):
            QtWidgets.QMessageBox.information(self, "Rename theme",
                                              "That name is empty or already used by another theme.")

    def _ask_delete(self) -> None:
        name = self.settings.active().name
        answer = QtWidgets.QMessageBox.question(self, "Delete theme",
                                                f"Delete your theme \"{name}\"? This cannot be undone.",
                                                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer == QtWidgets.QMessageBox.Yes:
            self.delete_theme()

    def _ask_import(self) -> None:
        path, _filter = QtWidgets.QFileDialog.getOpenFileName(self, "Import theme", "", "Theme files (*.json)")
        if not path:
            return
        try:
            self.import_theme_file(path)
        except ValueError as error:
            QtWidgets.QMessageBox.warning(self, "Import theme", str(error))

    def _ask_export(self) -> None:
        name = self.settings.active().name
        path, _filter = QtWidgets.QFileDialog.getSaveFileName(self, "Export theme", f"{name}.json",
                                                              "Theme files (*.json)")
        if not path:
            return
        try:
            self.export_theme_file(path)
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Export theme", f"The file could not be written: {error}")
