"""
acquisition_controller.py
=========================

The "brain" of the application. It owns the device, the acquisition thread,
the online processors and the recording buffer, and exposes a small API and a
set of Qt signals to the GUI. GUI widgets never talk to the device directly.

Data flow for every chunk (~40 ms)
----------------------------------
AcquisitionWorker (thread) --chunk_ready--> _on_chunk_received (main thread)
    1. binary trigger        processing/trigger_detection.compute_binary_trigger
    2. force normalisation   processing/force_processing.ForceProcessor.process
    3. evoked potentials     processing/evoked_potentials.EvokedPotentialProcessor.process
    4. channel noise         processing/noise_check.NoiseMonitor.process
    5. recording             data/recording_buffer.RecordingBuffer.append
    6. chunk_processed signal -> streaming_tab, force_feedback_tab, (evoked and noise tabs via
                                 their processors)

Public API (called from gui/main_window.py and the tabs)
--------------------------------------------------------
connect_device(config) / disconnect_device()
start_streaming(config) / stop_streaming()
start_recording(folder, name, extension, duration_s, trigger_out) / stop_recording()
simulate_stall()          (simulator only, to test the interruption warning)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PyQt5 import QtCore

from ..config.acquisition_config import AcquisitionConfig
from ..data import data_saver
from ..data.data_chunk import DataChunk, ProcessedChunk
from ..data.recording_buffer import RecordingBuffer
from ..device import novecento_protocol as protocol
from ..device.acquisition_worker import AcquisitionWorker
from ..device.data_conversion import RawToPhysicalConverter
from ..device.novecento_device import BaseDevice, DeviceError, NovecentoDevice
from ..device.simulated_device import SimulatedNovecentoDevice
from ..processing.evoked_potentials import EvokedPotentialProcessor
from ..processing.force_processing import ForceProcessor
from ..processing.noise_check import NoiseMonitor
from ..processing.trigger_detection import compute_binary_trigger


class AcquisitionController(QtCore.QObject):
    """Coordinates device, worker thread, processing and recording."""

    # --- signals consumed by the GUI ---------------------------------------
    connection_changed = QtCore.pyqtSignal(bool, str)     # connected?, description
    probes_detected = QtCore.pyqtSignal(list)             # 10 probe type codes
    configuration_changed = QtCore.pyqtSignal(object)     # AcquisitionConfig (tabs rebuild plots)
    streaming_changed = QtCore.pyqtSignal(bool)
    chunk_processed = QtCore.pyqtSignal(object)           # ProcessedChunk
    recording_changed = QtCore.pyqtSignal(bool)
    recording_progress = QtCore.pyqtSignal(float, float)  # elapsed s, target s (-1 if manual)
    recording_saved = QtCore.pyqtSignal(str, list)        # path, warnings
    stream_interrupted = QtCore.pyqtSignal(str)           # message for the warning dialog
    error_occurred = QtCore.pyqtSignal(str, str)          # title, message
    status_message = QtCore.pyqtSignal(str)
    statistics = QtCore.pyqtSignal(dict)

    STALL_TIMEOUT_S = 2.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.config = AcquisitionConfig()
        self.device: BaseDevice | None = None
        self.worker: AcquisitionWorker | None = None
        self.layout: protocol.PacketLayout | None = None
        self.detected_probe_types: list[int] = [0] * 10
        self.firmware_version = ""
        self.battery_level: int | None = None
        # Online processors (live in the main thread)
        self.force_processor = ForceProcessor(self)
        self.evoked_processor = EvokedPotentialProcessor(self)
        self.noise_monitor = NoiseMonitor(self)
        # Recording state
        self.recording: RecordingBuffer | None = None
        self._recording_target = {}          # folder, name, extension, trigger_out
        self.last_saved_path: Path | None = None

    # =======================================================================
    # State helpers
    # =======================================================================
    @property
    def is_connected(self) -> bool:
        return self.device is not None and self.device.is_connected()

    @property
    def is_streaming(self) -> bool:
        return self.worker is not None

    @property
    def is_recording(self) -> bool:
        return self.recording is not None

    # =======================================================================
    # Configuration
    # =======================================================================
    def set_configuration(self, config: AcquisitionConfig) -> bool:
        """Store a new configuration and notify the tabs (not allowed while streaming).

        Called by: main_window (Setup tab 'Apply configuration' and before streaming).
        """
        if self.is_streaming:
            self.error_occurred.emit("Configuration", "Stop streaming before changing the configuration.")
            return False
        # Keep the detected probe types (they come from the device, not the user)
        for probe, code in zip(config.probes, self.detected_probe_types):
            if self.is_connected:
                probe.probe_type_code = code
        self.config = config
        self.force_processor.set_sampling_frequency(config.sampling_frequency)
        self.noise_monitor.configure(config)
        self.configuration_changed.emit(config)
        return True

    # =======================================================================
    # Connection
    # =======================================================================
    def _create_device(self, config: AcquisitionConfig) -> BaseDevice:
        """Real device or simulator depending on the Setup tab checkbox."""
        if config.simulate:
            return SimulatedNovecentoDevice(
                replay_file=config.simulation_file,
                force_aux_index=config.force_aux_index if config.force_aux_index is not None else 0,
                trigger_aux_index=config.trigger.aux_index)
        return NovecentoDevice(config.device_ip, config.device_port)

    def connect_device(self, config: AcquisitionConfig) -> bool:
        """Connect, read firmware / battery / connected probes.

        Called by: main_window (toolbar 'Connect & detect probes').
        """
        if self.is_streaming:
            return False
        self.disconnect_device()
        try:
            self.status_message.emit("Connecting to the device...")
            device = self._create_device(config)
            device.connect()
            self.firmware_version = device.get_firmware_version()
            self.battery_level = device.get_battery_level()
            self.detected_probe_types = device.get_probe_types()
        except DeviceError as exc:
            self.device = None
            self.connection_changed.emit(False, "Not connected")
            self.error_occurred.emit("Connection error", str(exc))
            return False
        self.device = device
        description = f"{self.firmware_version} | battery {self.battery_level}%"
        self.connection_changed.emit(True, description)
        self.probes_detected.emit(list(self.detected_probe_types))
        self.status_message.emit("Connected: " + description)
        return True

    def disconnect_device(self) -> None:
        """Stop streaming (if needed) and close the connection."""
        if self.is_streaming:
            self.stop_streaming()
        if self.device is not None:
            self.device.disconnect()
            self.device = None
            self.connection_changed.emit(False, "Not connected")

    # =======================================================================
    # Streaming
    # =======================================================================
    def start_streaming(self, config: AcquisitionConfig) -> bool:
        """Send the configuration, start the worker thread.

        Called by: main_window (toolbar 'Start streaming').
        """
        if self.is_streaming:
            return True
        if not self.is_connected and not self.connect_device(config):
            return False
        if not self.set_configuration(config):
            return False
        cfg = self.config
        if not cfg.active_probes() and not cfg.enabled_aux_channels():
            self.error_occurred.emit("Nothing to acquire",
                                     "Enable at least one probe or one auxiliary channel in the Setup tab.")
            return False
        self.layout = protocol.compute_packet_layout(cfg)
        converter = RawToPhysicalConverter(cfg)
        try:
            self.device.start_acquisition(protocol.build_configuration_string(cfg, start_acquisition=True))
        except DeviceError as exc:
            self.error_occurred.emit("Start streaming", str(exc))
            return False
        self._start_worker(converter)
        self.status_message.emit("Streaming. " + self.layout.describe())
        self.streaming_changed.emit(True)
        return True

    def _start_worker(self, converter: RawToPhysicalConverter) -> None:
        """Create the AcquisitionWorker and connect its signals."""
        self.worker = AcquisitionWorker(self.device, self.layout, converter,
                                        stall_timeout_s=self.STALL_TIMEOUT_S)
        self.worker.chunk_ready.connect(self._on_chunk_received)
        self.worker.stream_stalled.connect(self._on_stream_stalled)
        self.worker.stream_error.connect(self._on_stream_error)
        self.worker.statistics.connect(self.statistics)
        self.worker.start(QtCore.QThread.HighPriority)

    def stop_streaming(self) -> None:
        """Stop recording (saving it), stop the worker and the device acquisition."""
        if self.is_recording:
            self.stop_recording(save=True)
        if self.worker is not None:
            self.worker.request_stop()
            self.worker.wait(3000)
            self.worker = None
        if self.device is not None:
            try:
                self.device.stop_acquisition(protocol.build_configuration_string(self.config, False))
            except DeviceError:
                pass
        self.force_processor.cancel_measurement()
        self.noise_monitor.cancel_rest_check()
        self.streaming_changed.emit(False)
        self.status_message.emit("Streaming stopped")

    def simulate_stall(self) -> None:
        """Menu Tools -> 'Simulate data stall' (only meaningful with the simulator)."""
        if isinstance(self.device, SimulatedNovecentoDevice):
            self.device.simulate_stall()
            self.status_message.emit("Simulator: data transmission stopped on purpose")

    # =======================================================================
    # Recording
    # =======================================================================
    def start_recording(self, folder: str, file_name: str, extension: str,
                        duration_s: float | None = None, trigger_out: bool = False) -> bool:
        """Start storing the incoming chunks (begins with the next chunk).

        Called by: gui/recording_panel (Start recording) and gui/force_feedback_tab
        (when 'record with trajectory' is checked).
        """
        if not self.is_streaming:
            self.error_occurred.emit("Recording", "Start streaming before recording.")
            return False
        if self.is_recording:
            return True
        if not folder:
            self.error_occurred.emit("Recording", "Select a folder to save the data.")
            return False
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.error_occurred.emit("Recording", f"Cannot create folder {folder}: {exc}")
            return False
        self.recording = RecordingBuffer(self.config, duration_s)
        self._recording_target = {"folder": folder, "name": file_name or "recording",
                                  "extension": extension, "trigger_out": trigger_out}
        if trigger_out:
            self._set_trigger_out(True)
        self.recording_changed.emit(True)
        self.status_message.emit("Recording started")
        return True

    def stop_recording(self, save: bool = True, interrupted: bool = False, reason: str = "") -> Path | None:
        """Stop the recording and (normally) save it. Returns the saved path."""
        if self.recording is None:
            return None
        buffer, self.recording = self.recording, None
        if self._recording_target.get("trigger_out"):
            self._set_trigger_out(False)
        self.recording_changed.emit(False)
        if not save or buffer.n_samples == 0:
            self.status_message.emit("Recording discarded (no samples)" if save else "Recording discarded")
            return None
        return self._save_recording(buffer, interrupted, reason)

    def _save_recording(self, buffer: RecordingBuffer, interrupted: bool, reason: str) -> Path | None:
        """Finalize the buffer and write the file."""
        target = self._recording_target
        name = target["name"] + ("_interrupted" if interrupted else "")
        fp = self.force_processor
        force_info = {
            "offset": fp.offset,
            "mvc": fp.mvc if fp.mvc > 0 else np.zeros((0, 0)),
            "units": "%MVC" if fp.is_normalized else
                     f"{self.config.force_channel().unit if self.config.force_channel() else ''} (offset removed)",
            "trajectory": fp.last_trajectory.to_dict() if fp.last_trajectory is not None else None,
        }
        extra = {"interrupted": bool(interrupted), "interruption_reason": reason,
                 # last rest check of the Noise check tab ([] if none)
                 "noise_check": self.noise_monitor.saved_result()}
        try:
            recorded = buffer.finalize()
            structure = data_saver.build_output_structure(recorded, self.config, force_info, extra)
            path, warnings = data_saver.save_recording(structure, target["folder"], name, target["extension"])
        except Exception as exc:  # noqa: BLE001 - never lose the error silently
            self.error_occurred.emit("Saving error", f"The recording could not be saved:\n{exc}")
            return None
        self.last_saved_path = path
        self.recording_saved.emit(str(path), warnings)
        self.status_message.emit(f"Saved {recorded.duration_s:.1f} s to {path}")
        return path

    def _set_trigger_out(self, high: bool) -> None:
        try:
            if self.device is not None:
                self.device.set_trigger_out(high)
        except DeviceError as exc:
            self.status_message.emit(f"Could not set TRIGGER OUT: {exc}")

    # =======================================================================
    # Slots connected to the worker
    # =======================================================================
    @QtCore.pyqtSlot(object)
    def _on_chunk_received(self, chunk: DataChunk) -> None:
        """Process one chunk (see module docstring for the order of operations)."""
        cfg = self.config
        trigger = compute_binary_trigger(chunk, cfg.trigger)
        force_raw = force_norm = force_target = None
        if cfg.force_aux_index is not None:
            force_raw = chunk.aux[:, cfg.force_aux_index].astype(np.float64)
            force_norm, force_target = self.force_processor.process(force_raw, chunk.first_sample_index)
        processed = ProcessedChunk(chunk, trigger, force_raw, force_norm, force_target)

        self.evoked_processor.process(processed)
        self.noise_monitor.process(processed)

        if self.recording is not None:
            finished = self.recording.append(processed)
            target = self.recording.target_duration_s
            self.recording_progress.emit(self.recording.duration_s, -1.0 if target is None else target)
            if finished:
                self.stop_recording(save=True)

        self.chunk_processed.emit(processed)

    @QtCore.pyqtSlot(float)
    def _on_stream_stalled(self, seconds: float) -> None:
        self._handle_interruption(f"No data received from the device for {seconds:.1f} s.")

    @QtCore.pyqtSlot(str)
    def _on_stream_error(self, message: str) -> None:
        self._handle_interruption(f"Data stream error: {message}")

    def _handle_interruption(self, reason: str) -> None:
        """Save the ongoing recording, stop streaming and warn the user."""
        saved_path = None
        if self.is_recording:
            saved_path = self.stop_recording(save=True, interrupted=True, reason=reason)
        if self.worker is not None:
            self.worker.request_stop()
            self.worker.wait(3000)
            self.worker = None
        if self.device is not None:
            try:
                self.device.stop_acquisition(protocol.build_configuration_string(self.config, False))
            except DeviceError:
                pass
        self.noise_monitor.cancel_rest_check()
        self.streaming_changed.emit(False)
        message = reason + "\n\nStreaming has been stopped."
        if saved_path is not None:
            message += f"\n\nThe data recorded until the interruption has been saved to:\n{saved_path}"
        else:
            message += "\n\n(No recording was in progress.)"
        message += "\n\nCheck the cable / device and start streaming again."
        self.stream_interrupted.emit(message)
