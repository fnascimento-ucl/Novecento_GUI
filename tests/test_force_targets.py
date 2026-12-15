"""
test_force_targets.py
=====================

Target trajectories of processing/force_processing.py:

* trapezoid          unchanged (the breakpoints the program has always produced)
* triangle, line     the settings they do not use are ignored
* noise              same target as the lab's MATLAB feedback tool
                     (feedback_SKILL_MSCA_SESSION_v2.m). The reference numbers below were
                     produced in MATLAB R2026b by the lines of that tool for its two
                     built-in settings, with a 40 s window; index = sample at 100 Hz.

Run:  python tests/test_force_targets.py     (or with pytest)
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novecento_gui.processing.force_processing import (MATLAB_NOISE_SETTINGS, NOISE_RATE_HZ,  # noqa: E402
                                                       ForceProcessor, TrajectoryParameters,
                                                       TrapezoidParameters, build_trajectory_breakpoints,
                                                       build_trapezoid_breakpoints, trajectory_values)

# FEEDBACK(index + 1) of the MATLAB tool, window T = 40 s (4000 samples).
MATLAB_FEEDBACK = {
    "MATLAB tool 1:  5 %MVC, 1 Hz, seed 3": {
        200: 0.0, 301: 0.025, 400: 4.975, 500: 5.0, 601: 4.050865280893227, 602: 4.012226039635802,
        1000: 4.309213782104995, 2000: 3.568141198815413, 3000: 4.885980691472623, 3598: 5.0, 3599: 4.975,
        3798: 0.0},
    "MATLAB tool 2: 10 %MVC, 1.5 Hz, seed 8": {
        200: 0.0, 201: 0.025, 301: 5.0249999999999995, 400: 9.975000000000001, 500: 10.0,
        601: 10.61192842660076, 602: 10.696300372063622, 1000: 10.619437418161148, 2000: 10.012588714776163,
        3000: 9.130562844452248, 3598: 10.0, 3599: 9.975000000000001, 3798: 0.025, 3799: 0.0},
}
FIRST_RAMP_SAMPLE = {"MATLAB tool 1:  5 %MVC, 1 Hz, seed 3": 301, "MATLAB tool 2: 10 %MVC, 1.5 Hz, seed 8": 201}


def noise_parameters(name: str, rest_s: float) -> TrajectoryParameters:
    setting = MATLAB_NOISE_SETTINGS[name]
    return TrajectoryParameters(
        target_level=setting["target_level"], rest_start_s=rest_s, ramp_up_s=setting["ramp_s"],
        ramp_down_s=setting["ramp_s"], rest_end_s=rest_s, shape="noise", noise_sd=setting["noise_sd"],
        noise_cutoff_hz=setting["noise_cutoff_hz"], noise_duration_s=setting["noise_duration_s"],
        noise_hold_s=setting["noise_hold_s"], noise_seed=setting["noise_seed"])


def test_trapezoid_is_unchanged():
    params = TrapezoidParameters(20, 0.5, 1.0, 2.0, 1.5, 0.5, 2)            # the previous name still works
    assert params.shape == "trapezoid" and TrapezoidParameters is TrajectoryParameters
    t, y = build_trapezoid_breakpoints(params)
    assert t.tolist() == [0, 0.5, 1.5, 3.5, 5.0, 5.5, 6.0, 7.0, 9.0, 10.5, 11.0]
    assert y.tolist() == [0, 0, 20, 20, 0, 0, 0, 20, 20, 0, 0]
    assert params.single_duration_s == 5.5 and params.total_duration_s == 11.0
    saved = params.to_dict()
    assert saved == {"target_level": 20, "rest_start_s": 0.5, "ramp_up_s": 1.0, "plateau_s": 2.0,
                     "ramp_down_s": 1.5, "rest_end_s": 0.5, "repetitions": 2, "shape": "trapezoid"}
    values = trajectory_values(params, np.array([-0.1, 0.0, 1.0, 2.0, 4.25, 11.0, 11.1]))
    assert np.isnan(values[0]) and np.isnan(values[-1])
    assert values[1:-1].tolist() == [0.0, 10.0, 20.0, 10.0, 0.0]


def test_triangle_and_line():
    triangle = TrajectoryParameters(30, 2, 5, 10, 5, 2, shape="triangle")
    assert triangle.plateau_s == 0 and triangle.total_duration_s == 14.0
    t = np.arange(0, 14.0001, 0.5)
    values = trajectory_values(triangle, t)
    assert values.max() == 30.0 and np.sum(values == 30.0) == 1 and values[t == 7.0][0] == 30.0
    assert values[t == 2.0][0] == 0.0 and values[t == 4.5][0] == 15.0 and values[t == 12.0][0] == 0.0

    line = TrajectoryParameters(12, 2, 5, 8, 5, 2, shape="line")
    assert (line.rest_start_s, line.ramp_up_s, line.ramp_down_s, line.rest_end_s) == (0, 0, 0, 0)
    assert line.total_duration_s == 8.0
    values = trajectory_values(line, np.array([0.0, 0.001, 4.0, 8.0, 8.001]))
    assert values[:4].tolist() == [12.0, 12.0, 12.0, 12.0] and np.isnan(values[4])
    assert "noise_seed" not in line.to_dict() and line.to_dict()["shape"] == "line"

    assert TrajectoryParameters(shape="something else").shape == "trapezoid"


def test_noise_target_is_the_matlab_tool_target():
    for name, reference in MATLAB_FEEDBACK.items():
        rest = FIRST_RAMP_SAMPLE[name] / NOISE_RATE_HZ                     # zeros of the 40 s MATLAB window
        params = noise_parameters(name, rest)
        assert abs(params.total_duration_s - 40.0) < 1e-9, params.total_duration_s
        for index, value in reference.items():
            mine = float(trajectory_values(params, np.array([index / NOISE_RATE_HZ]))[0])
            assert abs(mine - value) < 1e-9, (name, index, mine, value)


def test_noise_target_structure():
    name = "MATLAB tool 2: 10 %MVC, 1.5 Hz, seed 8"
    params = noise_parameters(name, 3.0)
    t, y = build_trajectory_breakpoints(params)
    assert np.all(np.diff(t) >= 0) and t[0] == 0 and abs(t[-1] - params.total_duration_s) < 1e-9
    # 3 s rest, 2 s ramp, 1 s steady, 30 s - 2 samples of fluctuations, 1 s steady, 2 s ramp, 3 s rest
    assert abs(params.single_duration_s - (3 + 2 + 1 + 29.98 + 1 + 2 + 3)) < 1e-9
    grid = 3.0 + np.arange(3598) / NOISE_RATE_HZ
    values = trajectory_values(params, grid)
    assert np.allclose(values[:200], 10.0 * (2 * np.arange(1, 201) - 1) / 400)       # ramp up
    assert np.allclose(values[200:300], 10.0) and np.allclose(values[3298:3398], 10.0)   # steady parts
    assert np.allclose(values[3398:], values[:200][::-1])                              # ramp down
    fluctuations = values[300:3298]
    assert abs(fluctuations.mean() - 10.0) < 0.2 and abs(fluctuations.std() - 1.0) < 0.15
    assert np.all(trajectory_values(params, np.array([0.0, 1.5, 2.99, 38.99, 41.0])) == 0.0)
    # between two grid points the target is the straight line between them
    middle = trajectory_values(params, grid[:-1] + 0.005)
    assert np.allclose(middle, (values[:-1] + values[1:]) / 2)

    # the seed, and only the seed, selects the fluctuations; the SD scales them; the cut-off changes them
    def fluct(**changes):
        p = noise_parameters(name, 3.0)
        for key, value in changes.items():
            setattr(p, key, value)
        return trajectory_values(p, grid)[300:3298]
    assert np.array_equal(fluct(), fluctuations)
    assert not np.array_equal(fluct(noise_seed=9), fluctuations)
    assert np.allclose(fluct(noise_sd=2.5) - 10.0, 2.5 * (fluctuations - 10.0))
    assert np.allclose(fluct(target_level=10.0, noise_sd=0.0), 10.0)
    slow, fast = fluct(noise_cutoff_hz=0.5), fluct(noise_cutoff_hz=4.0)
    assert np.abs(np.diff(slow)).mean() < np.abs(np.diff(fluctuations)).mean() < np.abs(np.diff(fast)).mean()

    saved = params.to_dict()
    assert (saved["shape"], saved["noise_seed"], saved["noise_sd"], saved["noise_cutoff_hz"],
            saved["noise_duration_s"], saved["noise_hold_s"], saved["noise_rate_hz"], saved["plateau_s"]) \
        == ("noise", 8, 1.0, 1.5, 30.0, 1.0, 100, 0.0)

    # repetitions repeat the same target
    twice = noise_parameters(name, 3.0)
    twice.repetitions = 2
    assert abs(twice.total_duration_s - 2 * params.total_duration_s) < 1e-9
    again = trajectory_values(twice, grid + params.single_duration_s)
    assert np.allclose(again, values)


def test_processor_delivers_the_noise_target_sample_by_sample():
    """Chunks of any size give the same target as one call (2000 Hz stream)."""
    fs = 2000
    params = TrajectoryParameters(target_level=10, rest_start_s=0.5, ramp_up_s=0.5, ramp_down_s=0.5,
                                  rest_end_s=0.5, shape="noise", noise_sd=2.0, noise_cutoff_hz=2.0,
                                  noise_duration_s=2.0, noise_hold_s=0.25, noise_seed=77)
    processor = ForceProcessor()
    processor.set_sampling_frequency(fs)
    finished = []
    processor.trajectory_finished.connect(lambda: finished.append(True))
    processor.start_trajectory(params)
    start, pieces, index = 1234, [], 1234
    rng = np.random.default_rng(1)
    while not finished:
        n = int(rng.integers(1, 400))
        _force, target = processor.process(np.zeros(n), index)
        pieces.append(target)
        index += n
    target = np.concatenate(pieces)
    expected = trajectory_values(params, np.arange(target.size) / fs)
    assert abs(params.total_duration_s - 4.48) < 1e-9
    n_inside = int(np.floor(params.total_duration_s * fs)) + 1
    assert np.allclose(target[:n_inside], expected[:n_inside]) and np.all(np.isfinite(target[:n_inside]))
    assert np.all(np.isnan(target[n_inside:]))
    assert processor.last_trajectory is params and processor.trajectory_start_index == start


if __name__ == "__main__":
    for test in (test_trapezoid_is_unchanged, test_triangle_and_line, test_noise_target_is_the_matlab_tool_target,
                 test_noise_target_structure, test_processor_delivers_the_noise_target_sample_by_sample):
        test()
        print("PASSED", test.__name__)
