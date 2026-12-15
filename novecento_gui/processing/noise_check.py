"""
noise_check.py
==============

Per-channel noise level of the EMG probes.

The "noise" of a channel is its RMS amplitude in microvolts after removing the
mean. It is only noise while the muscle is relaxed: during a contraction the
same number is the EMG amplitude.

Two measurements, both on the full-rate signal (never on the decimated copy
used for display):

* live value  : RMS over the last LIVE_WINDOW_S seconds, updated at every chunk
                (live_rms_uv).
* rest check  : RMS over a fixed duration started by the user while the subject
                relaxes (start_rest_check). The result is emitted by
                rest_check_finished and kept in ``last_result`` until the probes
                change, so that it can be shown again and saved with the
                recordings (Info.noise_check, see data/data_saver.py).

By default the signal is band-pass filtered (20-450 Hz, causal) before the
measurement, so that the value is the noise inside the EMG band. Power-line
interference (50/60 Hz) is NOT removed: it is part of the noise.

Only running sums are kept (no raw data), so the memory use does not depend on
the duration or on the sampling frequency.

Called by: core/acquisition_controller (configure, process, saved_result)
           gui/noise_check_tab.py      (start / cancel, live values, result, threshold)
           gui/streaming_tab.py        (live values beside the traces)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
from PyQt5 import QtCore

from ..config.acquisition_config import AcquisitionConfig
from ..data.data_chunk import ProcessedChunk
from . import filters

MV_TO_UV = 1000.0
DEFAULT_THRESHOLD_UV = 15.0


def format_uv(value: float) -> str:
    """Text of an RMS value in microvolts: '12.3' below 100, '123' above, '-' without a value.

    Called by: gui/noise_check_tab.py, gui/streaming_tab.py
    """
    if not np.isfinite(value):
        return "-"
    return f"{value:.1f}" if value < 99.95 else f"{value:.0f}"


def rms_from_sums(n: int, total: np.ndarray, total_squares: np.ndarray) -> np.ndarray:
    """RMS around the mean (= standard deviation) from running sums, per channel.

    n             : number of samples
    total         : (n_channels,) sum of the samples
    total_squares : (n_channels,) sum of the squared samples
    Returns NaN for every channel when n is 0.
    """
    if n <= 0:
        return np.full(np.shape(total), np.nan)
    mean = total / n
    return np.sqrt(np.maximum(total_squares / n - mean * mean, 0.0))


@dataclass
class ProbeNoise:
    """Rest-check result of one probe."""
    input_index: int
    name: str                 # 'IN1' ... 'IN10'
    label: str                # label used in the plots, e.g. 'IN1 - TA (GR08MM1305)'
    grid_name: str
    rms_uv: np.ndarray        # (n_channels,) RMS in microvolts, channel 1 first


@dataclass
class NoiseCheckResult:
    """Result of one rest check (emitted by NoiseMonitor.rest_check_finished)."""
    start_datetime: datetime
    duration_s: float
    sampling_frequency: int
    bandpass_hz: tuple | None                     # (low, high) or None when not filtered
    probes: list[ProbeNoise] = field(default_factory=list)

    def rms_uv(self) -> dict[int, np.ndarray]:
        """input index -> (n_channels,) RMS in microvolts."""
        return {p.input_index: p.rms_uv for p in self.probes}

    def to_dict(self) -> dict:
        """Structure saved in Info.noise_check of the recordings (data/data_saver.py)."""
        return {
            "date": self.start_datetime.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_s": float(self.duration_s),
            "bandpass_hz": np.asarray(self.bandpass_hz, dtype=np.float64).reshape(1, -1)
            if self.bandpass_hz else np.zeros((0, 0)),
            "units": "uV RMS (mean removed), one cell per grid, channels in recording order",
            "probes": [p.name for p in self.probes],
            "rms_uV": [np.asarray(p.rms_uv, dtype=np.float64).reshape(1, -1) for p in self.probes],
        }


class _RunningSums:
    """Sum and sum of squares of every channel of one probe."""

    def __init__(self, n_channels: int):
        self.n = 0
        self.total = np.zeros(n_channels)
        self.total_squares = np.zeros(n_channels)

    def add(self, samples: np.ndarray) -> None:
        samples = samples.astype(np.float64, copy=False)
        self.n += samples.shape[0]
        self.total += samples.sum(axis=0)
        self.total_squares += np.einsum("ij,ij->j", samples, samples)

    def rms(self) -> np.ndarray:
        return rms_from_sums(self.n, self.total, self.total_squares)


class NoiseMonitor(QtCore.QObject):
    """Live RMS and rest check of every EMG channel."""

    rest_check_finished = QtCore.pyqtSignal(object)     # NoiseCheckResult
    rest_check_cancelled = QtCore.pyqtSignal()

    LIVE_WINDOW_S = 1.0
    BANDPASS_HZ = (20.0, 450.0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fs = 2000
        self.bandpass_enabled = True
        self.save_with_recordings = True       # 'Save with the recordings' tick box of the tab
        # Channels above this RMS are flagged in the Noise check tab and beside the traces
        # of the Streaming tab (set in the Noise check tab)
        self.threshold_uv = DEFAULT_THRESHOLD_UV
        self.last_result: NoiseCheckResult | None = None
        self._probes: list = []                # active ProbeConfig, in recording order
        self._signature = None                 # what must stay the same to keep last_result
        self._filters: dict = {}               # input index -> CausalFilter
        self._live: dict = {}                  # input index -> deque of (n, sum, sum of squares)
        self._check: dict | None = None        # running rest check

    # -- configuration -------------------------------------------------------
    def configure(self, config: AcquisitionConfig) -> None:
        """New configuration (called before every streaming start).

        The last rest check is kept only if the probes and their settings did
        not change. Called by: core/acquisition_controller.set_configuration
        """
        self.cancel_rest_check()
        self.fs = int(config.sampling_frequency)
        self._probes = list(config.active_probes())
        signature = (self.fs, tuple((p.input_index, p.n_bio_channels, p.grid_name, p.gain_code,
                                     p.high_resolution, p.high_pass_filter, p.detection_mode)
                                    for p in self._probes))
        if signature != self._signature:
            self.last_result = None
        self._signature = signature
        self.reset()

    def set_bandpass(self, enabled: bool) -> None:
        """Measure inside the EMG band (True) or on the raw signal (False)."""
        if bool(enabled) != self.bandpass_enabled:
            self.cancel_rest_check()
            self.bandpass_enabled = bool(enabled)
            self.reset()

    def reset(self) -> None:
        """Clear the filter states and the live values."""
        self._filters, self._live = {}, {}
        sos = filters.design_bandpass(self.fs, *self.BANDPASS_HZ) if self.bandpass_enabled else None
        for probe in self._probes:
            if sos is not None:
                self._filters[probe.input_index] = filters.CausalFilter(sos, probe.n_bio_channels)
            self._live[probe.input_index] = deque()

    # -- rest check ------------------------------------------------------------
    @property
    def rest_check_running(self) -> bool:
        return self._check is not None

    @property
    def rest_check_progress(self) -> float:
        """0 ... 1 while a rest check is running, 0 otherwise."""
        if self._check is None:
            return 0.0
        return min(1.0, self._check["n"] / self._check["target"])

    def start_rest_check(self, duration_s: float) -> bool:
        """Measure the next ``duration_s`` seconds (starts with the next chunk)."""
        if not self._probes or duration_s <= 0:
            return False
        self._check = {
            "target": max(1, int(round(duration_s * self.fs))),
            "n": 0,
            "start": datetime.now(),
            "sums": {p.input_index: _RunningSums(p.n_bio_channels) for p in self._probes},
        }
        return True

    def cancel_rest_check(self) -> None:
        if self._check is not None:
            self._check = None
            self.rest_check_cancelled.emit()

    def saved_result(self) -> dict | None:
        """Last rest check as a dictionary for the output file, or None.

        Called by: core/acquisition_controller._save_recording
        """
        if self.last_result is None or not self.save_with_recordings:
            return None
        return self.last_result.to_dict()

    # -- data ------------------------------------------------------------------
    def process(self, processed: ProcessedChunk) -> None:
        """Update the live values and the running rest check with one chunk.

        Called by: core/acquisition_controller._on_chunk_received
        """
        n = processed.n_samples
        if n == 0 or not self._probes:
            return
        take = 0 if self._check is None else min(n, self._check["target"] - self._check["n"])
        max_live = int(round(self.LIVE_WINDOW_S * self.fs))
        for probe in self._probes:
            idx = probe.input_index
            emg = processed.chunk.emg.get(idx)
            if emg is None or idx not in self._live:
                continue
            data = self._filters[idx].process(emg) if idx in self._filters else emg
            data = np.asarray(data, dtype=np.float64)
            # Live window: per-chunk sums, oldest chunks dropped once the window is full
            window = self._live[idx]
            window.append((n, data.sum(axis=0), np.einsum("ij,ij->j", data, data)))
            while len(window) > 1 and sum(item[0] for item in window) - window[0][0] >= max_live:
                window.popleft()
            if take > 0:
                self._check["sums"][idx].add(data[:take])
        if take > 0:
            self._check["n"] += take
            if self._check["n"] >= self._check["target"]:
                self._finish_rest_check()

    def live_rms_uv(self) -> dict[int, np.ndarray]:
        """input index -> (n_channels,) RMS of the last LIVE_WINDOW_S seconds, in microvolts.

        NaN while no data have been received.
        """
        values = {}
        for probe in self._probes:
            window = self._live.get(probe.input_index)
            if not window:
                values[probe.input_index] = np.full(probe.n_bio_channels, np.nan)
                continue
            n = sum(item[0] for item in window)
            total = np.sum([item[1] for item in window], axis=0)
            total_squares = np.sum([item[2] for item in window], axis=0)
            values[probe.input_index] = rms_from_sums(n, total, total_squares) * MV_TO_UV
        return values

    def _finish_rest_check(self) -> None:
        check, self._check = self._check, None
        result = NoiseCheckResult(
            start_datetime=check["start"],
            duration_s=check["n"] / float(self.fs),
            sampling_frequency=self.fs,
            bandpass_hz=self.BANDPASS_HZ if self.bandpass_enabled else None,
            probes=[ProbeNoise(p.input_index, p.name, p.display_label, p.grid_name,
                               check["sums"][p.input_index].rms() * MV_TO_UV) for p in self._probes])
        self.last_result = result
        self.rest_check_finished.emit(result)
