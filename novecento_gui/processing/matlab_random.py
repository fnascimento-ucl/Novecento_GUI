"""
matlab_random.py
================

Normal random numbers identical to MATLAB's

    rng(seed); x = randn(1, n);

(default generator: Mersenne Twister "twister", default normal transform "Ziggurat").

Why this exists
---------------
The noise force target (processing/force_processing.py) must be the SAME target as
the one drawn by the lab's MATLAB feedback tool for a given seed, so that a seed
identifies one target on both programs. NumPy's own normal generators use the same
Mersenne Twister but turn its output into normal numbers in a different way, so they
give different numbers for the same seed.

How MATLAB makes one normal number (worked out by comparing with MATLAB's output and
checked bit for bit against MATLAB R2026b, see tests/test_matlab_random.py)
-------------------------------------------------------------------------------------
The method is the ziggurat of Marsaglia & Tsang (2000) with 256 layers.

1. Take two 32-bit outputs of the twister, w0 then w1.
       j = top 8 bits of w1                              -> layer, 0 (top) .. 255 (base)
       u = signed 53-bit number / 2^52, in [-1, 1)       -> made of the top 29 bits of w0
                                                            followed by the low 24 bits of w1
       x = u * Z[j]
2. If |u| < Z[j-1] / Z[j]  (about 98.6 % of the time)    -> x is the result.
3. Otherwise, in the base layer (j = 255) the result is in the tail beyond R = Z[254]:
       repeat  a = -log(U1) / R,  b = -log(U2)  until  2 b >= a^2 ;  result = +/-(R + a), sign of u
       (1 / R is itself a 15-digit constant in MATLAB; needed to get the last bit right)
   and in any other layer one uniform number U decides:
       if  f(Z[j]) + U * (f(Z[j-1]) - f(Z[j])) < f(x)  -> x is the result   (f(t) = exp(-t^2/2))
       else start again at 1.
   U, U1, U2 are ordinary uniform numbers (two twister outputs each, as MATLAB's rand).

Z holds the right edges of the layers. MATLAB stores them rounded to 15 significant
digits; the values below are those constants (recovered exactly from MATLAB's output).

Functions and their callers
---------------------------
matlab_randn(seed, n)   -> processing/force_processing.py (noise target)
matlab_rand(seed, n)    -> tests only
"""

from __future__ import annotations

import math

import numpy as np

# Right edge of each layer, from the top layer (0) to the base layer (255).
# Z[254] is R, the start of the tail; Z[255] is the equivalent width of the base layer.
_Z = (
    0.215241895984875, 0.286174591792068, 0.335737519214422, 0.375121332878378, 0.408389134611989, 0.43751840220787,
    0.46363433679088, 0.487443966139235, 0.50942332960209, 0.529909720661557, 0.549151702327164, 0.567338257053817,
    0.584616766106378, 0.601104617755991, 0.61689699000775, 0.63207223638606, 0.646695714894993, 0.660822574244419,
    0.674499822837293, 0.687767892795788, 0.700661841106814, 0.713212285190975, 0.725446140909999, 0.737387211434295,
    0.749056662017815, 0.760473406430107, 0.771654424224568, 0.782615023307232, 0.793369058840623, 0.80392911698997,
    0.814306670135215, 0.824512208752291, 0.834555354086381, 0.844444954909153, 0.854189171008163, 0.863795545553308,
    0.87327106808886, 0.882622229585165, 0.891855070732941, 0.900975224461221, 0.909987953496718, 0.91889818364959,
    0.927710533401999, 0.936429340286575, 0.945058684468165, 0.953602409881086, 0.96206414322304, 0.970447311064224,
    0.978755155294224, 0.986990747099062, 0.99515699963509, 1.00325667954467, 1.01129241744, 1.01926671746548,
    1.02718196603564, 1.03504043983344, 1.04284431314415, 1.05059566459093, 1.05829648333067, 1.06594867476212,
    1.07355406579244, 1.0811144097034, 1.08863139065398, 1.09610662785202, 1.10354167942464, 1.11093804601357,
    1.11829717411934, 1.12562045921553, 1.13290924865253, 1.14016484436815, 1.14738850542085, 1.15458145035993,
    1.16174485944561, 1.16887987673083, 1.17598761201545, 1.18306914268269, 1.19012551542669, 1.19715774787944,
    1.20416683014438, 1.2111537262437, 1.21811937548548, 1.22506469375653, 1.23199057474614, 1.23889789110569,
    1.24578749554863, 1.2526602218949, 1.25951688606371, 1.26635828701823, 1.27318520766536, 1.27999841571382,
    1.28679866449324, 1.29358669373695, 1.30036323033084, 1.30712898903073, 1.31388467315022, 1.32063097522106,
    1.32736857762793, 1.33409815321936, 1.3408203658964, 1.34753587118059, 1.35424531676263, 1.36094934303328,
    1.36764858359748, 1.37434366577317, 1.38103521107586, 1.38772383568998, 1.39441015092814, 1.40109476367925,
    1.4077782768464, 1.41446128977547, 1.42114439867531, 1.42782819703026, 1.43451327600589, 1.44120022484872,
    1.44788963128058, 1.45458208188841, 1.46127816251028, 1.46797845861808, 1.47468355569786, 1.48139403962819,
    1.48811049705745, 1.49483351578049, 1.50156368511546, 1.50830159628131, 1.51504784277671, 1.521803020761,
    1.52856772943771, 1.53534257144151, 1.542128153229, 1.54892508547417, 1.55573398346918, 1.56255546753104,
    1.56939016341512, 1.57623870273591, 1.58310172339603, 1.58997987002419, 1.59687379442279, 1.60378415602609,
    1.61071162236983, 1.61765686957301, 1.62462058283303, 1.63160345693487, 1.63860619677555, 1.64562951790478,
    1.65267414708306, 1.65974082285818, 1.66683029616166, 1.67394333092612, 1.68108070472517, 1.68824320943719,
    1.69543165193456, 1.70264685479992, 1.7098896570713, 1.71716091501782, 1.72446150294804, 1.73179231405296,
    1.73915426128591, 1.74654827828172, 1.75397532031767, 1.76143636531891, 1.76893241491127, 1.77646449552452,
    1.78403365954944, 1.79164098655216, 1.79928758454972, 1.80697459135082, 1.81470317596628, 1.82247454009388,
    1.83028991968276, 1.83815058658281, 1.84605785028518, 1.8540130597602, 1.86201760539967, 1.87007292107127,
    1.878180486293, 1.88634182853678, 1.8945585256707, 1.90283220855043, 1.91116456377125, 1.91955733659319,
    1.92801233405266, 1.93653142827569, 1.94511656000868, 1.95376974238465, 1.96249306494436, 1.97128869793366,
    1.98015889690048, 1.98910600761744, 1.99813247135842, 2.00724083056053, 2.0164337349062, 2.02571394786385,
    2.03508435372962, 2.04454796521753, 2.05410793165065, 2.06376754781173, 2.07353026351874, 2.0833996939983,
    2.09337963113879, 2.10347405571488, 2.11368715068665, 2.12402331568952, 2.13448718284602, 2.14508363404789,
    2.15581781987674, 2.16669518035431, 2.17772146774029, 2.18890277162636, 2.20024554661128, 2.21175664288416,
    2.22344334009251, 2.23531338492992, 2.24737503294739, 2.25963709517379, 2.27210899022838, 2.28480080272449,
    2.29772334890286, 2.31088825060137, 2.32430801887113, 2.33799614879653, 2.35196722737914, 2.36623705671729,
    2.38082279517208, 2.39574311978193, 2.41101841390112, 2.42667098493715, 2.44272531820036, 2.4592083743347,
    2.47614993967052, 2.49358304127105, 2.51154444162669, 2.53007523215985, 2.54922155032478, 2.56903545268184,
    2.58957598670829, 2.61091051848882, 2.63311639363158, 2.65628303757674, 2.68051464328574, 2.70593365612306,
    2.73268535904401, 2.76094400527999, 2.79092117400193, 2.82287739682644, 2.85713873087322, 2.89412105361341,
    2.93436686720889, 2.97860327988184, 3.02783779176959, 3.08352613200214, 3.147889289518, 3.2245750520478,
    3.32024473383983, 3.44927829856143, 3.65415288536101, 3.91075795952492,
)
_R = _Z[254]
_INVERSE_R = 0.273661237329758                                        # 1 / R, to 15 digits as in MATLAB
_Z_PREVIOUS = (0.0,) + _Z[:-1]
_FAST_LIMIT = tuple(zp / zj for zp, zj in zip(_Z_PREVIOUS, _Z))      # |u| below this -> accepted at once
_F = tuple(math.exp(-0.5 * t * t) for t in _Z)                       # density (not normalised) at each edge
_F_PREVIOUS = (1.0,) + _F[:-1]
_BASE_LAYER = 255
_TWO_52 = 4503599627370496                                            # 2^52
_TWO_53 = 9007199254740992.0                                          # 2^53
MAX_SEED = 2 ** 32 - 1


class _TwisterWords:
    """The stream of 32-bit numbers of the Mersenne Twister seeded as MATLAB's rng(seed)."""

    BLOCK = 4096

    def __init__(self, seed: int):
        seed = int(seed)
        if not 0 <= seed <= MAX_SEED:
            raise ValueError(f"The seed must be a whole number from 0 to {MAX_SEED}")
        # MATLAB's rng(0) is the twister's own default state, which is seed 5489.
        legacy = np.random.RandomState(5489 if seed == 0 else seed).get_state()
        self._generator = np.random.MT19937()
        self._generator.state = {"bit_generator": "MT19937",
                                 "state": {"key": legacy[1], "pos": legacy[2]}}
        self._words: list[int] = []
        self._next = 0

    def word(self) -> int:
        if self._next >= len(self._words):
            self._words = self._generator.random_raw(self.BLOCK).tolist()
            self._next = 0
        value = self._words[self._next]
        self._next += 1
        return value

    def uniform(self) -> float:
        """One uniform number in [0, 1) with 53 random bits (MATLAB's rand)."""
        high = self.word() >> 5
        low = self.word() >> 6
        return (high * 67108864.0 + low) / _TWO_53


def _one_normal(words: _TwisterWords) -> float:
    while True:
        w0 = words.word()
        w1 = words.word()
        j = w1 >> 24
        u = ((((w0 >> 3) << 24) | (w1 & 0xFFFFFF)) - _TWO_52) / float(_TWO_52)
        x = u * _Z[j]
        if abs(u) < _FAST_LIMIT[j]:
            return x
        if j == _BASE_LAYER:                       # tail beyond R
            while True:
                first = words.uniform()
                second = words.uniform()
                if first <= 0.0 or second <= 0.0:  # log(0); cannot be compared with MATLAB (chance 2^-53)
                    continue
                a = -math.log(first) * _INVERSE_R
                b = -math.log(second)
                if b + b >= a * a:
                    return _R + a if u > 0 else -(_R + a)
        elif _F[j] + words.uniform() * (_F_PREVIOUS[j] - _F[j]) < math.exp(-0.5 * x * x):
            return x                               # in the wedge under the curve


def matlab_randn(seed: int, n: int) -> np.ndarray:
    """The n numbers MATLAB returns for  rng(seed); randn(1, n).

    seed : whole number from 0 to 2^32 - 1 (MATLAB's rng accepts the same range).
    Called by: processing/force_processing.py (noise target).
    """
    words = _TwisterWords(seed)
    return np.array([_one_normal(words) for _ in range(int(n))], dtype=np.float64)


def matlab_rand(seed: int, n: int) -> np.ndarray:
    """The n numbers MATLAB returns for  rng(seed); rand(1, n)."""
    words = _TwisterWords(seed)
    return np.array([words.uniform() for _ in range(int(n))], dtype=np.float64)
