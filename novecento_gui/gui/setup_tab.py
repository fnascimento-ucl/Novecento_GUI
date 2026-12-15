"""
setup_tab.py  -  TAB 1: acquisition configuration
=================================================

Lets the user define everything needed before streaming:

* Device connection (IP / port, or simulator + optional replay file)
* Sampling frequency (common to all probes and AUX channels)
* Probes IN1-IN10: use it?, detected probe, electrode grid (interactive list),
  muscle label, gain, resolution, high-pass filter, detection mode
* Auxiliary channels (16): record?, label, scale (unit per Volt), unit
* Special roles: force channel, trigger source / threshold, analog output
* Optional extra data: quaternions, probe counters, device accessory channels
* Saved file layout: how the EMG is written (one 'Data' matrix or EMG_MATRICE1...,
  orientation, unit, cell or matrix, 'fsamp'), with presets
* Load / save the configuration as JSON

The tab only *edits* an AcquisitionConfig; it does not talk to the device.

Signals (connected in gui/main_window.py)
-----------------------------------------
connect_requested()              -> controller.connect_device(...)
apply_requested(AcquisitionConfig) -> controller.set_configuration(...)

Public methods called by main_window
------------------------------------
get_configuration(), set_configuration(cfg), set_detected_probes(types),
set_device_info(text), set_editable(bool)
"""

from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from ..config import device_constants as dc
from ..config.acquisition_config import (EMG_AS_DATA, EMG_PER_PROBE, EMG_UNITS_TO_MILLIVOLTS,
                                         SAVE_LAYOUT_PRESETS, AcquisitionConfig, SaveLayout,
                                         TRIGGER_SOURCE_AUX, TRIGGER_SOURCE_BNC, TRIGGER_SOURCE_NONE)
from ..config.grid_definitions import (GRID_CATALOGUE, NO_GRID_SELECTED,
                                       grid_map_as_text, grids_for_channel_count)
from . import style

# Column indices of the probe table
P_USE, P_INPUT, P_DETECTED, P_GRID, P_MUSCLE, P_GAIN, P_RES, P_HPF, P_MODE = range(9)
PROBE_HEADERS = ["Use", "Input", "Detected probe", "Electrode grid", "Muscle / label",
                 "Gain", "Resolution", "HPF", "Mode"]
# Column indices of the AUX table
A_USE, A_CHANNEL, A_LABEL, A_SCALE, A_UNIT = range(5)
AUX_HEADERS = ["Record", "Channel", "Label", "Scale (unit / V)", "Unit"]
CUSTOM_LAYOUT = "Custom"            # entry of the file layout presets when no preset matches


def _trigger_key(source: str, aux_index: int | None = None) -> str:
    """Combo-box key of a trigger source: 'none', 'bnc' or 'aux:3'.

    (Plain strings are used because Qt converts Python tuples stored as item
    data into lists, which breaks QComboBox.findData.)
    """
    return f"{TRIGGER_SOURCE_AUX}:{aux_index}" if source == TRIGGER_SOURCE_AUX else source


def _decode_trigger_key(key: str) -> tuple[str, int | None]:
    """Inverse of _trigger_key -> (source, aux_index or None)."""
    if key and key.startswith(TRIGGER_SOURCE_AUX + ":"):
        return TRIGGER_SOURCE_AUX, int(key.split(":")[1])
    return (key or TRIGGER_SOURCE_NONE), None


class SetupTab(QtWidgets.QWidget):
    """Tab 1 - configuration editor."""

    connect_requested = QtCore.pyqtSignal()
    apply_requested = QtCore.pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._detected_types = [0] * dc.N_INPUTS
        self._probe_widgets: list[dict] = []
        self._aux_widgets: list[dict] = []
        self._build_ui()
        self.set_configuration(AcquisitionConfig())

    # =======================================================================
    # UI construction
    # =======================================================================
    def _build_ui(self) -> None:
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)

        top_row = QtWidgets.QHBoxLayout()
        top_row.addWidget(self._build_connection_group(), 3)
        top_row.addWidget(self._build_acquisition_group(), 2)
        top_row.addWidget(self._build_save_layout_group(), 3)
        layout.addLayout(top_row)
        layout.addWidget(self._build_probe_group())

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addWidget(self._build_aux_group(), 3)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(self._build_roles_group())
        right.addWidget(self._build_analog_out_group())
        right.addStretch(1)
        bottom_row.addLayout(right, 2)
        layout.addLayout(bottom_row)
        layout.addLayout(self._build_buttons())

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _build_connection_group(self) -> QtWidgets.QGroupBox:
        """IP / port / simulator / replay file / connect button."""
        group = QtWidgets.QGroupBox("Device connection")
        form = QtWidgets.QFormLayout(group)
        self.edit_ip = QtWidgets.QLineEdit(dc.DEFAULT_DEVICE_IP)
        self.spin_port = QtWidgets.QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(dc.DEFAULT_DEVICE_PORT)
        self.check_simulate = QtWidgets.QCheckBox("Use simulated device (no hardware needed)")
        self.edit_replay = QtWidgets.QLineEdit()
        self.edit_replay.setPlaceholderText("optional: .mat file recorded with this program, to replay")
        browse = QtWidgets.QPushButton("...")
        browse.setFixedWidth(30)
        style.set_role(browse, "compact")
        browse.clicked.connect(self._browse_replay_file)
        replay_row = QtWidgets.QHBoxLayout()
        replay_row.addWidget(self.edit_replay)
        replay_row.addWidget(browse)
        self.button_connect = QtWidgets.QPushButton("Connect && detect probes")
        self.button_connect.clicked.connect(self.connect_requested)
        self.label_device_info = QtWidgets.QLabel("Not connected")
        self.label_device_info.setWordWrap(True)
        form.addRow("IP address:", self.edit_ip)
        form.addRow("TCP port:", self.spin_port)
        form.addRow(self.check_simulate)
        form.addRow("Replay file:", replay_row)
        form.addRow(self.button_connect)
        form.addRow("Device:", self.label_device_info)
        return group

    def _build_acquisition_group(self) -> QtWidgets.QGroupBox:
        """Sampling frequency and optional extra data."""
        group = QtWidgets.QGroupBox("Acquisition")
        form = QtWidgets.QFormLayout(group)
        self.combo_fs = QtWidgets.QComboBox()
        for fs in dc.SAMPLING_FREQUENCIES:
            self.combo_fs.addItem(f"{fs} Hz", fs)
        self.combo_fs.setToolTip("Used by all probes and by the 16 auxiliary channels.\n"
                                 "Typical: 2000 Hz for surface EMG.")
        self.check_quaternions = QtWidgets.QCheckBox("Save probe quaternions (IMU, samples x 4 per grid)")
        self.check_probe_counters = QtWidgets.QCheckBox("Save probe accessory channels (counters, 2 per grid)")
        self.check_device_acc = QtWidgets.QCheckBox("Save device accessory channels (counters / status bits)")
        for box in (self.check_quaternions, self.check_probe_counters, self.check_device_acc):
            box.setToolTip("Always transmitted by the device. If unchecked they are discarded "
                           "immediately after reception (not displayed and not saved).")
        form.addRow("Sampling frequency:", self.combo_fs)
        form.addRow(self.check_quaternions)
        form.addRow(self.check_probe_counters)
        form.addRow(self.check_device_acc)
        return group

    def _build_save_layout_group(self) -> QtWidgets.QGroupBox:
        """How the EMG is written to the file (AcquisitionConfig.save_layout)."""
        group = QtWidgets.QGroupBox("Saved file layout")
        group.setToolTip("How the EMG is written to the .mat / .pkl file. The recorded numbers are the\n"
                         "same in every layout; only the variable names, shape and unit change.\n"
                         "Used for the files saved after the next 'Start streaming'.")
        form = QtWidgets.QFormLayout(group)
        self.combo_layout_preset = QtWidgets.QComboBox()
        for name in SAVE_LAYOUT_PRESETS:
            self.combo_layout_preset.addItem(name)
        self.combo_layout_preset.addItem(CUSTOM_LAYOUT)
        self.combo_emg_variables = QtWidgets.QComboBox()
        self.combo_emg_variables.addItem("One matrix: Data (all probes side by side)", EMG_AS_DATA)
        self.combo_emg_variables.addItem("One per probe: EMG_MATRICE1, EMG_MATRICE2, ...", EMG_PER_PROBE)
        self.combo_emg_shape = QtWidgets.QComboBox()
        self.combo_emg_shape.addItem("samples x channels  (one column per channel)")
        self.combo_emg_shape.addItem("channels x samples  (one row per channel)")
        self.combo_emg_units = QtWidgets.QComboBox()
        for unit in EMG_UNITS_TO_MILLIVOLTS:
            self.combo_emg_units.addItem(unit)
        self.check_emg_cell = QtWidgets.QCheckBox("Each EMG_MATRICE as a 1x1 cell: EMG_MATRICE1{1}")
        self.check_emg_cell.setToolTip("Unticked: plain matrices, used directly as EMG_MATRICE1.\n"
                                       "Ticked: the matrix is inside a cell and is read with EMG_MATRICE1{1}.")
        self.check_fsamp = QtWidgets.QCheckBox("Also save the sampling frequency as fsamp")
        self.check_fsamp.setToolTip("SamplingFrequency is always saved; fsamp is the same number\n"
                                    "under the name used by the lab's Matlab scripts.")
        self.label_layout_preview = QtWidgets.QLabel()
        self.label_layout_preview.setWordWrap(True)
        self.label_layout_preview.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        style.set_role(self.label_layout_preview, "muted")
        self.combo_layout_preset.activated.connect(self._on_layout_preset_chosen)
        for combo in (self.combo_emg_variables, self.combo_emg_shape, self.combo_emg_units):
            combo.currentIndexChanged.connect(self._on_layout_option_changed)
        for box in (self.check_emg_cell, self.check_fsamp):
            box.toggled.connect(self._on_layout_option_changed)
        form.addRow("Preset:", self.combo_layout_preset)
        form.addRow("EMG saved as:", self.combo_emg_variables)
        form.addRow("Shape:", self.combo_emg_shape)
        form.addRow("Unit:", self.combo_emg_units)
        form.addRow(self.check_emg_cell)
        form.addRow(self.check_fsamp)
        form.addRow(self.label_layout_preview)
        return group

    # -- saved file layout ---------------------------------------------------
    def _read_save_layout(self) -> SaveLayout:
        """The layout currently shown in the widgets."""
        per_probe = self.combo_emg_variables.currentData() == EMG_PER_PROBE
        return SaveLayout(emg_variables=EMG_PER_PROBE if per_probe else EMG_AS_DATA,
                          channels_in_rows=self.combo_emg_shape.currentIndex() == 1,
                          emg_units=self.combo_emg_units.currentText(),
                          wrap_in_cell=per_probe and self.check_emg_cell.isChecked(),
                          save_fsamp=self.check_fsamp.isChecked())

    def _show_save_layout(self, layout: SaveLayout) -> None:
        """Show a layout in the widgets, then the preset it corresponds to and the preview."""
        widgets = (self.combo_emg_variables, self.combo_emg_shape, self.combo_emg_units,
                   self.check_emg_cell, self.check_fsamp)
        for widget in widgets:
            widget.blockSignals(True)
        self.combo_emg_variables.setCurrentIndex(1 if layout.per_probe else 0)
        self.combo_emg_shape.setCurrentIndex(1 if layout.channels_in_rows else 0)
        self.combo_emg_units.setCurrentIndex(max(0, self.combo_emg_units.findText(layout.emg_units)))
        self.check_emg_cell.setChecked(layout.per_probe and layout.wrap_in_cell)
        self.check_fsamp.setChecked(layout.save_fsamp)
        for widget in widgets:
            widget.blockSignals(False)
        self._on_layout_option_changed()

    def _on_layout_preset_chosen(self, _index: int) -> None:
        preset = SAVE_LAYOUT_PRESETS.get(self.combo_layout_preset.currentText())
        if preset is None:                      # 'Custom': keep the options as they are
            self._on_layout_option_changed()
        else:
            self._show_save_layout(preset)

    def _on_layout_option_changed(self, *_args) -> None:
        """Keep the preset name, the cell tick box and the preview in step with the options."""
        layout = self._read_save_layout()
        self.check_emg_cell.setEnabled(layout.per_probe and self.combo_emg_variables.isEnabled())
        name = next((n for n, preset in SAVE_LAYOUT_PRESETS.items() if preset == layout), CUSTOM_LAYOUT)
        self.combo_layout_preset.setCurrentIndex(self.combo_layout_preset.findText(name))
        shape = "channels x samples" if layout.channels_in_rows else "samples x channels"
        if layout.per_probe:
            access = "EMG_MATRICE1{1}" if layout.wrap_in_cell else "EMG_MATRICE1"
            lines = [f"{access}, EMG_MATRICE2... = one probe each, in the order of gridname; {shape}, "
                     f"{layout.emg_units}.",
                     "EMG_MATRICE1 to 6 always exist ([] when unused). Data is not written."]
        else:
            lines = [f"Data = all probes side by side (IN1 first); {shape}, {layout.emg_units}."]
        lines.append("Channels stay in amplifier input order; they are not rearranged to the grid.")
        self.label_layout_preview.setText("\n".join(lines))

    def _build_probe_group(self) -> QtWidgets.QGroupBox:
        """Table with one row per input IN1-IN10."""
        group = QtWidgets.QGroupBox("Probes connected to the front panel (IN1 - IN10)")
        layout = QtWidgets.QVBoxLayout(group)
        table = QtWidgets.QTableWidget(dc.N_INPUTS, len(PROBE_HEADERS))
        table.setHorizontalHeaderLabels(PROBE_HEADERS)
        table.verticalHeader().setVisible(False)
        table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        for row in range(dc.N_INPUTS):
            widgets = {
                "use": QtWidgets.QCheckBox(),
                "detected": QtWidgets.QLabel("?"),
                "grid": QtWidgets.QComboBox(),
                "muscle": QtWidgets.QLineEdit(),
                "gain": QtWidgets.QComboBox(),
                "res": QtWidgets.QComboBox(),
                "hpf": QtWidgets.QCheckBox(),
                "mode": QtWidgets.QComboBox(),
            }
            widgets["muscle"].setPlaceholderText("(optional)")
            widgets["res"].addItem("16 bit", False)
            widgets["res"].addItem("24 bit", True)
            for name, code in dc.DETECTION_MODES.items():
                widgets["mode"].addItem(name, code)
            widgets["hpf"].setToolTip("On-probe high-pass filter, cut-off Fs/190 Hz (10.5 Hz at 2 kHz)")
            widgets["res"].currentIndexChanged.connect(lambda _i, r=row: self._refresh_gain_labels(r))
            widgets["grid"].currentIndexChanged.connect(lambda _i, r=row: self._update_grid_tooltip(r))
            self._probe_widgets.append(widgets)
            table.setCellWidget(row, P_USE, self._centered(widgets["use"]))
            table.setItem(row, P_INPUT, self._readonly_item(f"IN{row + 1}"))
            table.setCellWidget(row, P_DETECTED, widgets["detected"])
            table.setCellWidget(row, P_GRID, widgets["grid"])
            table.setCellWidget(row, P_MUSCLE, widgets["muscle"])
            table.setCellWidget(row, P_GAIN, widgets["gain"])
            table.setCellWidget(row, P_RES, widgets["res"])
            table.setCellWidget(row, P_HPF, self._centered(widgets["hpf"]))
            table.setCellWidget(row, P_MODE, widgets["mode"])
            self._fill_grid_combo(row)
            self._refresh_gain_labels(row)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(P_GRID, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(P_MUSCLE, QtWidgets.QHeaderView.Stretch)
        table.setMinimumHeight(table.verticalHeader().length() + header.height() + 6)
        self.table_probes = table
        layout.addWidget(table)
        return group

    def _build_aux_group(self) -> QtWidgets.QGroupBox:
        """Table with the 16 rear-panel channels."""
        group = QtWidgets.QGroupBox("Auxiliary channels (rear panel)")
        layout = QtWidgets.QVBoxLayout(group)
        table = QtWidgets.QTableWidget(dc.N_AUX_CHANNELS, len(AUX_HEADERS))
        table.setHorizontalHeaderLabels(AUX_HEADERS)
        table.verticalHeader().setVisible(False)
        table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        for row in range(dc.N_AUX_CHANNELS):
            widgets = {
                "use": QtWidgets.QCheckBox(),
                "label": QtWidgets.QLineEdit(),
                "scale": style.make_spinbox(1.0, -1e6, 1e6, 0.1, 4),
                "unit": QtWidgets.QLineEdit("V"),
            }
            widgets["label"].setPlaceholderText("e.g. Force, Stimulator")
            widgets["scale"].setToolTip("Value saved = Volts x scale (e.g. N per V of your amplifier)")
            widgets["label"].editingFinished.connect(self._refresh_role_combos)
            widgets["unit"].editingFinished.connect(self._refresh_role_combos)
            self._aux_widgets.append(widgets)
            table.setCellWidget(row, A_USE, self._centered(widgets["use"]))
            table.setItem(row, A_CHANNEL, self._readonly_item(dc.AUX_CHANNEL_NAMES[row]))
            table.setCellWidget(row, A_LABEL, widgets["label"])
            table.setCellWidget(row, A_SCALE, widgets["scale"])
            table.setCellWidget(row, A_UNIT, widgets["unit"])
        header = table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(A_LABEL, QtWidgets.QHeaderView.Stretch)
        table.setMinimumHeight(min(520, table.verticalHeader().length() + header.height() + 6))
        self.table_aux = table
        layout.addWidget(table)
        return group

    def _build_roles_group(self) -> QtWidgets.QGroupBox:
        """Force channel and trigger definition."""
        group = QtWidgets.QGroupBox("Force and trigger channels")
        form = QtWidgets.QFormLayout(group)
        self.combo_force = QtWidgets.QComboBox()
        self.combo_force.setToolTip("Saved as AUXchannels.force (raw) and as ref_signal "
                                    "(offset removed, %MVC). Used by the Force feedback tab.")
        self.combo_trigger_source = QtWidgets.QComboBox()
        self.combo_trigger_source.setToolTip("Saved as the binary 'Trigger' variable and used by the "
                                             "Evoked potentials tab to detect stimuli.")
        self.spin_trigger_threshold = style.make_spinbox(1.0, -1e6, 1e6, 0.1, 3)
        self.combo_trigger_edge = QtWidgets.QComboBox()
        self.combo_trigger_edge.addItem("Rising (signal goes above threshold)", True)
        self.combo_trigger_edge.addItem("Falling (signal goes below threshold)", False)
        self.combo_trigger_source.currentIndexChanged.connect(self._update_trigger_widgets)
        form.addRow("Force channel:", self.combo_force)
        form.addRow("Trigger source:", self.combo_trigger_source)
        form.addRow("Threshold:", self.spin_trigger_threshold)
        form.addRow("Edge:", self.combo_trigger_edge)
        self._refresh_role_combos()
        return group

    def _build_analog_out_group(self) -> QtWidgets.QGroupBox:
        """Rear-panel ANALOG OUT BNC."""
        group = QtWidgets.QGroupBox("Analog output (rear BNC)")
        form = QtWidgets.QFormLayout(group)
        self.combo_an_input = QtWidgets.QComboBox()
        for i in range(dc.N_INPUTS):
            self.combo_an_input.addItem(f"IN{i + 1}", i)
        self.spin_an_channel = QtWidgets.QSpinBox()
        self.spin_an_channel.setRange(1, 96)
        self.combo_an_gain = QtWidgets.QComboBox()
        for gain in dc.ANALOG_OUT_GAIN_CODE:
            self.combo_an_gain.addItem(f"x{gain}", gain)
        form.addRow("Source input:", self.combo_an_input)
        form.addRow("Channel:", self.spin_an_channel)
        form.addRow("Gain:", self.combo_an_gain)
        return group

    def _build_buttons(self) -> QtWidgets.QHBoxLayout:
        row = QtWidgets.QHBoxLayout()
        load = QtWidgets.QPushButton("Load configuration...")
        save = QtWidgets.QPushButton("Save configuration...")
        self.button_apply = QtWidgets.QPushButton("Apply configuration")
        self.button_apply.setToolTip("Update the display tabs with this configuration.\n"
                                     "(Also applied automatically when streaming starts.)")
        load.clicked.connect(self._load_configuration_file)
        save.clicked.connect(self._save_configuration_file)
        self.button_apply.clicked.connect(lambda: self.apply_requested.emit(self.get_configuration()))
        row.addWidget(load)
        row.addWidget(save)
        row.addStretch(1)
        row.addWidget(self.button_apply)
        return row

    # -- small helpers -------------------------------------------------------
    @staticmethod
    def _centered(widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        holder = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(holder)
        lay.addWidget(widget)
        lay.setAlignment(QtCore.Qt.AlignCenter)
        lay.setContentsMargins(0, 0, 0, 0)
        return holder

    @staticmethod
    def _readonly_item(text: str) -> QtWidgets.QTableWidgetItem:
        item = QtWidgets.QTableWidgetItem(text)
        item.setFlags(QtCore.Qt.ItemIsEnabled)
        return item

    def _fill_grid_combo(self, row: int, keep: str | None = None) -> None:
        """Fill the 'Electrode grid' list of a probe, filtered by its channel count."""
        combo = self._probe_widgets[row]["grid"]
        current = keep if keep is not None else combo.currentText()
        n_ch = dc.probe_bio_channels(self._detected_types[row])
        grids = grids_for_channel_count(n_ch) if n_ch > 0 else list(GRID_CATALOGUE)
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(NO_GRID_SELECTED)
        for grid in grids:
            combo.addItem(grid.name)
            combo.setItemData(combo.count() - 1, f"{grid.n_channels} ch - {grid.description}",
                              QtCore.Qt.ToolTipRole)
        if current and combo.findText(current) < 0:
            combo.addItem(current)
        combo.setCurrentIndex(max(0, combo.findText(current)) if current else 0)
        combo.blockSignals(False)
        self._update_grid_tooltip(row)

    def _update_grid_tooltip(self, row: int) -> None:
        combo = self._probe_widgets[row]["grid"]
        combo.setToolTip(grid_map_as_text(combo.currentText()))

    def _refresh_gain_labels(self, row: int) -> None:
        """Gain labels depend on the resolution (16/24 bit)."""
        w = self._probe_widgets[row]
        code = w["gain"].currentData()
        w["gain"].blockSignals(True)
        w["gain"].clear()
        for gain_code, label in dc.gain_option_labels(bool(w["res"].currentData())).items():
            w["gain"].addItem(label, gain_code)
        w["gain"].setCurrentIndex(max(0, w["gain"].findData(code if code is not None else 0)))
        w["gain"].blockSignals(False)

    def _refresh_role_combos(self) -> None:
        """Rebuild the force/trigger combo boxes with the current AUX labels."""
        force_data = self.combo_force.currentData() if self.combo_force.count() else None
        trig_data = self.combo_trigger_source.currentData() if self.combo_trigger_source.count() else None
        labels = [self._aux_label(i) for i in range(dc.N_AUX_CHANNELS)]
        self.combo_force.blockSignals(True)
        self.combo_force.clear()
        self.combo_force.addItem("None", None)
        for i, text in enumerate(labels):
            self.combo_force.addItem(text, i)
        self.combo_force.setCurrentIndex(max(0, self.combo_force.findData(force_data)))
        self.combo_force.blockSignals(False)
        self.combo_trigger_source.blockSignals(True)
        self.combo_trigger_source.clear()
        self.combo_trigger_source.addItem("None", _trigger_key(TRIGGER_SOURCE_NONE))
        self.combo_trigger_source.addItem("TRIGGER BNC (digital input)", _trigger_key(TRIGGER_SOURCE_BNC))
        for i, text in enumerate(labels):
            self.combo_trigger_source.addItem(text, _trigger_key(TRIGGER_SOURCE_AUX, i))
        index = self.combo_trigger_source.findData(trig_data) if trig_data else 0
        self.combo_trigger_source.setCurrentIndex(max(0, index))
        self.combo_trigger_source.blockSignals(False)
        self._update_trigger_widgets()

    def _aux_label(self, index: int) -> str:
        w = self._aux_widgets[index] if index < len(self._aux_widgets) else None
        text = dc.AUX_CHANNEL_NAMES[index]
        if w is not None and w["label"].text().strip():
            text += f" ({w['label'].text().strip()})"
        return text

    def _update_trigger_widgets(self) -> None:
        data = self.combo_trigger_source.currentData()
        is_aux = bool(data) and _decode_trigger_key(data)[0] == TRIGGER_SOURCE_AUX
        self.spin_trigger_threshold.setEnabled(is_aux)
        self.combo_trigger_edge.setEnabled(is_aux)

    # =======================================================================
    # Public API
    # =======================================================================
    def get_configuration(self) -> AcquisitionConfig:
        """Read every widget and return a new AcquisitionConfig."""
        cfg = AcquisitionConfig()
        cfg.device_ip = self.edit_ip.text().strip()
        cfg.device_port = self.spin_port.value()
        cfg.simulate = self.check_simulate.isChecked()
        cfg.simulation_file = self.edit_replay.text().strip()
        cfg.sampling_frequency = int(self.combo_fs.currentData())
        cfg.save_quaternions = self.check_quaternions.isChecked()
        cfg.save_probe_counters = self.check_probe_counters.isChecked()
        cfg.save_device_accessory = self.check_device_acc.isChecked()
        cfg.save_layout = self._read_save_layout()
        for row, w in enumerate(self._probe_widgets):
            p = cfg.probes[row]
            p.enabled = w["use"].isChecked()
            p.probe_type_code = self._detected_types[row]
            p.grid_name = w["grid"].currentText()
            p.muscle = w["muscle"].text().strip()
            p.gain_code = int(w["gain"].currentData() or 0)
            p.high_resolution = bool(w["res"].currentData())
            p.high_pass_filter = w["hpf"].isChecked()
            p.detection_mode = int(w["mode"].currentData())
        for row, w in enumerate(self._aux_widgets):
            a = cfg.aux_channels[row]
            a.enabled = w["use"].isChecked()
            a.label = w["label"].text().strip()
            a.scale = w["scale"].value()
            a.unit = w["unit"].text().strip() or "V"
        cfg.force_aux_index = self.combo_force.currentData()
        source, aux_index = _decode_trigger_key(self.combo_trigger_source.currentData())
        cfg.trigger.source = source
        if aux_index is not None:
            cfg.trigger.aux_index = aux_index
        cfg.trigger.threshold = self.spin_trigger_threshold.value()
        cfg.trigger.rising_edge = bool(self.combo_trigger_edge.currentData())
        cfg.analog_out.source_input = int(self.combo_an_input.currentData())
        cfg.analog_out.channel = self.spin_an_channel.value() - 1
        cfg.analog_out.gain = int(self.combo_an_gain.currentData())
        # The force and trigger AUX channels are always saved
        for index in (cfg.force_aux_index, cfg.trigger.aux_index if source == TRIGGER_SOURCE_AUX else None):
            if index is not None:
                cfg.aux_channels[index].enabled = True
        return cfg

    def set_configuration(self, cfg: AcquisitionConfig) -> None:
        """Show an AcquisitionConfig in the widgets (also used by 'Load configuration')."""
        self.edit_ip.setText(cfg.device_ip)
        self.spin_port.setValue(int(cfg.device_port))
        self.check_simulate.setChecked(bool(cfg.simulate))
        self.edit_replay.setText(cfg.simulation_file)
        self.combo_fs.setCurrentIndex(max(0, self.combo_fs.findData(int(cfg.sampling_frequency))))
        self.check_quaternions.setChecked(cfg.save_quaternions)
        self.check_probe_counters.setChecked(cfg.save_probe_counters)
        self.check_device_acc.setChecked(cfg.save_device_accessory)
        self._show_save_layout(cfg.save_layout)
        for row, (w, p) in enumerate(zip(self._probe_widgets, cfg.probes)):
            w["use"].setChecked(p.enabled)
            w["muscle"].setText(p.muscle)
            w["res"].setCurrentIndex(1 if p.high_resolution else 0)
            self._refresh_gain_labels(row)
            w["gain"].setCurrentIndex(max(0, w["gain"].findData(p.gain_code)))
            w["hpf"].setChecked(p.high_pass_filter)
            w["mode"].setCurrentIndex(max(0, w["mode"].findData(p.detection_mode)))
            self._fill_grid_combo(row, keep=p.grid_name)
        for w, a in zip(self._aux_widgets, cfg.aux_channels):
            w["use"].setChecked(a.enabled)
            w["label"].setText(a.label)
            w["scale"].setValue(a.scale)
            w["unit"].setText(a.unit)
        self._refresh_role_combos()
        self.combo_force.setCurrentIndex(max(0, self.combo_force.findData(cfg.force_aux_index)))
        trig = _trigger_key(cfg.trigger.source, cfg.trigger.aux_index)
        self.combo_trigger_source.setCurrentIndex(max(0, self.combo_trigger_source.findData(trig)))
        self.spin_trigger_threshold.setValue(cfg.trigger.threshold)
        self.combo_trigger_edge.setCurrentIndex(0 if cfg.trigger.rising_edge else 1)
        self.combo_an_input.setCurrentIndex(cfg.analog_out.source_input)
        self.spin_an_channel.setValue(cfg.analog_out.channel + 1)
        self.combo_an_gain.setCurrentIndex(max(0, self.combo_an_gain.findData(cfg.analog_out.gain)))
        self._update_trigger_widgets()

    def set_detected_probes(self, probe_types: list[int]) -> None:
        """Show what the device reports on each input; auto-tick present probes.

        Called by: main_window when controller.probes_detected is emitted.
        """
        self._detected_types = list(probe_types)
        for row, code in enumerate(probe_types):
            w = self._probe_widgets[row]
            probe = dc.PROBE_TYPES.get(code)
            present = probe is not None and probe.n_bio_channels > 0
            w["detected"].setText(probe.name if probe else f"Unknown code {code}")
            style.set_role(w["detected"], "" if present else "muted")
            if present and not w["use"].isChecked():
                w["use"].setChecked(True)
            if not present:
                w["use"].setChecked(False)
            for key in ("use", "grid", "muscle", "gain", "res", "hpf", "mode"):
                w[key].setEnabled(present)
            self._fill_grid_combo(row)

    def set_device_info(self, text: str) -> None:
        self.label_device_info.setText(text)

    def set_editable(self, editable: bool) -> None:
        """Lock the configuration while streaming (main_window)."""
        for widget in (self.table_probes, self.table_aux, self.combo_fs, self.combo_force,
                       self.combo_trigger_source, self.spin_trigger_threshold, self.combo_trigger_edge,
                       self.check_quaternions, self.check_probe_counters, self.check_device_acc,
                       self.button_apply, self.button_connect, self.edit_ip, self.spin_port,
                       self.check_simulate, self.edit_replay, self.combo_an_input,
                       self.spin_an_channel, self.combo_an_gain, self.combo_layout_preset,
                       self.combo_emg_variables, self.combo_emg_shape, self.combo_emg_units,
                       self.check_fsamp):
            widget.setEnabled(editable)
        self.check_emg_cell.setEnabled(editable and self._read_save_layout().per_probe)

    # =======================================================================
    # File dialogs
    # =======================================================================
    def _browse_replay_file(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "File to replay", "", "Matlab files (*.mat)")
        if path:
            self.edit_replay.setText(path)

    def _load_configuration_file(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load configuration", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.set_configuration(AcquisitionConfig.load_json(path))
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, "Load configuration", f"Cannot read {path}:\n{exc}")

    def _save_configuration_file(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save configuration", "novecento_config.json",
                                                        "JSON (*.json)")
        if path:
            self.get_configuration().save_json(path)
