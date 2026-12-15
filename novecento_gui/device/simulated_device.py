"""
simulated_device.py
===================

Software replica of the Novecento+ that produces a byte stream with exactly
the same format as the real amplifier. It is used

* to develop and test the GUI without hardware (Setup tab -> "Simulate device"),
* by the automated tests (tests/test_protocol.py, tests/test_gui_smoke.py).

Because it generates *bytes* (through ``novecento_protocol.pack_blocks``),
the whole parsing / conversion chain is exercised exactly as with the
real device.

Simulated signals
-----------------
* EMG on every probe: band-limited noise whose amplitude follows a slow
  trapezoidal "contraction", 50 Hz interference and, after each trigger, a
  motor-evoked-potential-like waveform (latency 20 ms) plus a stimulus artifact.
* AUX1 (default): force signal in Volts that follows the same contraction.
* AUX4 (default): 5 V trigger pulses every ``trigger_period_s`` seconds.
* TRIGGER BNC (bit 0 of accessory channel 2): same pulses.
* Quaternions: slow rotation; probe counters: sample counter.

Optionally, a .mat file saved by this program (same format) can be replayed:
its 'Data' columns are sent as 64-channel probes, 'ref_signal' as the force
AUX channel and 'Trigger' as BNC/AUX trigger.

Used by: core/acquisition_controller._create_device (when config.simulate is True)
"""

from __future__ import annotations

import time

import numpy as np
from scipy import signal as sps

from ..config import device_constants as dc
from ..config.acquisition_config import AcquisitionConfig
from . import novecento_protocol as protocol
from .novecento_device import BaseDevice, DeviceError


class SimulatedNovecentoDevice(BaseDevice):
    """Drop-in replacement of NovecentoDevice that synthesises data in real time."""

    is_simulated = True
    DEFAULT_PROBE_TYPES = [5, 5, 1, 0, 0, 0, 0, 0, 0, 0]   # IN1: 64 ch, IN2: 64 ch, IN3: 8 bipolar

    def __init__(self, probe_types: list[int] | None = None, replay_file: str = "",
                 force_aux_index: int = 0, trigger_aux_index: int = 3,
                 trigger_period_s: float = 2.0, seed: int = 1):
        self.probe_types = list(probe_types or self.DEFAULT_PROBE_TYPES)
        self.replay_file = replay_file
        self.force_aux_index = force_aux_index
        self.trigger_aux_index = trigger_aux_index
        self.trigger_period_s = trigger_period_s
        self.trigger_width_s = 0.005
        self.rng = np.random.default_rng(seed)
        self._connected = False
        self._streaming = False
        self._stalled = False
        self._replay: dict | None = None
        self.trigger_out_high = False

    # -- connection / information ------------------------------------------
    def connect(self) -> None:
        """'Connect' and, if requested, load the file to replay."""
        if self.replay_file:
            self._load_replay_file(self.replay_file)
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False
        self._streaming = False

    def is_connected(self) -> bool:
        return self._connected

    def get_probe_types(self) -> list[int]:
        self._require_connection()
        return list(self.probe_types)

    def get_firmware_version(self) -> str:
        return "Novecento+ v1-02 (SIMULATOR)"

    def get_battery_level(self) -> int:
        return 87

    def set_trigger_out(self, high: bool) -> None:
        self.trigger_out_high = bool(high)

    def simulate_stall(self) -> None:
        """Stop sending data without closing the connection (to test the stall warning).

        Called by: main_window (menu Tools -> Simulate data stall).
        """
        self._stalled = True

    def _require_connection(self) -> None:
        if not self._connected:
            raise DeviceError("Simulated device not connected")

    # -- acquisition ---------------------------------------------------------
    def start_acquisition(self, configuration_string: bytes) -> None:
        """Decode the configuration sent by the 'PC' and prepare the generators."""
        self._require_connection()
        decoded = protocol.decode_configuration_string(configuration_string)
        if not decoded.crc_ok:
            raise DeviceError("Simulator: configuration string with wrong CRC")
        # Rebuild an AcquisitionConfig to compute the same layout as the PC
        cfg = AcquisitionConfig(sampling_frequency=decoded.sampling_frequency)
        for i, probe in enumerate(cfg.probes):
            probe.enabled = decoded.active_inputs[i]
            probe.probe_type_code = self.probe_types[i] if decoded.active_inputs[i] else 0
            probe.high_resolution = decoded.high_resolution[i]
            probe.gain_code = decoded.gain_code[i]
        self.layout = protocol.compute_packet_layout(cfg)
        self.fs = decoded.sampling_frequency
        self.lsb_mv = {p.input_index: dc.emg_lsb_millivolts(p.gain_code, p.high_resolution)
                       for p in cfg.active_probes()}
        self.int_limits = {p.input_index: (2 ** 23 - 1) if p.high_resolution else (2 ** 15 - 1)
                           for p in cfg.active_probes()}
        self.n_bio = {p.input_index: p.n_bio_channels for p in cfg.active_probes()}
        # Band-pass filter for the synthetic EMG noise (stateful across calls)
        high = min(450.0, 0.45 * self.fs)
        self.sos = sps.butter(2, [20.0, high], btype="bandpass", fs=self.fs, output="sos")
        self.filter_state = {idx: np.zeros((self.sos.shape[0], 2, n)) for idx, n in self.n_bio.items()}
        # Spatial weight of each channel (a "hot spot" in the middle of the grid)
        self.channel_weight = {idx: 0.4 + 0.6 * np.exp(-((np.arange(n) - n / 2) / (n / 4 + 1)) ** 2)
                               for idx, n in self.n_bio.items()}
        self.blocks_sent = 0
        self.t_start = time.monotonic()
        self._stalled = False
        self._streaming = decoded.acquisition_on

    def stop_acquisition(self, stop_string: bytes) -> None:
        self._streaming = False

    def read(self, max_bytes: int) -> bytes:
        """Return the bytes the device would have sent since the previous call.

        Paced in real time: 500 blocks per second.
        Called by: acquisition_worker (worker thread).
        """
        if not self._connected:
            raise DeviceError("Simulated device disconnected")
        if not self._streaming or self._stalled:
            time.sleep(0.05)
            return b""
        due_blocks = int((time.monotonic() - self.t_start) * dc.BLOCKS_PER_SECOND) - self.blocks_sent
        max_blocks = max(1, max_bytes // self.layout.block_size)
        n_blocks = min(due_blocks, max_blocks, 100)
        if n_blocks <= 0:
            time.sleep(0.004)
            return b""
        raw = self._generate_blocks(n_blocks)
        self.blocks_sent += n_blocks
        return protocol.pack_blocks(raw, self.layout)

    # -- signal generation ---------------------------------------------------
    def _contraction_level(self, t: np.ndarray) -> np.ndarray:
        """Slow trapezoidal contraction (0..1) with a 30 s period."""
        breakpoints_t = [0, 5, 10, 20, 25, 30]
        breakpoints_y = [0, 0, 1, 1, 0, 0]
        return np.interp(np.mod(t, 30.0), breakpoints_t, breakpoints_y) * 0.6

    def _trigger_level(self, t: np.ndarray) -> np.ndarray:
        """1 during the trigger pulse, 0 otherwise."""
        return (np.mod(t, self.trigger_period_s) < self.trigger_width_s).astype(np.uint8)

    def _generate_blocks(self, n_blocks: int) -> protocol.RawChunk:
        """Create the RawChunk for the next n_blocks blocks."""
        spb = dc.samples_per_block(self.fs)
        n = n_blocks * spb
        s0 = self.blocks_sent * spb
        t = (s0 + np.arange(n)) / self.fs
        level = self._contraction_level(t)
        trigger = self._trigger_level(t)

        if self._replay is not None:
            emg_mv, force_volts, trigger = self._replay_segment(s0, n, trigger)
        else:
            emg_mv = {idx: self._synthetic_emg(idx, t, level) for idx in self.layout.probes}
            force_volts = 0.25 + 3.0 * level + 0.005 * self.rng.standard_normal(n)

        probes = {}
        for idx, src in self.layout.probes.items():
            n_bio = self.n_bio[idx]
            values = np.zeros((n, src.n_channels), dtype=np.int64)
            limit = self.int_limits[idx]
            values[:, :n_bio] = np.clip(np.round(emg_mv[idx] / self.lsb_mv[idx]), -limit, limit)
            angle = 0.3 * np.sin(0.2 * t)
            values[:, n_bio + 0] = np.round(np.cos(angle / 2) * dc.QUATERNION_LSB_PER_UNIT)  # W
            values[:, n_bio + 3] = np.round(np.sin(angle / 2) * dc.QUATERNION_LSB_PER_UNIT)  # Z
            values[:, n_bio + 4] = (s0 + np.arange(n)) % 32768                                # counter
            probes[idx] = values

        aux_volts = np.zeros((n, dc.N_AUX_CHANNELS))
        aux_volts += 0.002 * self.rng.standard_normal(aux_volts.shape)
        aux_volts[:, self.force_aux_index] = force_volts
        aux_volts[:, self.trigger_aux_index] = 4.8 * trigger
        aux_raw = np.clip(np.round(aux_volts / np.asarray(dc.AUX_RAW_TO_VOLTS)), -32768, 32767)

        # Device accessory channels at 8 kHz
        acc_spb = dc.samples_per_block(dc.DEVICE_ACCESSORY_FS)
        n_acc = n_blocks * acc_spb
        k = self.blocks_sent * acc_spb + np.arange(n_acc)
        acc = np.zeros((n_acc, dc.N_DEVICE_ACCESSORY_CHANNELS), dtype=np.uint64)
        acc[:, 0] = (k * 100_000 // dc.DEVICE_ACCESSORY_FS) % 2 ** 32
        trigger_8k = np.repeat(trigger, dc.DEVICE_ACCESSORY_FS // self.fs)
        acc[:, 1] = trigger_8k.astype(np.uint64) | (1 << 7) | (1 << 9) \
            | (int(self.trigger_out_high) << dc.ACC2_BIT_TRIGGER_OUTPUT)
        acc[:, 2] = (k % acc_spb) * 6250
        acc[:, 3] = (k % acc_spb) * 6250
        return protocol.RawChunk(n_blocks=n_blocks, probes=probes, aux=aux_raw, accessory=acc)

    def _synthetic_emg(self, idx: int, t: np.ndarray, level: np.ndarray) -> np.ndarray:
        """EMG (mV) of one probe for the time vector t."""
        n, n_ch = t.size, self.n_bio[idx]
        noise = self.rng.standard_normal((n, n_ch))
        filtered, self.filter_state[idx] = sps.sosfilt(self.sos, noise, axis=0, zi=self.filter_state[idx])
        weight = self.channel_weight[idx]
        amplitude = 0.004 + level[:, None] * 0.12 * weight[None, :]
        emg = filtered * amplitude + 0.003 * np.sin(2 * np.pi * 50 * t)[:, None]
        # Evoked response after each trigger (MEP-like) + stimulus artifact
        tau = np.mod(t, self.trigger_period_s)                 # time since last trigger
        stim_number = np.floor(t / self.trigger_period_s)
        latency = 0.020
        x = tau - latency
        mep_shape = np.where((x > 0) & (x < 0.03),
                             np.sin(2 * np.pi * x / 0.012) * np.exp(-x / 0.007), 0.0)
        mep_amplitude = 1.2 * (0.75 + 0.25 * np.sin(stim_number * 1.7))
        artifact = np.where(tau < 0.002, 0.6 * np.exp(-tau / 0.0005), 0.0)
        emg += (mep_amplitude * mep_shape + artifact)[:, None] * weight[None, :]
        return emg

    # -- replay of a recorded file -------------------------------------------
    def _load_replay_file(self, path: str) -> None:
        """Load a .mat file in the output format of this program to replay it."""
        from scipy.io import loadmat
        try:
            mat = loadmat(path, variable_names=["Data", "SamplingFrequency", "ref_signal", "Trigger"])
        except Exception as exc:  # noqa: BLE001 - report any reading problem
            raise DeviceError(f"Simulator: cannot read replay file {path}: {exc}") from exc
        if "Data" not in mat:
            raise DeviceError(f"Simulator: {path} has no 'Data' variable. Only files saved with the "
                              "default file layout (Data, samples x channels, mV) can be replayed.")
        data = np.asarray(mat["Data"], dtype=np.float32)
        n_grids = max(1, min(dc.N_INPUTS, data.shape[1] // 64))
        self.probe_types = [5] * n_grids + [0] * (dc.N_INPUTS - n_grids)
        force = np.asarray(mat.get("ref_signal", np.zeros((1, data.shape[0])))).ravel().astype(np.float64)
        trig = np.asarray(mat.get("Trigger", np.zeros((data.shape[0], 1)))).ravel()
        self._replay = {"data": data, "force": force if force.size == data.shape[0] else np.zeros(data.shape[0]),
                        "trigger": (trig > 0.5).astype(np.uint8) if trig.size == data.shape[0]
                        else np.zeros(data.shape[0], np.uint8),
                        "fs": int(np.asarray(mat.get("SamplingFrequency", 2000)).ravel()[0])}

    def _replay_segment(self, s0: int, n: int, default_trigger: np.ndarray):
        """Return EMG (mV), force (V) and trigger for samples s0..s0+n (looping)."""
        rep = self._replay
        total = rep["data"].shape[0]
        rows = (s0 + np.arange(n)) % total
        emg = {}
        for k, idx in enumerate(sorted(self.layout.probes)):
            cols = slice(k * 64, (k + 1) * 64)
            block = rep["data"][rows, cols]
            n_bio = self.n_bio[idx]
            out = np.zeros((n, n_bio), dtype=np.float32)
            out[:, :min(n_bio, block.shape[1])] = block[:, :n_bio]
            emg[idx] = out
        return emg, rep["force"][rows], rep["trigger"][rows]
