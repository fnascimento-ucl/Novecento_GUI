"""
acquisition_config.py
=====================

Dataclasses that hold the complete acquisition configuration chosen by the
user in the Setup tab. They are plain Python objects (no Qt) so that the
device layer, the processing layer and the saving layer can all use them.

Object tree
-----------
AcquisitionConfig
 |- probes          : list of 10 ProbeConfig      (IN1 ... IN10)
 |- aux_channels    : list of 16 AuxChannelConfig (AUX1-4, LOADCELL1-2, EXT1-10)
 |- trigger         : TriggerConfig               (which signal is the trigger)
 |- analog_out      : AnalogOutConfig             (BNC analog output)
 |- save_layout     : SaveLayout                  (how the EMG is written to the file)
 |- force_aux_index : which AUX channel carries the force signal (or None)

Created by   : gui/setup_tab.SetupTab.get_configuration()
Consumed by  : core/acquisition_controller.py (start streaming)
               device/novecento_protocol.py    (configuration string, packet layout)
               device/data_conversion.py       (gains, scales)
               data/data_saver.py              (grid names, labels, options)
Persisted by : save_json / load_json (Setup tab "Save/Load configuration")
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import device_constants as dc
from .grid_definitions import NO_GRID_SELECTED


# ---------------------------------------------------------------------------
@dataclass
class ProbeConfig:
    """Settings of one front-panel input (IN1 ... IN10).

    ``probe_type_code`` is *detected* from the device (command 000001); the
    rest is chosen by the user.
    """
    input_index: int                      # 0 ... 9  (IN1 = 0)
    enabled: bool = False                 # record / stream this probe
    probe_type_code: int = 0              # 0 = no probe, 5 = 64 ch, ... (device_constants.PROBE_TYPES)
    grid_name: str = NO_GRID_SELECTED     # saved in 'gridname'
    muscle: str = ""                      # saved in 'muscles' (may be empty)
    gain_code: int = 0                    # GAIN<1:0>
    high_resolution: bool = False         # HRES: False = 16 bit, True = 24 bit
    high_pass_filter: bool = True         # HPF (on-probe ~Fs/190 Hz high pass)
    detection_mode: int = 0               # MODE<1:0>: 0 monopolar, 2 impedance, 3 test

    # -- derived properties -------------------------------------------------
    @property
    def name(self) -> str:
        """'IN1' ... 'IN10'."""
        return f"IN{self.input_index + 1}"

    @property
    def n_bio_channels(self) -> int:
        """Number of EMG/EEG channels of the detected probe."""
        return dc.probe_bio_channels(self.probe_type_code)

    @property
    def n_total_channels(self) -> int:
        """Bio channels + 4 quaternions + 2 probe accessory channels."""
        return dc.probe_total_channels(self.probe_type_code)

    @property
    def is_active(self) -> bool:
        """True when the probe is both enabled by the user and physically present."""
        return self.enabled and self.n_bio_channels > 0

    @property
    def display_label(self) -> str:
        """Short label used in plots, e.g. 'IN1 - TA (GR08MM1305)'."""
        text = self.name
        if self.muscle:
            text += f" - {self.muscle}"
        if self.grid_name and self.grid_name != NO_GRID_SELECTED:
            text += f" ({self.grid_name})"
        return text


# ---------------------------------------------------------------------------
@dataclass
class AuxChannelConfig:
    """Settings of one rear-panel auxiliary channel.

    ``scale`` converts Volts into the user's unit (e.g. N/V for a force
    transducer). Value saved = Volts * scale.
    """
    index: int                            # 0 ... 15
    enabled: bool = False                 # save this channel in AUXchannels.AuxN
    label: str = ""                       # free text (e.g. 'Force', 'Stimulator')
    scale: float = 1.0                    # user unit per Volt
    unit: str = "V"

    @property
    def device_name(self) -> str:
        """Hardware name: AUX1-4, LOADCELL1-2, EXT1-10."""
        return dc.AUX_CHANNEL_NAMES[self.index]

    @property
    def save_name(self) -> str:
        """Field name inside AUXchannels: 'Aux1' ... 'Aux16'."""
        return f"Aux{self.index + 1}"

    @property
    def display_label(self) -> str:
        """Label for plots and combo boxes, e.g. 'AUX1 (Force) [N]'."""
        text = self.device_name
        if self.label:
            text += f" ({self.label})"
        return f"{text} [{self.unit}]"


# ---------------------------------------------------------------------------
TRIGGER_SOURCE_NONE = "none"
TRIGGER_SOURCE_BNC = "bnc"      # digital TRIGGER BNC (bit 0 of device accessory channel 2)
TRIGGER_SOURCE_AUX = "aux"      # one analog AUX channel compared with a threshold


@dataclass
class TriggerConfig:
    """Defines the signal that becomes the binary 'Trigger' variable.

    The same definition is used for (i) the Trigger vector saved in the file
    and (ii) the stimulus detection in the Evoked Potentials tab.
    Used by: processing/trigger_detection.compute_binary_trigger
    """
    source: str = TRIGGER_SOURCE_NONE
    aux_index: int = 3              # used when source == 'aux' (default AUX4)
    threshold: float = 1.0          # in the AUX channel unit (after scale)
    rising_edge: bool = True        # True: trigger when signal goes ABOVE threshold

    def description(self, aux_channels: list[AuxChannelConfig] | None = None) -> str:
        """Readable description used by the GUI."""
        if self.source == TRIGGER_SOURCE_BNC:
            return "TRIGGER BNC (digital input)"
        if self.source == TRIGGER_SOURCE_AUX:
            name = dc.AUX_CHANNEL_NAMES[self.aux_index]
            if aux_channels:
                name = aux_channels[self.aux_index].display_label
            edge = "rising" if self.rising_edge else "falling"
            return f"{name}, threshold {self.threshold:g}, {edge} edge"
        return "No trigger"


# ---------------------------------------------------------------------------
@dataclass
class AnalogOutConfig:
    """Rear-panel ANALOG OUT BNC (AN_OUT_A / AN_OUT_B bytes)."""
    source_input: int = 0           # 0 ... 9 (IN1 ... IN10)
    channel: int = 0                # 0-based channel within that input
    gain: int = 1                   # 1, 2, 4 or 16


# ---------------------------------------------------------------------------
EMG_AS_DATA = "data"                # one matrix 'Data' with all probes side by side
EMG_PER_PROBE = "per_probe"         # one matrix per probe: EMG_MATRICE1, EMG_MATRICE2, ...
EMG_UNITS_TO_MILLIVOLTS = {"mV": 1.0, "V": 1e-3}    # factor applied to the EMG (kept in mV)


@dataclass
class SaveLayout:
    """How the EMG is written to the file (Setup tab -> 'Saved file layout').

    The default is the original format of the program. Only the EMG variables
    and 'fsamp' depend on these options: everything else in the file is the same.
    Used by: data/data_saver.build_output_structure.
    """
    emg_variables: str = EMG_AS_DATA     # EMG_AS_DATA | EMG_PER_PROBE
    channels_in_rows: bool = False       # False: samples x channels, True: channels x samples
    emg_units: str = "mV"                # key of EMG_UNITS_TO_MILLIVOLTS
    wrap_in_cell: bool = False           # EMG_MATRICEn saved as a 1x1 cell: EMG_MATRICE1{1}
    save_fsamp: bool = True              # also write the sampling frequency as 'fsamp'

    def __post_init__(self) -> None:
        """Unknown values (hand-edited JSON) fall back to the default format."""
        if self.emg_variables not in (EMG_AS_DATA, EMG_PER_PROBE):
            self.emg_variables = EMG_AS_DATA
        if self.emg_units not in EMG_UNITS_TO_MILLIVOLTS:
            self.emg_units = "mV"

    @property
    def per_probe(self) -> bool:
        return self.emg_variables == EMG_PER_PROBE

    def description(self) -> str:
        """One line saved in Info.emg_layout."""
        shape = "channels x samples" if self.channels_in_rows else "samples x channels"
        if self.per_probe:
            access = "EMG_MATRICEn{1}" if self.wrap_in_cell else "EMG_MATRICEn"
            return (f"{access}: one matrix per probe (n = position in gridname / muscles), {shape}, "
                    f"{self.emg_units}, channels in amplifier input order (channel 1 first)")
        return (f"Data: all probes concatenated IN1 -> IN10, {shape}, {self.emg_units}, "
                f"channels in amplifier input order")


SAVE_LAYOUT_PRESETS = {
    "Program default: Data, samples x channels, mV": SaveLayout(),
    "Lab pipeline: EMG_MATRICE1..., channels x samples, V":
        SaveLayout(emg_variables=EMG_PER_PROBE, channels_in_rows=True, emg_units="V"),
}


# ---------------------------------------------------------------------------
@dataclass
class AcquisitionConfig:
    """Complete configuration of one acquisition session."""
    # Connection
    device_ip: str = dc.DEFAULT_DEVICE_IP
    device_port: int = dc.DEFAULT_DEVICE_PORT
    simulate: bool = False                   # use simulated_device instead of TCP
    simulation_file: str = ""                # optional .mat file replayed by the simulator

    # Acquisition
    sampling_frequency: int = 2000           # used for all probes and AUX channels
    probes: list[ProbeConfig] = field(
        default_factory=lambda: [ProbeConfig(i) for i in range(dc.N_INPUTS)])
    aux_channels: list[AuxChannelConfig] = field(
        default_factory=lambda: [AuxChannelConfig(i) for i in range(dc.N_AUX_CHANNELS)])

    # Special roles
    force_aux_index: int | None = None       # AUX channel used as force (ref_signal)
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    analog_out: AnalogOutConfig = field(default_factory=AnalogOutConfig)

    # Extra data transmitted by the device (stored only if requested)
    save_quaternions: bool = False           # 4 IMU quaternions per probe
    save_probe_counters: bool = False        # 2 accessory channels per probe
    save_device_accessory: bool = False      # 4 device accessory channels (counters/status)

    # Format of the saved file
    save_layout: SaveLayout = field(default_factory=SaveLayout)

    # -- helpers -------------------------------------------------------------
    def active_probes(self) -> list[ProbeConfig]:
        """Probes that are present AND enabled, in input order (IN1 first).

        This order defines the column order of the 'Data' matrix.
        Called by: protocol, data_conversion, recording_buffer, data_saver, GUI tabs.
        """
        return [p for p in self.probes if p.is_active]

    def enabled_aux_channels(self) -> list[AuxChannelConfig]:
        """AUX channels the user wants to save/display."""
        return [a for a in self.aux_channels if a.enabled]

    def force_channel(self) -> AuxChannelConfig | None:
        """The AUX channel configured as force, or None."""
        if self.force_aux_index is None:
            return None
        return self.aux_channels[self.force_aux_index]

    def total_emg_channels(self) -> int:
        """Number of columns of the 'Data' matrix."""
        return sum(p.n_bio_channels for p in self.active_probes())

    def summary(self) -> str:
        """Multi-line summary shown in the status / log area."""
        lines = [f"Sampling frequency: {self.sampling_frequency} Hz"]
        for p in self.active_probes():
            res = "24 bit" if p.high_resolution else "16 bit"
            lines.append(f"  {p.display_label}: {p.n_bio_channels} ch, {res}")
        aux = ", ".join(a.device_name for a in self.enabled_aux_channels()) or "none"
        lines.append(f"  AUX recorded: {aux}")
        lines.append(f"  Trigger: {self.trigger.description(self.aux_channels)}")
        force = self.force_channel()
        lines.append(f"  Force: {force.display_label if force else 'none'}")
        return "\n".join(lines)

    # -- persistence ---------------------------------------------------------
    def to_dict(self) -> dict:
        """Plain dict (JSON serialisable). Also stored inside the saved file."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AcquisitionConfig":
        """Inverse of to_dict. Unknown keys are ignored (forward compatibility)."""
        cfg = cls()
        simple_fields = ("device_ip", "device_port", "simulate", "simulation_file",
                         "sampling_frequency", "force_aux_index", "save_quaternions",
                         "save_probe_counters", "save_device_accessory")
        for key in simple_fields:
            if key in data:
                setattr(cfg, key, data[key])
        for i, pdata in enumerate(data.get("probes", [])[:dc.N_INPUTS]):
            cfg.probes[i] = ProbeConfig(**{k: v for k, v in pdata.items()
                                           if k in ProbeConfig.__dataclass_fields__})
        for i, adata in enumerate(data.get("aux_channels", [])[:dc.N_AUX_CHANNELS]):
            cfg.aux_channels[i] = AuxChannelConfig(**{k: v for k, v in adata.items()
                                                      if k in AuxChannelConfig.__dataclass_fields__})
        if "trigger" in data:
            cfg.trigger = TriggerConfig(**data["trigger"])
        if "analog_out" in data:
            cfg.analog_out = AnalogOutConfig(**data["analog_out"])
        if isinstance(data.get("save_layout"), dict):       # absent in older configuration files
            cfg.save_layout = SaveLayout(**{k: v for k, v in data["save_layout"].items()
                                            if k in SaveLayout.__dataclass_fields__})
        return cfg

    def save_json(self, path: str | Path) -> None:
        """Write the configuration to a JSON file (Setup tab -> Save configuration)."""
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> "AcquisitionConfig":
        """Read a configuration written by save_json (Setup tab -> Load configuration)."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
