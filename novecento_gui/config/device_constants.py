"""
device_constants.py
===================

All the *fixed* numbers that describe the Novecento+ amplifier.

Sources
-------
* "Novecento+ Configuration protocol v2.3" (Configuration-protocol-Novecento.pdf)
* "Novecento+ User Manual v1.6" (Novecento-User-Manual.pdf), sections 7.2, 8.6, 8.9, 8.10
* OT Bioelettronica example script Read_Novecento.py

Nothing in this file changes at run time. If OT Bioelettronica releases a new
firmware with different values, this is the only file that should need edits.

Used by
-------
* device/novecento_protocol.py   (command codes, packet sizes)
* device/data_conversion.py      (conversion factors)
* device/simulated_device.py     (to generate realistic raw data)
* gui/setup_tab.py               (options shown in the combo boxes)
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------
DEFAULT_DEVICE_IP = "169.254.1.10"      # Manual 7.2.8 (Ethernet). WiFi mode: 192.168.1.1
DEFAULT_DEVICE_PORT = 23456             # TCP server port implemented by the Novecento+
SOCKET_RECEIVE_BUFFER_BYTES = 8 * 1024 * 1024

# ---------------------------------------------------------------------------
# Block structure (Manual 8.9)
# ---------------------------------------------------------------------------
# Every source (each probe, the AUX inputs, the accessory channels) sends a
# packet containing 2 ms of data. Packets are concatenated in the order
# IN1 ... IN10, AUX, ACCESSORY -> one "2 ms block".
BLOCK_DURATION_S = 0.002
BLOCKS_PER_SECOND = 500

N_INPUTS = 10                           # IN1 ... IN10 on the front panel

# ---------------------------------------------------------------------------
# Command bytes (Protocol, COMMAND_BYTE description)
# ---------------------------------------------------------------------------
CMD_STOP_DATA_TRANSFER = 0b000000       # no answer
CMD_GET_PROBE_CONFIGURATION = 0b000001  # answer: 20 bytes
CMD_GET_FIRMWARE_VERSION = 0b000010     # answer: 20 bytes
CMD_GET_BATTERY_LEVEL = 0b000011        # answer: 20 bytes
CMD_RESET_DEVICE = 0b000100             # no answer
CMD_GET_SERIAL_NUMBER = 0b000101        # answer: 20 bytes
CMD_SET_TRIGGER_OUT_LOW = 0b000110      # no answer
CMD_SET_TRIGGER_OUT_HIGH = 0b000111     # no answer

COMMANDS_WITH_ANSWER = {
    CMD_GET_PROBE_CONFIGURATION,
    CMD_GET_FIRMWARE_VERSION,
    CMD_GET_BATTERY_LEVEL,
    CMD_GET_SERIAL_NUMBER,
}
COMMAND_ANSWER_LENGTH = 20
ANSWER_CRC_ERROR_FLAG = 0xFF            # last byte of the answer when CRC was wrong

CONFIGURATION_STRING_LENGTH = 15        # ACQ_SETT_A, ACQ_SETT_B, AN_OUT_A, AN_OUT_B, IN1..IN10, CRC8

# ---------------------------------------------------------------------------
# Sampling frequencies (Protocol, ACQ_SETT_A bits 5-4 and INX_CONF bits 1-0)
# ---------------------------------------------------------------------------
SAMPLING_FREQUENCIES = (500, 2000, 4000, 8000)          # Hz
SAMPLING_FREQUENCY_CODE = {500: 0, 2000: 1, 4000: 2, 8000: 3}


def samples_per_block(sampling_frequency: int) -> int:
    """Number of samples contained in one 2 ms block at a given frequency.

    Example: 2000 Hz -> 4 samples per block.
    Called by: novecento_protocol.compute_packet_layout, simulated_device.
    """
    return int(sampling_frequency) // BLOCKS_PER_SECOND


# ---------------------------------------------------------------------------
# Probes (Protocol, answer to command 000001, and Manual 8.10)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ProbeType:
    """Description of a probe type code returned by the device."""
    code: int
    name: str
    n_bio_channels: int


PROBE_TYPES = {
    0: ProbeType(0, "No probe", 0),
    1: ProbeType(1, "Bio8-BP (8 bipolar)", 8),
    2: ProbeType(2, "16-channel probe", 16),
    3: ProbeType(3, "Bio32-HD (32 monopolar)", 32),
    4: ProbeType(4, "Bio40-IM (40 intramuscular)", 40),
    5: ProbeType(5, "Bio64-HD (64 monopolar)", 64),
    6: ProbeType(6, "Bio96-HD (96 monopolar)", 96),
}

# Besides the bioelectrical channels, every probe always transmits 4 IMU
# channels (quaternions W, X, Y, Z from a Bosch BNO055) and 2 probe accessory
# channels (e.g. a sample counter). Manual 8.10.
# ASSUMED ORDER inside each probe packet (as in Read_Novecento.py, which plots
# the first NumChan-6 channels as EMG):  [BIO_1..BIO_N, QW, QX, QY, QZ, PACC1, PACC2]
N_PROBE_IMU_CHANNELS = 4
N_PROBE_ACCESSORY_CHANNELS = 2
N_PROBE_EXTRA_CHANNELS = N_PROBE_IMU_CHANNELS + N_PROBE_ACCESSORY_CHANNELS
QUATERNION_NAMES = ("W", "X", "Y", "Z")
# BNO055 quaternion data: 1 unit quaternion = 2^14 LSB (BNO055 datasheet, 3.6.5.5)
QUATERNION_LSB_PER_UNIT = 2 ** 14


def probe_bio_channels(probe_type_code: int) -> int:
    """Number of bioelectrical channels for a probe type code (0 if unknown)."""
    probe = PROBE_TYPES.get(int(probe_type_code))
    return probe.n_bio_channels if probe else 0


def probe_total_channels(probe_type_code: int) -> int:
    """Total channels transmitted by a probe = bio + 4 IMU + 2 accessory.

    Equivalent to ChVsType in Read_Novecento.py: [0, 14, 22, 38, 46, 70, 102].
    """
    n_bio = probe_bio_channels(probe_type_code)
    return n_bio + N_PROBE_EXTRA_CHANNELS if n_bio > 0 else 0


# ---------------------------------------------------------------------------
# INX_CONF byte options (Protocol, INX_CONF description)
# ---------------------------------------------------------------------------
DETECTION_MODES = {            # MODE<1:0>
    "Monopolar": 0,
    "Impedance check": 2,
    "Test (ramps)": 3,
}

# GAIN<1:0> -> (preamp gain, LSB in microvolts)
# Values from the protocol table (and Manual Table 8.1, formula
# LSB = ADC_RANGE * COMP / (GAIN * 2^24), ADC_RANGE = 4.8 V, COMP = 8 (16 bit) or 2 (24 bit))
GAIN_TABLE_16_BIT = {          # HRES = 0
    0: (8, 0.2861),            # code 00 -> gain 8 in 16-bit mode
    1: (4, 0.5722),
    2: (6, 0.3815),
    3: (8, 0.2861),
}
GAIN_TABLE_24_BIT = {          # HRES = 1
    0: (2, 0.2861),
    1: (4, 0.1430),
    2: (6, 0.0954),
    3: (8, 0.0715),
}
EMG_ADC_RANGE_V = 4.8          # ADC_RANGE of the formula above (saved in Info.amplifier)
# Input range (mV) for each gain code, useful for the GUI tooltip
INPUT_RANGE_MV_16_BIT = {0: 9.375, 1: 18.75, 2: 12.5, 3: 9.375}
INPUT_RANGE_MV_24_BIT = {0: 1200.0, 1: 600.0, 2: 400.0, 3: 300.0}


def emg_lsb_millivolts(gain_code: int, high_resolution: bool) -> float:
    """Conversion factor raw integer -> millivolts for a probe.

    Called by: data_conversion.convert_raw_chunk, simulated_device (inverse).
    """
    table = GAIN_TABLE_24_BIT if high_resolution else GAIN_TABLE_16_BIT
    _, lsb_microvolts = table[int(gain_code)]
    return lsb_microvolts * 1e-3


def emg_gain(gain_code: int, high_resolution: bool) -> int:
    """Preamplifier gain of a probe (the GAIN of the formula above).

    Called by: data/data_saver (Info.amplifier).
    """
    table = GAIN_TABLE_24_BIT if high_resolution else GAIN_TABLE_16_BIT
    return table[int(gain_code)][0]


def emg_input_range_millivolts(gain_code: int, high_resolution: bool) -> float:
    """Input range (+/- mV) of a probe. Called by: data/data_saver (Info.amplifier)."""
    ranges = INPUT_RANGE_MV_24_BIT if high_resolution else INPUT_RANGE_MV_16_BIT
    return ranges[int(gain_code)]


def gain_option_labels(high_resolution: bool) -> dict[int, str]:
    """Human readable labels for the gain combo box in the Setup tab."""
    table = GAIN_TABLE_24_BIT if high_resolution else GAIN_TABLE_16_BIT
    ranges = INPUT_RANGE_MV_24_BIT if high_resolution else INPUT_RANGE_MV_16_BIT
    return {code: f"x{gain}  (+/-{ranges[code]:g} mV, {lsb:g} uV/LSB)"
            for code, (gain, lsb) in table.items()}


# ---------------------------------------------------------------------------
# Auxiliary (rear panel) channels (Manual 7.2, Table 7.1 and Table 8.2)
# ---------------------------------------------------------------------------
N_AUX_CHANNELS = 16
AUX_BYTES_PER_SAMPLE = 2                # always 16 bit
AUX_CHANNEL_NAMES = (
    ["AUX1", "AUX2", "AUX3", "AUX4", "LOADCELL1", "LOADCELL2"]
    + [f"EXT{i}" for i in range(1, 11)]
)
# Raw integer -> Volts at the connector.
#   AUX1-4  : +/-5 V input, gain 0.5   -> 5 / 2^16 / 0.5   (same as AuxGainFactor in Read_Novecento.py)
#   LOADCELL: gain 205, value returned in Volts at the bridge output (multiply by 1000 for mV)
#   EXT1-10 : 0-5 V input, gain 1      -> 5 / 2^16
# NOTE: the exact offset/sign convention of LOADCELL and EXT channels is not
# described in the protocol. Verify with a known voltage the first time you use
# them and, if needed, adjust the per-channel "scale" in the Setup tab.
_ADC_STEP = 5.0 / 2 ** 16
AUX_RAW_TO_VOLTS = (
    [_ADC_STEP / 0.5] * 4
    + [_ADC_STEP / 205.0] * 2
    + [_ADC_STEP] * 10
)

# ---------------------------------------------------------------------------
# Device accessory channels (Manual 8.9, Table 8.3)
# ---------------------------------------------------------------------------
N_DEVICE_ACCESSORY_CHANNELS = 4
DEVICE_ACCESSORY_FS = 8000              # always 8 kHz
DEVICE_ACCESSORY_BYTES_PER_SAMPLE = 4   # 32-bit
DEVICE_ACCESSORY_NAMES = ("Counter100kHz", "StatusBits", "BlockCounter50MHz", "DACCounter50MHz")
# Bits of accessory channel 2 (ACC2)
ACC2_BIT_TRIGGER_INPUT = 0              # TRIGGER BNC level when used as input
ACC2_BIT_TRIGGER_OUTPUT = 6             # TRIGGER BNC level when used as output
ACC2_BIT_EXTERNAL_12V = 9

# ---------------------------------------------------------------------------
# Analog output (Protocol, AN_OUT_A / AN_OUT_B)
# ---------------------------------------------------------------------------
ANALOG_OUT_GAIN_CODE = {1: 0, 2: 1, 4: 2, 16: 3}
# Source input code. The protocol table lists IN1..IN7 as 0..6 and IN8, IN9,
# IN10 as 8, 9, 10 (0b0111 is not listed). We follow the document literally.
ANALOG_OUT_SOURCE_CODE = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 8, 8: 9, 9: 10}
