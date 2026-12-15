"""
force_processing.py
===================

Everything related to the force signal used for visual feedback:

* Offset removal      : offset measured as the mean during a rest period, or typed in.
* MVC normalisation   : force_norm[%MVC] = 100 * (force - offset) / MVC
* MVC measurement     : "Record MVC" -> during N seconds (default 5 s) the maximum of
                        the offset-removed force (smoothed with a 50 ms moving
                        average to reject spikes) is stored as MVC.
* Target trajectory   : four shapes (TARGET_SHAPES), all repeatable:
                          trapezoid      rest -> ramp up -> plateau -> ramp down -> rest
                          triangle       the same without plateau
                          straight line  a constant level for a given duration
                          noise          rest -> ramp up -> steady -> random fluctuations around
                                         the level -> steady -> ramp down -> rest.
                                         Same construction as the lab's MATLAB feedback tool
                                         (feedback_SKILL_MSCA_SESSION_v2.m, "Noise"), and the
                                         same random numbers: a given seed draws the same target
                                         in both programs (see processing/matlab_random.py).

The time base is the *sample counter* of the stream, not the PC clock, so the
target saved in the file is exactly aligned with the recorded force.

Classes / functions and their callers
-------------------------------------
TrajectoryParameters, build_trajectory_breakpoints -> gui/force_feedback_tab.py (preview)
MATLAB_NOISE_SETTINGS                              -> gui/force_feedback_tab.py (preset list)
ForceProcessor                                     -> core/acquisition_controller.py
                                                      (process() for every chunk)
                                                      gui/force_feedback_tab.py (buttons)
(TrapezoidParameters and build_trapezoid_breakpoints are the previous names, kept.)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache

import numpy as np
from PyQt5 import QtCore
from scipy import signal

from .matlab_random import MAX_SEED, matlab_randn


# ===========================================================================
# Target trajectories
# ===========================================================================
SHAPE_TRAPEZOID = "trapezoid"
SHAPE_TRIANGLE = "triangle"
SHAPE_LINE = "line"
SHAPE_NOISE = "noise"
TARGET_SHAPES = {                      # value -> text shown in the Force feedback tab
    SHAPE_TRAPEZOID: "Trapezoid",
    SHAPE_TRIANGLE: "Triangle",
    SHAPE_LINE: "Straight line",
    SHAPE_NOISE: "Noise (random fluctuations)",
}

# The noise target is built on a 100 Hz grid, as in the MATLAB tool (fcinput = 100).
# The cut-off of its filter and its random numbers are tied to this rate, so changing
# it would change every target. Between grid points the target is a straight line.
NOISE_RATE_HZ = 100
NOISE_FILTER_ORDER = 3                 # Butterworth low-pass, applied forwards and backwards
NOISE_MAX_CUTOFF_HZ = 0.45 * NOISE_RATE_HZ

# The two noise settings built into the MATLAB tool (its "Noise" type, parameter 1 or 2:
# [bias, frequency, standard deviation, duration, slope, randomization] = [5 1 1 30 5 3]
# and [10 1.5 1 30 5 8]). The ramp time is bias / slope.
MATLAB_NOISE_SETTINGS = {
    "MATLAB tool 1:  5 %MVC, 1 Hz, seed 3": dict(target_level=5.0, noise_cutoff_hz=1.0, noise_sd=1.0,
                                                 noise_duration_s=30.0, ramp_s=1.0, noise_hold_s=1.0,
                                                 noise_seed=3),
    "MATLAB tool 2: 10 %MVC, 1.5 Hz, seed 8": dict(target_level=10.0, noise_cutoff_hz=1.5, noise_sd=1.0,
                                                   noise_duration_s=30.0, ramp_s=2.0, noise_hold_s=1.0,
                                                   noise_seed=8),
}


@dataclass
class TrajectoryParameters:
    """Parameters of the force target (times in seconds, levels in %MVC).

    The fields a shape does not use are set to 0 (see __post_init__), so the saved
    parameters describe the target that was actually shown.
    """
    target_level: float = 20.0      # plateau level / level of the line / mean level of the noise, %MVC
    rest_start_s: float = 5.0       # rest before the ramp
    ramp_up_s: float = 5.0          # time to go from 0 to target
    plateau_s: float = 10.0         # time at target (trapezoid); duration of the straight line
    ramp_down_s: float = 5.0        # time to go back to 0
    rest_end_s: float = 5.0         # rest at the end
    repetitions: int = 1            # number of consecutive targets
    shape: str = SHAPE_TRAPEZOID    # one of TARGET_SHAPES
    # Noise only
    noise_sd: float = 1.0           # standard deviation of the fluctuations, %MVC
    noise_cutoff_hz: float = 1.5    # low-pass cut-off: lower = slower, smoother fluctuations
    noise_duration_s: float = 30.0  # duration of the fluctuating part
    noise_hold_s: float = 1.0       # steady level before and after the fluctuations
    noise_seed: int = 8             # same seed = same fluctuations (also in the MATLAB tool)

    def __post_init__(self) -> None:
        if self.shape not in TARGET_SHAPES:
            self.shape = SHAPE_TRAPEZOID
        if self.shape == SHAPE_TRIANGLE:
            self.plateau_s = 0.0
        elif self.shape == SHAPE_LINE:
            self.rest_start_s = self.ramp_up_s = self.ramp_down_s = self.rest_end_s = 0.0
        elif self.shape == SHAPE_NOISE:
            self.plateau_s = 0.0
            self.noise_sd = max(0.0, float(self.noise_sd))
            self.noise_cutoff_hz = min(max(0.01, float(self.noise_cutoff_hz)), NOISE_MAX_CUTOFF_HZ)
            self.noise_duration_s = max(0.1, float(self.noise_duration_s))
            self.noise_hold_s = max(0.0, float(self.noise_hold_s))
            self.noise_seed = min(max(0, int(self.noise_seed)), MAX_SEED)

    @property
    def single_duration_s(self) -> float:
        if self.shape == SHAPE_NOISE:
            return (max(0.0, self.rest_start_s) + sum(_noise_sample_counts(self)) / NOISE_RATE_HZ
                    + max(0.0, self.rest_end_s))
        return self.rest_start_s + self.ramp_up_s + self.plateau_s + self.ramp_down_s + self.rest_end_s

    @property
    def total_duration_s(self) -> float:
        return self.single_duration_s * max(1, int(self.repetitions))

    def to_dict(self) -> dict:
        """Saved in the file (AUXchannels.force{1}.trajectory_parameters)."""
        values = asdict(self)
        if self.shape == SHAPE_NOISE:
            values["noise_rate_hz"] = NOISE_RATE_HZ
        else:
            values = {key: value for key, value in values.items() if not key.startswith("noise_")}
        return values


TrapezoidParameters = TrajectoryParameters      # previous name


# -- noise target -----------------------------------------------------------
@lru_cache(maxsize=16)
def _unit_noise(cutoff_hz: float, duration_s: float, seed: int) -> np.ndarray:
    """Low-pass filtered random numbers with standard deviation 1, on the 100 Hz grid.

    The same operations as the MATLAB tool (fc = 100):

        rng(seed);
        [B, A] = butter(3, cutoff*2/fc);
        NOISE = filtfilt(B, A, randn(1, (duration+2)*fc));
        NOISE = NOISE / std(NOISE);
        NOISE = NOISE(fc+3 : end-fc);         % duration*fc - 2 samples

    One extra second is generated at each end and discarded, so the edges of the
    filter are not in the target. Kept in a small cache: the target is asked for
    at every chunk of data and at every redraw of the preview.
    """
    fs = NOISE_RATE_HZ
    n = int(round((duration_s + 2.0) * fs))
    b, a = signal.butter(NOISE_FILTER_ORDER, cutoff_hz * 2.0 / fs)
    # padlen as in MATLAB's filtfilt (SciPy's default is longer and gives other edges)
    noise = signal.filtfilt(b, a, matlab_randn(seed, n), padtype="odd", padlen=3 * (max(len(a), len(b)) - 1))
    noise = noise / np.std(noise, ddof=1)
    noise = noise[fs + 2:n - fs]
    noise.setflags(write=False)
    return noise


def _noise_sample_counts(params: TrajectoryParameters) -> tuple[int, int, int, int, int]:
    """Samples (100 Hz) of: ramp up, steady, fluctuations, steady, ramp down."""
    fs = NOISE_RATE_HZ
    n_up = int(round(max(0.0, params.ramp_up_s) * fs))
    n_down = int(round(max(0.0, params.ramp_down_s) * fs))
    n_hold = int(round(max(0.0, params.noise_hold_s) * fs))
    n_noise = int(round((params.noise_duration_s + 2.0) * fs)) - 2 * fs - 2
    return n_up, n_hold, max(0, n_noise), n_hold, n_down


def _noise_contraction(params: TrajectoryParameters) -> np.ndarray:
    """Target (%MVC) on the 100 Hz grid, from the first ramp sample to the last one.

    MATLAB tool:  PIECE = bias*triang(DUR)';   (DUR = 2 * ramp samples)
                  [PIECE(1:end/2), bias*ones(1,fc), bias + sd*NOISE, bias*ones(1,fc), PIECE(end/2+1:end)]
    """
    n_up, n_hold, _, _, n_down = _noise_sample_counts(params)
    level = params.target_level

    def ramp(n: int) -> np.ndarray:
        """First half of level*triang(2n): level * (1, 3, 5, ...) / (2n)."""
        return level * (2.0 * np.arange(1, n + 1) - 1.0) / (2.0 * n) if n else np.empty(0)

    hold = np.full(n_hold, level)
    fluctuations = level + params.noise_sd * _unit_noise(float(params.noise_cutoff_hz),
                                                         float(params.noise_duration_s), int(params.noise_seed))
    return np.concatenate([ramp(n_up), hold, fluctuations, hold, ramp(n_down)[::-1]])


def _noise_breakpoints(params: TrajectoryParameters) -> tuple[np.ndarray, np.ndarray]:
    """Breakpoints of the noise target: one per 10 ms during the contraction, 0 in the rests."""
    dt = 1.0 / NOISE_RATE_HZ
    values = _noise_contraction(params)
    rest_start, rest_end = max(0.0, params.rest_start_s), max(0.0, params.rest_end_s)
    times, levels = [], []
    if rest_start > 0:
        times.append(np.array([0.0]) if rest_start <= dt else np.array([0.0, rest_start - dt]))
        levels.append(np.zeros(times[-1].size))
    times.append(rest_start + np.arange(values.size) * dt)
    levels.append(values)
    contraction_end = rest_start + values.size * dt          # first sample back at 0
    times.append(np.array([contraction_end]) if rest_end <= 0 else np.array([contraction_end,
                                                                             contraction_end + rest_end]))
    levels.append(np.zeros(times[-1].size))
    one_t, one_y = np.concatenate(times), np.concatenate(levels)
    repetitions = max(1, int(params.repetitions))
    single = params.single_duration_s
    return (np.concatenate([one_t + k * single for k in range(repetitions)]),
            np.tile(one_y, repetitions))


# -- all shapes -------------------------------------------------------------
def build_trajectory_breakpoints(params: TrajectoryParameters) -> tuple[np.ndarray, np.ndarray]:
    """Return (time, level) breakpoints of the full trajectory.

    The trajectory between breakpoints is linear, so it can be evaluated at any
    time with np.interp (see trajectory_values). Equivalent to Matlab
    fcn_get_force_profile_v01.m but without rounding problems.
    """
    if params.shape == SHAPE_NOISE:
        return _noise_breakpoints(params)
    times, levels = [0.0], [0.0 if params.shape != SHAPE_LINE else params.target_level]
    t = 0.0
    for _ in range(max(1, int(params.repetitions))):
        for duration, level in ((params.rest_start_s, 0.0),
                                (params.ramp_up_s, params.target_level),
                                (params.plateau_s, params.target_level),
                                (params.ramp_down_s, 0.0),
                                (params.rest_end_s, 0.0)):
            if params.shape == SHAPE_LINE:
                level = params.target_level              # no rest, no ramp: the level all along
            t += max(0.0, duration)
            times.append(t)
            levels.append(level)
    return np.asarray(times), np.asarray(levels)


build_trapezoid_breakpoints = build_trajectory_breakpoints      # previous name


def trajectory_values(params: TrajectoryParameters, time_s: np.ndarray) -> np.ndarray:
    """Target level (%MVC) at the given times (s from trajectory start). NaN outside."""
    bp_t, bp_y = build_trajectory_breakpoints(params)
    values = np.interp(time_s, bp_t, bp_y)
    values[(time_s < 0) | (time_s > bp_t[-1])] = np.nan
    return values


# ===========================================================================
# Force processor
# ===========================================================================
class ForceProcessor(QtCore.QObject):
    """Online force processing. Lives in the main thread.

    Signals
    -------
    offset_measured(float)   -> force_feedback_tab updates the offset box
    mvc_measured(float)      -> force_feedback_tab updates the MVC box
    measurement_progress(str, float)  -> ('offset'|'mvc', remaining seconds) for the countdown
    trajectory_started(float) / trajectory_finished()  -> tab + feedback window
    """

    offset_measured = QtCore.pyqtSignal(float)
    mvc_measured = QtCore.pyqtSignal(float)
    measurement_progress = QtCore.pyqtSignal(str, float)
    trajectory_started = QtCore.pyqtSignal(float)
    trajectory_finished = QtCore.pyqtSignal()

    SMOOTHING_WINDOW_S = 0.05     # moving average used for the MVC peak

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sampling_frequency = 2000
        self.offset = 0.0
        self.mvc = 0.0                       # in the force unit, offset removed; 0 = not set
        self.invert_polarity = False
        # measurement state
        self._measuring = None               # None | 'offset' | 'mvc'
        self._measure_samples_needed = 0
        self._measure_buffer: list[np.ndarray] = []
        # trajectory state
        self.trajectory: TrajectoryParameters | None = None
        self.last_trajectory: TrajectoryParameters | None = None
        self._trajectory_pending = False
        self._trajectory_start_index = 0
        self.trajectory_was_used = False     # True if a trajectory ran during the session

    # -- configuration -------------------------------------------------------
    def set_sampling_frequency(self, fs: int) -> None:
        self.sampling_frequency = int(fs)

    @property
    def is_normalized(self) -> bool:
        """True once a valid MVC is available (output in %MVC)."""
        return self.mvc > 0

    @property
    def output_unit(self) -> str:
        return "%MVC" if self.is_normalized else "offset removed"

    # -- measurements --------------------------------------------------------
    def start_offset_measurement(self, duration_s: float = 1.0) -> None:
        """Average the raw force for ``duration_s`` -> new offset (subject at rest)."""
        self._start_measurement("offset", duration_s)

    def start_mvc_measurement(self, duration_s: float = 5.0) -> None:
        """Track the maximum offset-removed force for ``duration_s`` -> new MVC."""
        self._start_measurement("mvc", duration_s)

    def _start_measurement(self, kind: str, duration_s: float) -> None:
        self._measuring = kind
        self._measure_samples_needed = int(round(duration_s * self.sampling_frequency))
        self._measure_buffer = []

    def cancel_measurement(self) -> None:
        self._measuring = None
        self._measure_buffer = []

    @property
    def measuring(self) -> str | None:
        return self._measuring

    def _update_measurement(self, raw: np.ndarray) -> None:
        """Feed samples to the running measurement; finish it when enough samples."""
        self._measure_buffer.append(raw.copy())
        collected = sum(b.size for b in self._measure_buffer)
        remaining = max(0, self._measure_samples_needed - collected) / self.sampling_frequency
        self.measurement_progress.emit(self._measuring, remaining)
        if collected < self._measure_samples_needed:
            return
        values = np.concatenate(self._measure_buffer)[:self._measure_samples_needed]
        kind = self._measuring
        self._measuring = None
        self._measure_buffer = []
        if kind == "offset":
            self.offset = float(np.mean(values))
            self.offset_measured.emit(self.offset)
        else:
            corrected = self._signed(values) - self._signed_offset()
            window = max(1, int(self.SMOOTHING_WINDOW_S * self.sampling_frequency))
            smoothed = np.convolve(corrected, np.ones(window) / window, mode="valid") \
                if corrected.size >= window else corrected
            self.mvc = float(np.max(smoothed))
            self.mvc_measured.emit(self.mvc)

    # -- trajectory ----------------------------------------------------------
    def start_trajectory(self, params: TrajectoryParameters) -> None:
        """Arm the trajectory; it starts with the next received sample.

        Called by: force_feedback_tab (Start trajectory button), possibly together
        with AcquisitionController.start_recording so both begin on the same sample.
        """
        self.trajectory = params
        self.last_trajectory = params        # kept after it finishes (saved in the file)
        self._trajectory_pending = True
        self.trajectory_was_used = True

    def stop_trajectory(self) -> None:
        if self.trajectory is not None:
            self.trajectory = None
            self._trajectory_pending = False
            self.trajectory_finished.emit()

    @property
    def trajectory_running(self) -> bool:
        return self.trajectory is not None

    @property
    def trajectory_start_index(self) -> int:
        return self._trajectory_start_index

    def _target_for_chunk(self, first_index: int, n: int) -> np.ndarray:
        """Target (%MVC) for each sample of the chunk (NaN when no trajectory)."""
        if self.trajectory is None:
            return np.full(n, np.nan)
        if self._trajectory_pending:
            self._trajectory_pending = False
            self._trajectory_start_index = first_index
            self.trajectory_started.emit(self.trajectory.total_duration_s)
        t = (first_index + np.arange(n) - self._trajectory_start_index) / self.sampling_frequency
        target = trajectory_values(self.trajectory, t)
        if t[-1] >= self.trajectory.total_duration_s:
            self.trajectory = None
            self.trajectory_finished.emit()
        return target

    # -- main entry point ----------------------------------------------------
    def _signed(self, values: np.ndarray) -> np.ndarray:
        return -values if self.invert_polarity else values

    def _signed_offset(self) -> float:
        return -self.offset if self.invert_polarity else self.offset

    def normalize(self, raw: np.ndarray) -> np.ndarray:
        """Offset removal (+ polarity) and, if MVC is known, scaling to %MVC."""
        corrected = self._signed(raw) - self._signed_offset()
        if self.mvc > 0:
            return 100.0 * corrected / self.mvc
        return corrected

    def process(self, raw: np.ndarray, first_sample_index: int) -> tuple[np.ndarray, np.ndarray]:
        """Process one chunk of raw force. Returns (normalized, target).

        Called by: core/acquisition_controller._on_chunk_received
        """
        if self._measuring is not None:
            self._update_measurement(raw)
        normalized = self.normalize(raw).astype(np.float64)
        target = self._target_for_chunk(first_sample_index, raw.size)
        return normalized, target
