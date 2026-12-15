"""
File layout options (config.save_layout -> data/data_saver.py) without device or GUI:
one synthetic recording is written with every layout, read back, and compared
with the default file. Also checks Info.amplifier (gain, bits, ADC range, LSB).

Run from the project root:  python tests/test_save_layout.py
Optional: python tests/test_save_layout.py <folder>  keeps the .mat files in <folder>
(default_layout.mat, lab_pipeline.mat, lab_pipeline_cell.mat) to open them in Matlab.
"""

import datetime
import os
import pickle
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novecento_gui.config import device_constants as dc  # noqa: E402
from novecento_gui.config.acquisition_config import (EMG_PER_PROBE, SAVE_LAYOUT_PRESETS,  # noqa: E402
                                                     AcquisitionConfig, SaveLayout)
from novecento_gui.data import data_saver  # noqa: E402
from novecento_gui.data.recording_buffer import RecordedData  # noqa: E402

FS, N = 2000, 500
LAB_PRESET = next(p for p in SAVE_LAYOUT_PRESETS.values() if p.per_probe)


def make_recording():
    """IN1: 64 channels at 24 bit, gain x4.  IN3: 8 channels at 16 bit, gain x8.  EMG = known counts * LSB."""
    cfg = AcquisitionConfig(simulate=True, sampling_frequency=FS)
    cfg.probes[0].enabled, cfg.probes[0].probe_type_code = True, 5
    cfg.probes[0].grid_name, cfg.probes[0].muscle = "GR08MM1305", "TA"
    cfg.probes[0].high_resolution, cfg.probes[0].gain_code = True, 1
    cfg.probes[2].enabled, cfg.probes[2].probe_type_code = True, 1
    probes = cfg.active_probes()
    assert [p.n_bio_channels for p in probes] == [64, 8]
    rng = np.random.default_rng(1)
    counts = [rng.integers(-20000, 20000, size=(N, p.n_bio_channels)) for p in probes]
    lsb_mv = [dc.emg_lsb_millivolts(p.gain_code, p.high_resolution) for p in probes]
    emg = np.hstack([c.astype(np.float32) * np.float32(lsb) for c, lsb in zip(counts, lsb_mv)])   # as the program does
    recorded = RecordedData(sampling_frequency=FS, start_datetime=datetime.datetime(2026, 1, 2, 3, 4, 5),
                            probes=probes, emg=emg, aux_configs=[], aux=np.zeros((N, 0), np.float32),
                            trigger=None, trigger_analog=None, force_raw=None, force_normalized=None,
                            force_target=None)
    return cfg, recorded, counts


def build(cfg, recorded, layout):
    cfg.save_layout = layout
    return data_saver.build_output_structure(recorded, cfg)


def test_default_layout_and_amplifier_info():
    cfg, recorded, counts = make_recording()
    out = build(cfg, recorded, SaveLayout())
    assert out["Data"].shape == (N, 72) and out["Data"].dtype == np.float64
    assert np.array_equal(out["Data"], recorded.emg.astype(np.float64))          # unchanged default
    assert out["SamplingFrequency"] == out["fsamp"] == float(FS)
    assert not any(name.startswith("EMG_MATRICE") for name in out)
    assert out["Info"]["emg_units"] == "mV" and "samples x channels" in out["Info"]["emg_layout"]
    amp = out["Info"]["amplifier"]
    assert amp["probes"] == ["IN1", "IN3"]
    assert amp["gain"].tolist() == [[4.0, 8.0]] and amp["bits"].tolist() == [[24.0, 16.0]]
    assert amp["adc_range_V"] == 4.8 and amp["input_range_mV"].tolist() == [[600.0, 9.375]]
    assert np.allclose(amp["lsb_uV"], [[0.1430, 0.2861]]) and np.allclose(amp["lsb_V"], [[0.1430e-6, 0.2861e-6]])
    # the stored factor gives the integer counts back
    first = 0
    for k, c in enumerate(counts):
        back = out["Data"][:, first:first + c.shape[1]] * 1e-3 / amp["lsb_V"][0, k]
        assert np.array_equal(np.round(back), c) and np.max(np.abs(back - c)) < 1e-2
        first += c.shape[1]
    # the factor is close to the formula of the manual, and is not adc_range / (gain * 2^bits)
    formula = amp["adc_range_V"] * np.array([2, 8]) / (amp["gain"][0] * 2 ** 24)
    assert np.allclose(amp["lsb_V"][0], formula, rtol=1e-3)
    assert not np.allclose(amp["lsb_V"][0], amp["adc_range_V"] / (amp["gain"][0] * 2 ** amp["bits"][0]), rtol=0.2)
    out_no_fsamp = build(cfg, recorded, SaveLayout(save_fsamp=False))
    assert "fsamp" not in out_no_fsamp and out_no_fsamp["SamplingFrequency"] == float(FS)


def test_per_probe_layouts():
    cfg, recorded, _counts = make_recording()
    reference = recorded.emg.astype(np.float64)
    out = build(cfg, recorded, LAB_PRESET)                                        # channels x samples, V
    assert "Data" not in out and out["fsamp"] == float(FS)
    assert out["EMG_MATRICE1"].shape == (64, N) and out["EMG_MATRICE2"].shape == (8, N)
    assert np.array_equal(out["EMG_MATRICE1"], reference[:, :64].T * 1e-3)
    assert np.array_equal(out["EMG_MATRICE2"], reference[:, 64:].T * 1e-3)
    assert all(out[f"EMG_MATRICE{k}"].size == 0 for k in range(3, 7)) and "EMG_MATRICE7" not in out
    assert out["Info"]["emg_units"] == "V" and out["gridname"] == ["GR08MM1305", cfg.probes[2].grid_name]
    assert np.array_equal(recorded.emg, make_recording()[1].emg)                  # the recording is not modified

    cell = build(cfg, recorded, SaveLayout(EMG_PER_PROBE, True, "V", wrap_in_cell=True))
    assert isinstance(cell["EMG_MATRICE1"], list) and len(cell["EMG_MATRICE1"]) == 1
    assert np.array_equal(cell["EMG_MATRICE1"][0], out["EMG_MATRICE1"])

    custom = build(cfg, recorded, SaveLayout(EMG_PER_PROBE, False, "mV"))         # samples x channels, mV
    assert np.array_equal(custom["EMG_MATRICE2"], reference[:, 64:])
    rows = build(cfg, recorded, SaveLayout(channels_in_rows=True, emg_units="V")) # Data, channels x samples, V
    assert rows["Data"].shape == (72, N) and np.array_equal(rows["Data"], reference.T * 1e-3)


def test_files_and_configuration(keep_folder=None):
    from scipy.io import loadmat
    cfg, recorded, _counts = make_recording()
    folder = keep_folder or tempfile.mkdtemp(prefix="novecento_layout_")
    layouts = {"default_layout": SaveLayout(), "lab_pipeline": LAB_PRESET,
               "lab_pipeline_cell": SaveLayout(EMG_PER_PROBE, True, "V", wrap_in_cell=True)}
    paths = {}
    for name, layout in layouts.items():
        paths[name], warnings = data_saver.save_recording(build(cfg, recorded, layout), folder, name, ".mat")
        assert not warnings
    default = loadmat(paths["default_layout"], struct_as_record=False)
    lab = loadmat(paths["lab_pipeline"], struct_as_record=False)
    cell = loadmat(paths["lab_pipeline_cell"], struct_as_record=False)
    assert lab["EMG_MATRICE1"].shape == (64, N) and lab["EMG_MATRICE3"].size == 0
    assert np.array_equal(lab["EMG_MATRICE2"], default["Data"][:, 64:].T * 1e-3)
    assert lab["fsamp"][0, 0] == default["SamplingFrequency"][0, 0] == FS
    assert cell["EMG_MATRICE1"].dtype == object and cell["EMG_MATRICE1"].shape == (1, 1)
    assert np.array_equal(cell["EMG_MATRICE1"][0, 0], lab["EMG_MATRICE1"])
    amp = lab["Info"][0, 0].amplifier[0, 0]
    assert amp.gain.tolist() == [[4, 8]] and amp.bits.tolist() == [[24, 16]] and amp.lsb_V.shape == (1, 2)

    # .pkl holds the same variables
    path, _ = data_saver.save_recording(build(cfg, recorded, LAB_PRESET), folder, "lab_pipeline", ".pkl")
    with open(path, "rb") as fh:
        assert np.array_equal(pickle.load(fh)["EMG_MATRICE1"], lab["EMG_MATRICE1"])

    # variables above the .mat limit are saved in single precision, whatever their name
    limit, data_saver.MAT_VARIABLE_LIMIT_BYTES = data_saver.MAT_VARIABLE_LIMIT_BYTES, 64 * N * 6
    try:
        path, warnings = data_saver.save_recording(build(cfg, recorded, layouts["lab_pipeline_cell"]),
                                                   folder, "single", ".mat")
        assert len(warnings) == 1 and warnings[0].startswith("EMG_MATRICE1 ")
        single = loadmat(path)
        assert single["EMG_MATRICE1"][0, 0].dtype == np.float32 and single["EMG_MATRICE2"][0, 0].dtype == np.float64
    finally:
        data_saver.MAT_VARIABLE_LIMIT_BYTES = limit

    # the layout travels with the configuration file; older files and bad values give the default
    cfg.save_layout = layouts["lab_pipeline_cell"]
    assert AcquisitionConfig.from_dict(cfg.to_dict()).save_layout == layouts["lab_pipeline_cell"]
    old = cfg.to_dict()
    del old["save_layout"]
    assert AcquisitionConfig.from_dict(old).save_layout == SaveLayout()
    assert SaveLayout(emg_variables="?", emg_units="kV") == SaveLayout()
    return paths


if __name__ == "__main__":
    test_default_layout_and_amplifier_info()
    print("PASSED test_default_layout_and_amplifier_info")
    test_per_probe_layouts()
    print("PASSED test_per_probe_layouts")
    kept = test_files_and_configuration(sys.argv[1] if len(sys.argv) > 1 else None)
    print("PASSED test_files_and_configuration")
    if len(sys.argv) > 1:
        print("files kept:", ", ".join(str(p) for p in kept.values()))
