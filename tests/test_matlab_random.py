"""
test_matlab_random.py
=====================

Checks that processing/matlab_random.py gives the numbers of MATLAB's

    rng(seed); randn(1, n)        and        rng(seed); rand(1, n)

The reference values below were printed by MATLAB R2026b (format long g, all 17
digits) and are compared exactly, bit for bit. They cover the three ways a normal
number is made (accepted at once, wedge test, tail) and the 300 000th number of each
stream, which is only right if every earlier number used the right amount of random
bits. The whole streams (9 seeds x 300 000 numbers and 7 other seeds x 200 000) were
compared once against MATLAB when the module was written: all identical.

Run:  python tests/test_matlab_random.py     (or with pytest)
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from novecento_gui.processing.matlab_random import MAX_SEED, matlab_rand, matlab_randn  # noqa: E402

# seed: (first four numbers, index (from 0) and value of the first number of the tail, 300 000th number)
MATLAB_RANDN = {
    0: ([0.5376671395461, 1.8338850145950865, -2.258846861003648, 0.8621733203681206],
        (4994, -3.742181900306294), 0.6345649917907666),
    3: ([0.06852635464124336, 0.951152621573407, -0.34480318320842435, 0.03594202723876594],
        (355, 3.7083640471351926), -0.6822581435343529),
    8: ([0.2507485235917195, 1.013092129607241, 0.9801144591426462, 0.1364905429845604],
        (2941, -3.8661023823185023), 1.2575240273418216),
    42: ([-0.5382438937292696, 0.8672321576295733, 0.9759864634725395, 0.3373902523792121],
         (665, 4.253172465515619), 0.24767238571769956),
    4294967295: ([-0.638452596560175, 1.3630689268685454, 0.915144572700191, 1.1667188150075625],
                 (3536, -3.9055937917809955), -1.2693891710190324),
}
MATLAB_RAND = {0: [0.8147236863931789, 0.9057919370756192], 3: [0.5507979025745755, 0.7081478226181048],
               8: [0.8734294027918162, 0.968540662820932], 4294967295: [0.0976320289940138, 0.9123828453026218]}


def test_randn_is_matlab_randn():
    for seed, (first, (tail_index, tail_value), last) in MATLAB_RANDN.items():
        numbers = matlab_randn(seed, 300000)
        assert numbers[:4].tolist() == first, (seed, numbers[:4].tolist())
        assert numbers[tail_index] == tail_value, (seed, numbers[tail_index])
        assert np.all(np.abs(numbers[:tail_index]) < 3.65415288536101), seed       # it is the first of the tail
        assert numbers[-1] == last, (seed, numbers[-1])


def test_rand_is_matlab_rand():
    for seed, first in MATLAB_RAND.items():
        assert matlab_rand(seed, 2).tolist() == first, seed


def test_same_seed_same_numbers_and_distribution():
    a, b = matlab_randn(2026, 5000), matlab_randn(2026, 5000)
    assert np.array_equal(a, b)
    assert np.array_equal(matlab_randn(2026, 100), a[:100])            # a shorter request is the start of a longer one
    assert not np.array_equal(matlab_randn(2027, 5000), a)
    big = matlab_randn(5, 200000)
    assert abs(big.mean()) < 0.01 and abs(big.std() - 1.0) < 0.01
    assert abs(np.mean(np.abs(big) > 1.96) - 0.05) < 0.003              # 5 % beyond 1.96


def test_seed_range():
    assert matlab_randn(MAX_SEED, 1).size == 1
    for bad in (-1, MAX_SEED + 1):
        try:
            matlab_randn(bad, 1)
        except ValueError:
            continue
        raise AssertionError(f"seed {bad} was accepted")


if __name__ == "__main__":
    for test in (test_randn_is_matlab_randn, test_rand_is_matlab_rand,
                 test_same_seed_same_numbers_and_distribution, test_seed_range):
        test()
        print("PASSED", test.__name__)
