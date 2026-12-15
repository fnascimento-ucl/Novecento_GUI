"""
Noise check (processing/noise_check.py) without device or GUI: signals of known
RMS go in chunk by chunk, the live value and the rest check must return the
same RMS per channel, with and without the band-pass filter.

Run from the project root:  python tests/test_noise_check.py
"""

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novecento_gui.config.acquisition_config import AcquisitionConfig  # noqa: E402
from novecento_gui.data.data_chunk import DataChunk, ProcessedChunk  # noqa: E402
from novecento_gui.processing.noise_check import NoiseMonitor, rms_from_sums  # noqa: E402

FS = 2000
CHUNK = 80                                           # samples per chunk (40 ms at 2 kHz)


def make_config():
    cfg = AcquisitionConfig(simulate=True, sampling_frequency=FS)
    cfg.probes[0].enabled, cfg.probes[0].probe_type_code = True, 5      # IN1: 64 channels
    cfg.probes[2].enabled, cfg.probes[2].probe_type_code = True, 1      # IN3: 8 channels
    assert [p.n_bio_channels for p in cfg.active_probes()] == [64, 8]
    return cfg


def make_signals(n_samples):
    """120 Hz sines (inside the 20-450 Hz band) of known RMS on top of a DC offset, in mV."""
    true_uv = {0: np.linspace(2, 40, 64), 2: np.linspace(5, 12, 8)}
    offset_mv = {0: 3.0, 2: -1.5}                    # must not count as noise
    t = np.arange(n_samples) / FS
    carrier = np.sqrt(2) * np.sin(2 * np.pi * 120 * t)[:, None]
    signals = {i: (carrier * true_uv[i][None, :] / 1000 + offset_mv[i]).astype(np.float32) for i in true_uv}
    return signals, true_uv


def feed(monitor, signals, start, stop):
    for s in range(start, stop, CHUNK):
        emg = {i: signals[i][s:s + CHUNK] for i in signals}
        chunk = DataChunk(FS, s, CHUNK, emg, np.zeros((CHUNK, 16), np.float32), np.zeros(CHUNK, np.uint8))
        monitor.process(ProcessedChunk(chunk, np.zeros(CHUNK, np.uint8)))


def test_rms_from_sums():
    x = np.array([[1.0, 5.0], [3.0, 5.0], [5.0, 5.0]])
    rms = rms_from_sums(3, x.sum(axis=0), (x * x).sum(axis=0))
    assert np.allclose(rms, x.std(axis=0)) and np.allclose(rms, [np.sqrt(8 / 3), 0.0])
    assert np.all(np.isnan(rms_from_sums(0, np.zeros(2), np.zeros(2))))


def test_live_value_and_rest_check():
    signals, true_uv = make_signals(12 * FS)
    for bandpass in (True, False):
        cfg = make_config()
        monitor = NoiseMonitor()
        monitor.bandpass_enabled = bandpass
        monitor.configure(cfg)
        finished = []
        monitor.rest_check_finished.connect(finished.append)

        feed(monitor, signals, 0, 2 * FS)                      # lets the filter settle
        live = monitor.live_rms_uv()
        assert monitor.start_rest_check(5.0) and monitor.rest_check_running
        feed(monitor, signals, 2 * FS, 4 * FS)
        assert abs(monitor.rest_check_progress - 0.4) < 1e-9
        feed(monitor, signals, 4 * FS, 8 * FS)                 # the check ends after 5 s, not 6 s
        assert len(finished) == 1 and not monitor.rest_check_running
        result = finished[0]
        assert monitor.last_result is result and abs(result.duration_s - 5.0) < 1e-9
        assert result.bandpass_hz == (monitor.BANDPASS_HZ if bandpass else None)
        for i, expected in true_uv.items():
            assert np.max(np.abs(result.rms_uv()[i] / expected - 1)) < 0.01, (bandpass, i)
            assert np.max(np.abs(live[i] / expected - 1)) < 0.01, (bandpass, i)

        # structure saved in Info.noise_check
        saved = monitor.saved_result()
        assert saved["probes"] == ["IN1", "IN3"]
        assert saved["rms_uV"][0].shape == (1, 64) and saved["rms_uV"][1].shape == (1, 8)
        monitor.save_with_recordings = False
        assert monitor.saved_result() is None

        # the result survives a new streaming start with the same probes, not a change of grid
        monitor.configure(cfg)
        assert monitor.last_result is result
        cfg.probes[0].grid_name = "GR08MM1305"
        monitor.configure(cfg)
        assert monitor.last_result is None

        # a cancelled check leaves no result
        monitor.start_rest_check(5.0)
        feed(monitor, signals, 8 * FS, 9 * FS)
        monitor.cancel_rest_check()
        assert not monitor.rest_check_running and monitor.last_result is None


if __name__ == "__main__":
    test_rms_from_sums()
    print("PASSED test_rms_from_sums")
    test_live_value_and_rest_check()
    print("PASSED test_live_value_and_rest_check")
