"""
data_saver.py
=============

Build the output structure (the lab's standard EMG .mat format) and write it to
disk as Matlab ``.mat`` or Python ``.pkl``.

Output structure
----------------
Data               (N x channels) double, EMG in mV, probes concatenated IN1 -> IN10
                   (default; see "File layout" below for the other ways to write the EMG)
SamplingFrequency  scalar, Hz
fsamp              the same number (the name used by the lab's Matlab pipeline)
gridname           cell (n_grids x 1) of grid names (e.g. 'GR08MM1305')
muscles            cell (n_grids x 1) of muscle labels (may be '')
ref_signal         (1 x N) force with offset removed and normalised to MVC [%MVC]
                   ([] if no force channel)
Trigger            (N x 1) uint8 0/1 binary trigger ([] if no trigger source)
AUXchannels        struct
    .Aux1 ... .Aux16        (N x 1) each enabled rear-panel channel, user units
    .aux_labels             cell with the description of each saved AuxN
    .force{1}               struct (cell 1x1, as in previous recordings of the lab):
        .path               (1 x N) normalised force (= ref_signal)
        .path_target        (1 x N) target trajectory [%MVC], NaN when no trajectory
        .path_fsamp         sampling frequency of path / path_target
        .raw                (1 x N) raw force (user unit, offset NOT removed)
        .offset, .MVC       values used for normalisation (raw units)
        .units, .channel
    .Trigger                (1 x N) signal used for the trigger (analog AUX or BNC digital)
    .Quaternions            cell (1 x n_grids), each (N x 4) [W X Y Z]   (only if enabled)
    .ProbeCounters          cell (1 x n_grids), each (N x 2)              (only if enabled)
    .DeviceAccessory        (N x 4) device accessory channels at Fs       (only if enabled)
Info               struct: date, duration, software version, configuration (JSON)
    .emg_units, .emg_layout   unit and one-line description of the EMG variables
    .amplifier              settings of each probe, 1 x n_grids each (order of gridname):
        .probes ('IN1'...), .gain, .bits, .adc_range_V, .input_range_mV, .high_pass_filter
        .lsb_V, .lsb_uV     conversion factor that WAS APPLIED: EMG = counts * lsb
        .note               the formula of the manual (not adc_range / (gain * 2^bits))
    .noise_check            last rest check of the Noise check tab ([] if none):
        .date, .duration_s, .bandpass_hz, .units, .probes
        .rms_uV             cell (1 x n_grids), each (1 x channels) RMS in microvolts

Missing items are saved as empty arrays, as requested.

File layout (config.save_layout, chosen in the Setup tab)
---------------------------------------------------------
* EMG as 'Data' (all probes in one matrix) or as one matrix per probe named
  EMG_MATRICE1, EMG_MATRICE2 ... (n = position in gridname / muscles). In the
  second case EMG_MATRICE1 ... EMG_MATRICE6 always exist, [] for the unused ones,
  as in the files of the lab's Matlab pipeline, and 'Data' is not written.
* samples x channels (default) or channels x samples
* mV (default) or V
* optionally each EMG_MATRICEn as a 1x1 cell: EMG_MATRICE1{1}
* 'fsamp' can be left out
Channels always stay in amplifier input order (channel 1 first): they are NOT
rearranged to the electrode positions of the grid.

Called by: core/acquisition_controller._save_recording
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np

from .. import __version__
from ..config import device_constants as dc
from ..config.acquisition_config import (EMG_UNITS_TO_MILLIVOLTS, AcquisitionConfig,
                                         ProbeConfig, SaveLayout)
from .recording_buffer import RecordedData

MAT_VARIABLE_LIMIT_BYTES = 2 ** 31 - 1 - 1024   # Matlab v5 format limit per variable
SUPPORTED_FORMATS = (".mat", ".pkl")
EMG_PER_PROBE_NAME = "EMG_MATRICE{}"            # EMG_MATRICE1, EMG_MATRICE2, ...
EMG_PER_PROBE_MINIMUM = 6                       # the lab pipeline's files always hold 1 ... 6


def _empty() -> np.ndarray:
    """Empty array (saved as [] in Matlab)."""
    return np.zeros((0, 0))


def _row(vector: np.ndarray | None) -> np.ndarray:
    """1 x N row vector, or [] if None."""
    return _empty() if vector is None else np.asarray(vector, dtype=np.float64).reshape(1, -1)


def _column(vector: np.ndarray | None, dtype=np.float64) -> np.ndarray:
    """N x 1 column vector, or [] if None."""
    return _empty() if vector is None else np.asarray(vector, dtype=dtype).reshape(-1, 1)


def emg_variable_names(layout: SaveLayout, n_probes: int) -> list[str]:
    """Names of the EMG variables written with this layout (unused EMG_MATRICEn included).

    Called by: build_output_structure, gui/setup_tab (preview of the file).
    """
    if not layout.per_probe:
        return ["Data"]
    return [EMG_PER_PROBE_NAME.format(k) for k in range(1, max(n_probes, EMG_PER_PROBE_MINIMUM) + 1)]


def _emg_matrix(emg_mv: np.ndarray, layout: SaveLayout) -> np.ndarray:
    """EMG (N x channels, mV) as double in the unit and orientation of the layout."""
    matrix = emg_mv.astype(np.float64)                          # a copy: scaled in place below
    factor = EMG_UNITS_TO_MILLIVOLTS[layout.emg_units]
    if factor != 1.0:
        matrix *= factor
    return matrix.T if layout.channels_in_rows else matrix


def _emg_variables(recorded: RecordedData, layout: SaveLayout) -> dict:
    """The EMG variables of the file: 'Data', or EMG_MATRICE1 ... (one per probe)."""
    if not layout.per_probe:
        return {"Data": _emg_matrix(recorded.emg, layout)}
    variables, first = {}, 0
    names = emg_variable_names(layout, len(recorded.probes))
    for name, probe in zip(names, recorded.probes):
        matrix = _emg_matrix(recorded.emg[:, first:first + probe.n_bio_channels], layout)
        variables[name] = [matrix] if layout.wrap_in_cell else matrix      # list = 1x1 cell
        first += probe.n_bio_channels
    for name in names[len(recorded.probes):]:
        variables[name] = _empty()
    return variables


def _amplifier_info(probes: list[ProbeConfig]) -> dict:
    """Amplifier settings of every recorded probe and the conversion factor that was applied."""
    lsb_mv = [dc.emg_lsb_millivolts(p.gain_code, p.high_resolution) for p in probes]
    return {
        "probes": [p.name for p in probes],
        "gain": _row([dc.emg_gain(p.gain_code, p.high_resolution) for p in probes]),
        "bits": _row([24 if p.high_resolution else 16 for p in probes]),
        "adc_range_V": float(dc.EMG_ADC_RANGE_V),
        "input_range_mV": _row([dc.emg_input_range_millivolts(p.gain_code, p.high_resolution) for p in probes]),
        "high_pass_filter": _row([float(p.high_pass_filter) for p in probes]),
        "lsb_V": _row([value * 1e-3 for value in lsb_mv]),
        "lsb_uV": _row([value * 1e3 for value in lsb_mv]),
        "note": ("The EMG is saved already converted: EMG = counts * lsb, so counts = EMG / lsb. "
                 "lsb_V / lsb_uV are the factors that were applied (values of the manual, 4 digits). "
                 "Formula of the manual: lsb_V = adc_range_V * comp / (gain * 2^24), comp = 8 at 16 bit "
                 "and 2 at 24 bit. adc_range_V / (gain * 2^bits) does NOT give this factor."),
    }


def build_output_structure(recorded: RecordedData, config: AcquisitionConfig,
                           force_info: dict | None = None, extra_info: dict | None = None) -> dict:
    """Create the dictionary that will be written to the file.

    Parameters
    ----------
    recorded   : RecordedData from RecordingBuffer.finalize()
    config     : configuration used during the recording
    force_info : {'offset': float, 'mvc': float, 'units': str, 'trajectory': dict | None}
                 from ForceProcessor (filled by the controller)
    extra_info : any extra metadata to store in Info (e.g. 'interrupted': True)
    """
    force_info = force_info or {}
    fs = recorded.sampling_frequency
    layout = config.save_layout

    # --- AUX channels -------------------------------------------------------
    aux_struct: dict = {}
    for col, aux_cfg in enumerate(recorded.aux_configs):
        aux_struct[aux_cfg.save_name] = _column(recorded.aux[:, col])
    aux_struct["aux_labels"] = [f"{a.save_name}: {a.display_label}" for a in recorded.aux_configs]

    # --- Force ----------------------------------------------------------------
    force_cfg = config.force_channel()
    has_target = recorded.force_target is not None and np.any(np.isfinite(recorded.force_target))
    force_struct = {
        "path": _row(recorded.force_normalized),
        "path_target": _row(recorded.force_target) if has_target else _empty(),
        "path_fsamp": float(fs) if recorded.force_normalized is not None else _empty(),
        "raw": _row(recorded.force_raw),
        "offset": force_info.get("offset", _empty()) if force_cfg else _empty(),
        "MVC": force_info.get("mvc", _empty()) if force_cfg else _empty(),
        "units": force_info.get("units", "") if force_cfg else "",
        "channel": force_cfg.display_label if force_cfg else "",
        "trajectory_parameters": force_info.get("trajectory") or _empty(),
    }
    aux_struct["force"] = [force_struct]            # cell {1x1}, lab's standard format

    # --- Trigger (raw signal used) ----------------------------------------------
    if recorded.trigger_analog is not None:
        aux_struct["Trigger"] = _row(recorded.trigger_analog)
    elif recorded.trigger is not None:
        aux_struct["Trigger"] = _row(recorded.trigger)
    else:
        aux_struct["Trigger"] = _empty()

    # --- Optional per-probe extras ------------------------------------------------
    if config.save_quaternions:
        aux_struct["Quaternions"] = [recorded.quaternions.get(p.input_index, _empty()).astype(np.float64)
                                     for p in recorded.probes]
        aux_struct["QuaternionsOrder"] = "columns: W X Y Z (unit quaternion); one cell per grid"
    if config.save_probe_counters:
        aux_struct["ProbeCounters"] = [recorded.probe_counters.get(p.input_index, _empty())
                                       for p in recorded.probes]
    if config.save_device_accessory:
        aux_struct["DeviceAccessory"] = recorded.device_accessory if recorded.device_accessory is not None \
            else _empty()
        aux_struct["DeviceAccessoryNames"] = list(dc.DEVICE_ACCESSORY_NAMES)

    # --- Info ---------------------------------------------------------------------
    info = {
        "software": f"novecento_gui {__version__}",
        "device": "OT Bioelettronica Novecento+" + (" (SIMULATED)" if config.simulate else ""),
        "date": recorded.start_datetime.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_s": recorded.duration_s,
        "n_samples": recorded.n_samples,
        "emg_units": layout.emg_units,
        "emg_layout": layout.description(),
        "amplifier": _amplifier_info(recorded.probes),
        "ref_signal_units": force_info.get("units", "") if force_cfg else "",
        "probes": [f"{p.name}: {p.n_bio_channels} ch" for p in recorded.probes],
        "configuration_json": json.dumps(config.to_dict()),
    }
    info.update(extra_info or {})

    structure = _emg_variables(recorded, layout)        # 'Data', or EMG_MATRICE1 ...
    structure["SamplingFrequency"] = float(fs)
    if layout.save_fsamp:
        structure["fsamp"] = float(fs)
    structure.update({
        "gridname": [p.grid_name for p in recorded.probes],
        "muscles": [p.muscle for p in recorded.probes],
        "ref_signal": _row(recorded.force_normalized) if force_cfg else _empty(),
        "Trigger": _column(recorded.trigger, np.uint8) if recorded.trigger is not None else _empty(),
        "AUXchannels": aux_struct,
        "Info": info,
    })
    return structure


# ===========================================================================
# Writers
# ===========================================================================
def _to_matlab(value):
    """Recursively convert Python containers into what scipy.io.savemat expects.

    dict -> struct, list of str -> cell column, list of arrays/dicts -> cell row,
    None -> [], bool -> uint8.
    """
    if value is None:
        return _empty()
    if isinstance(value, dict):
        return {k: _to_matlab(v) for k, v in value.items()}
    if isinstance(value, bool):
        return np.uint8(value)
    if isinstance(value, (list, tuple)):
        cell_shape = (len(value), 1) if all(isinstance(v, str) for v in value) else (1, len(value))
        cell = np.empty(cell_shape, dtype=object)
        for i, v in enumerate(value):
            cell.flat[i] = _to_matlab(v)
        return cell
    return value


def save_mat(path: Path, structure: dict) -> list[str]:
    """Write a Matlab v5 .mat file. Returns a list of warnings (may be empty)."""
    from scipy.io import savemat
    warnings = []
    structure = dict(structure)
    for name, value in list(structure.items()):        # 'Data' or EMG_MATRICEn (matrix or 1x1 cell)
        in_cell = isinstance(value, list) and len(value) == 1 and isinstance(value[0], np.ndarray)
        data = value[0] if in_cell else value
        if not isinstance(data, np.ndarray) or data.nbytes <= MAT_VARIABLE_LIMIT_BYTES:
            continue
        data = data.astype(np.float32)
        structure[name] = [data] if in_cell else data
        warnings.append(f"{name} was larger than 2 GB and has been saved as single precision.")
        if data.nbytes > MAT_VARIABLE_LIMIT_BYTES:
            raise ValueError("Recording too large for .mat (v5) format. Use .pkl instead.")
    savemat(str(path), _to_matlab(structure), do_compression=False, long_field_names=True, oned_as="column")
    return warnings


def save_pkl(path: Path, structure: dict) -> list[str]:
    """Write a Python pickle (dict of numpy arrays / lists / dicts)."""
    with open(path, "wb") as fh:
        pickle.dump(structure, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return []


def make_unique_path(folder: str | Path, file_name: str, extension: str) -> Path:
    """Return folder/file_name.ext, adding _001, _002 ... if the file already exists.

    Existing files are never overwritten (protects previous recordings).
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(file_name).stem if Path(file_name).suffix.lower() in SUPPORTED_FORMATS else file_name
    stem = stem.strip() or "recording"
    candidate = folder / f"{stem}{extension}"
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stem}_{counter:03d}{extension}"
        counter += 1
    return candidate


def save_recording(structure: dict, folder: str | Path, file_name: str, extension: str) -> tuple[Path, list[str]]:
    """Save ``structure`` and return (final path, warnings).

    Called by: core/acquisition_controller._save_recording
    """
    extension = extension if extension.startswith(".") else "." + extension
    if extension not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported format {extension}")
    path = make_unique_path(folder, file_name, extension)
    writer = save_mat if extension == ".mat" else save_pkl
    warnings = writer(path, structure)
    return path, warnings
