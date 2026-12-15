"""
main_window.py
==============

Main application window. It creates the AcquisitionController and the GUI
pieces and connects their signals. It contains (almost) no logic itself:
it is the "switchboard" of the application.

Layout
------
  Toolbar : [Connect & detect probes] [Start streaming] [Stop streaming]
  Tabs    : 1 Setup | 2 Streaming | 3 Force feedback | 4 Evoked potentials | 5 Noise check
  Bottom  : Recording panel (always visible)
  Status  : connection, data rate, messages

Signal wiring summary (see _connect_signals)
--------------------------------------------
SetupTab.connect_requested           -> _connect_device
SetupTab.apply_requested             -> controller.set_configuration
controller.configuration_changed     -> every tab .configure(config)
controller.chunk_processed           -> StreamingTab.on_chunk, ForceFeedbackTab.on_chunk
controller.streaming_changed         -> _on_streaming_changed (enable/disable widgets)
controller.recording_*               -> RecordingPanel
controller.stream_interrupted        -> _on_stream_interrupted (WARNING dialog)
RecordingPanel.start/stop            -> controller.start_recording / stop_recording
ForceFeedbackTab.record_with_trajectory_requested -> controller.start_recording
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from .. import __version__
from ..config.acquisition_config import AcquisitionConfig
from ..core.acquisition_controller import AcquisitionController
from .evoked_potentials_tab import EvokedPotentialsTab
from .force_feedback_tab import ForceFeedbackTab
from .noise_check_tab import NoiseCheckTab
from .recording_panel import RecordingPanel
from .setup_tab import SetupTab
from .streaming_tab import StreamingTab


class MainWindow(QtWidgets.QMainWindow):
    """Top-level window of the Novecento+ GUI."""

    def __init__(self, start_simulated: bool = False):
        super().__init__()
        self.setWindowTitle(f"Novecento+ acquisition GUI  v{__version__}")
        self.resize(1500, 950)
        self.controller = AcquisitionController(self)

        # --- tabs ----------------------------------------------------------
        self.setup_tab = SetupTab()
        self.streaming_tab = StreamingTab(self.controller.noise_monitor)
        self.force_tab = ForceFeedbackTab(self.controller.force_processor)
        self.evoked_tab = EvokedPotentialsTab(self.controller.evoked_processor)
        self.noise_tab = NoiseCheckTab(self.controller.noise_monitor)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.setup_tab, "1. Setup")
        self.tabs.addTab(self.streaming_tab, "2. Streaming")
        self.tabs.addTab(self.force_tab, "3. Force feedback")
        self.tabs.addTab(self.evoked_tab, "4. Evoked potentials")
        self.tabs.addTab(self.noise_tab, "5. Noise check")
        self.recording_panel = RecordingPanel()

        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.recording_panel)
        self.setCentralWidget(central)

        self._build_toolbar()
        self._build_menu()
        self._build_status_bar()
        self._connect_signals()

        if start_simulated:
            cfg = self.setup_tab.get_configuration()
            cfg.simulate = True
            cfg.force_aux_index = 0
            cfg.aux_channels[0].label = "Force"
            cfg.trigger.source, cfg.trigger.aux_index, cfg.trigger.threshold = "aux", 3, 2.0
            cfg.aux_channels[3].label = "Trigger"
            self.setup_tab.set_configuration(cfg)
        self.controller.set_configuration(self.setup_tab.get_configuration())
        self._on_streaming_changed(False)

    # =======================================================================
    # Construction
    # =======================================================================
    def _build_toolbar(self) -> None:
        toolbar = self.addToolBar("Acquisition")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        self.action_connect = toolbar.addAction("Connect && detect probes", self._connect_device)
        toolbar.addSeparator()
        self.action_start = toolbar.addAction("Start streaming", self._start_streaming)
        self.action_stop = toolbar.addAction("Stop streaming", self.controller.stop_streaming)
        toolbar.addSeparator()
        self.action_subject = toolbar.addAction("Detach / dock force feedback", self.force_tab.toggle_detached)
        for action in (self.action_start, self.action_stop):
            font = action.font()
            font.setBold(True)
            action.setFont(font)

    def _build_menu(self) -> None:
        menu_file = self.menuBar().addMenu("&File")
        menu_file.addAction("Load configuration...", self.setup_tab._load_configuration_file)
        menu_file.addAction("Save configuration...", self.setup_tab._save_configuration_file)
        menu_file.addSeparator()
        menu_file.addAction("Exit", self.close)
        menu_tools = self.menuBar().addMenu("&Tools")
        self.action_stall = menu_tools.addAction("Simulate data stall (simulator only)",
                                                 self.controller.simulate_stall)
        menu_help = self.menuBar().addMenu("&Help")
        menu_help.addAction("About", self._show_about)

    def _build_status_bar(self) -> None:
        self.label_connection = QtWidgets.QLabel("Not connected")
        self.label_stats = QtWidgets.QLabel("")
        self.statusBar().addPermanentWidget(self.label_stats)
        self.statusBar().addPermanentWidget(self.label_connection)

    def _connect_signals(self) -> None:
        c = self.controller
        # Setup tab
        self.setup_tab.connect_requested.connect(self._connect_device)
        self.setup_tab.apply_requested.connect(c.set_configuration)
        # Controller -> GUI
        c.connection_changed.connect(self._on_connection_changed)
        c.probes_detected.connect(self.setup_tab.set_detected_probes)
        c.configuration_changed.connect(self._on_configuration_changed)
        c.streaming_changed.connect(self._on_streaming_changed)
        c.chunk_processed.connect(self.streaming_tab.on_chunk)
        c.chunk_processed.connect(self.force_tab.on_chunk)
        c.recording_changed.connect(self.recording_panel.set_recording)
        c.recording_progress.connect(self.recording_panel.update_progress)
        c.recording_saved.connect(self._on_recording_saved)
        c.stream_interrupted.connect(self._on_stream_interrupted)
        c.error_occurred.connect(self._show_error)
        c.status_message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        c.statistics.connect(self._on_statistics)
        # Recording panel
        self.recording_panel.start_recording_requested.connect(self._start_recording)
        self.recording_panel.stop_recording_requested.connect(lambda: c.stop_recording(save=True))
        # Force tab
        self.force_tab.record_with_trajectory_requested.connect(self._start_recording_with_trajectory)
        self.force_tab.stop_recording_requested.connect(lambda: c.stop_recording(save=True))

    # =======================================================================
    # Actions
    # =======================================================================
    def _connect_device(self) -> bool:
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            return self.controller.connect_device(self.setup_tab.get_configuration())
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _start_streaming(self) -> None:
        """Connect if necessary (detect probes first), then start with the Setup tab configuration."""
        cfg = self.setup_tab.get_configuration()
        needs_new_connection = (not self.controller.is_connected
                                or getattr(self.controller.device, "is_simulated", False) != cfg.simulate)
        if needs_new_connection and not self._connect_device():
            return
        started = self.controller.start_streaming(self.setup_tab.get_configuration())
        if started and self.tabs.currentWidget() is self.setup_tab:
            self.tabs.setCurrentWidget(self.streaming_tab)     # jump to the live display

    def _start_recording(self, folder: str, name: str, extension: str, duration_s: float,
                         trigger_out: bool) -> None:
        self.controller.start_recording(folder, name, extension, duration_s if duration_s > 0 else None,
                                        trigger_out)

    def _start_recording_with_trajectory(self, duration_s: float) -> None:
        if self.controller.is_recording:
            return
        folder, name, extension = self.recording_panel.current_target()
        self.controller.start_recording(folder, name, extension, duration_s,
                                        self.recording_panel.check_trigger_out.isChecked())

    # =======================================================================
    # Controller signal handlers
    # =======================================================================
    def _on_connection_changed(self, connected: bool, description: str) -> None:
        self.label_connection.setText(("Connected: " if connected else "") + description)
        self.setup_tab.set_device_info(description)

    def _on_configuration_changed(self, config: AcquisitionConfig) -> None:
        self.streaming_tab.configure(config)
        self.force_tab.configure(config)
        self.evoked_tab.configure(config)
        self.noise_tab.configure(config)

    def _on_streaming_changed(self, streaming: bool) -> None:
        self.action_start.setEnabled(not streaming)
        self.action_stop.setEnabled(streaming)
        self.action_connect.setEnabled(not streaming)
        self.action_stall.setEnabled(streaming and bool(getattr(self.controller.device, "is_simulated", False)))
        self.setup_tab.set_editable(not streaming)
        self.streaming_tab.set_streaming(streaming)
        self.force_tab.set_streaming(streaming)
        self.noise_tab.set_streaming(streaming)
        self.recording_panel.set_streaming(streaming)
        if not streaming:
            self.label_stats.setText("")

    def _on_statistics(self, stats: dict) -> None:
        self.label_stats.setText(f"{stats['bytes_per_s'] / 1024:.0f} kB/s | "
                                 f"streamed {stats['seconds_streamed']:.0f} s")

    def _on_recording_saved(self, path: str, warnings: list) -> None:
        self.recording_panel.show_saved_file(path)
        self.recording_panel.increment_file_name()
        if warnings:
            QtWidgets.QMessageBox.information(self, "Recording saved", path + "\n\n" + "\n".join(warnings))

    def _on_stream_interrupted(self, message: str) -> None:
        """WARNING prompt when data stop streaming (the data were already saved by the controller)."""
        QtWidgets.QApplication.beep()
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, "Data streaming interrupted", message,
                                    QtWidgets.QMessageBox.Ok, self)
        box.setWindowModality(QtCore.Qt.WindowModal)
        box.show()
        self._interruption_box = box           # keep a reference (non-blocking dialog)

    def _show_error(self, title: str, message: str) -> None:
        QtWidgets.QMessageBox.warning(self, title, message)

    def _show_about(self) -> None:
        QtWidgets.QMessageBox.about(
            self, "About",
            f"Novecento+ acquisition GUI v{__version__}\n\n"
            "Acquisition, visualisation, force feedback, evoked potentials and noise check for the\n"
            "OT Bioelettronica Novecento+ amplifier.\n\n"
            "Original program by Alejandro Pascual Valdunciel\n"
            "https://github.com/apvaldunciel/Novecento_GUI\n\n"
            f"Version {__version__} is a modified version of his program (see CHANGELOG.md), kept in the fork\n"
            "https://github.com/fnascimento-ucl/Novecento_GUI\n"
            "Its changes were designed and written with the help of Claude (Anthropic's AI assistant).\n\n"
            "Free software under the GNU General Public License v3.0, without any warranty.")

    # =======================================================================
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802 (Qt API)
        """Ask before closing while recording; always save and stop cleanly."""
        if self.controller.is_recording:
            answer = QtWidgets.QMessageBox.question(
                self, "Recording in progress",
                "A recording is in progress. Stop it, save the data and exit?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
            if answer != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
        self.controller.disconnect_device()      # stops streaming and saves any recording
        self.force_tab.close_subject_window()
        event.accept()
