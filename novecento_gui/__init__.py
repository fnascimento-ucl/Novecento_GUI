"""
novecento_gui
=============

Python GUI to configure, stream, visualise and record data from the
OT Bioelettronica **Novecento+** biosignal amplifier.

Package map (read top -> bottom to follow the data flow)
-------------------------------------------------------

config/                     Static definitions and the user configuration
    device_constants.py     Numbers taken from the Novecento+ manual / protocol
    grid_definitions.py     Electrode grid names + channel maps (fcn_get_n_grids_v02.m)
    acquisition_config.py   Dataclasses holding everything set in the Setup tab

device/                     Everything that talks to the amplifier
    crc8.py                 CRC8 checksum used by every command
    novecento_protocol.py   Build command bytes, compute the 2 ms packet layout,
                            split raw bytes into per-source integer arrays
    data_conversion.py      Integer arrays -> physical units (mV, V, quaternions)
    novecento_device.py     Real TCP connection to the Novecento+
    simulated_device.py     Software replica of the amplifier (for tests/demos)
    acquisition_worker.py   Background QThread that reads the socket, parses
                            the bytes and emits DataChunk objects

processing/                 Pure signal processing (no GUI code)
    ring_buffer.py          Fixed-size circular buffers for display
    downsampling.py         Decimation of the stream for visualisation
    filters.py              Notch / band-pass filters (offline and causal)
    trigger_detection.py    Binary trigger extraction and edge detection
    force_processing.py     Offset, MVC normalisation, target trajectories (trapezoid, triangle,
                            straight line, noise)
    matlab_random.py        Random numbers identical to MATLAB's rng(seed); randn (for the noise target)
    evoked_potentials.py    Epoch extraction, peak-to-peak, running averages
    noise_check.py          RMS of every EMG channel: live and rest check

data/                       Recording and saving
    data_chunk.py           DataChunk / ProcessedChunk containers
    recording_buffer.py     Accumulates chunks while recording
    data_saver.py           Builds the output structure (in the chosen file layout) and writes .mat / .pkl

core/
    acquisition_controller.py   Glue between device, processing, recording and
                                GUI. Owns the worker thread.

gui/                        PyQt5 widgets
    main_window.py          Main window with tabs, toolbar and recording panel
    setup_tab.py            Tab 1 - acquisition configuration
    streaming_tab.py        Tab 2 - live EMG / AUX display, RMS of every channel beside its trace
    force_feedback_tab.py   Tab 3 - force offset/MVC/trajectory controls
    force_feedback_window.py    Separate window shown to the subject
    evoked_potentials_tab.py    Tab 4 - triggered responses (MEP / H-reflex)
    noise_check_tab.py      Tab 5 - RMS of every channel on the electrode grid map
    recording_panel.py      Save path / filename / format / start-stop panel
    themes.py               Colour themes (UCL, Paediatric, Classic...), their checks, the user's settings file
    style.py                Colours and plotting styles of the chosen theme; applies a theme to the program
    appearance_dialog.py    View > Appearance...: choose, change, save and share themes
"""

# One number for the whole program: window title, Help > About and Info.software of every
# recording. Change it together with CHANGELOG.md (see "Making a new version" in the README).
# While the next version is being worked on, add ".dev0" (for example "1.2.0.dev0"): recordings
# made with unreleased code then say so.
__version__ = "1.1.0"
