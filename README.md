# Novecento+ acquisition GUI

> **Original program by [Alejandro Pascual Valdunciel](https://github.com/apvaldunciel).**
> His repository is [github.com/apvaldunciel/Novecento_GUI](https://github.com/apvaldunciel/Novecento_GUI); the program
> is his work, under his licence (see [License](#license)).
>
> **This is version 1.1.0, a modified version** kept on the branch `version-1.1.0`
> of a copy (fork) of his repository. Its changes were designed and written with
> the help of **Claude** (Anthropic's AI assistant). They are not part of the
> original repository and have not been reviewed by its author.
> See [What is new in version 1.1.0](#what-is-new-in-version-110) and
> [About this version](#about-this-version).

An open-source Python application to **configure, stream, visualise and record**
high-density EMG with the **OT Bioelettronica Novecento+** amplifier, with built-in
tools for two common experiments:

* **Force tracking with visual feedback**: offset removal, MVC normalisation and
  target trajectories (trapezoid, triangle, straight line, random "noise"
  fluctuations), shown on a feedback screen for the subject.
* **Evoked potentials** (MEPs, M-waves, H-reflexes): stimulus-locked responses,
  peak-to-peak amplitudes and running averages, updated after every stimulus.

Recordings are saved as Matlab `.mat` (or Python `.pkl`) files in a simple,
documented structure. A built-in **simulator** reproduces the amplifier's data
stream, so the whole program can be tried without hardware.

**Version 1.1.0** · [what changed in each version](CHANGELOG.md) ·
[download this version (ZIP)](https://github.com/fnascimento-ucl/Novecento_GUI/archive/refs/tags/v1.1.0.zip)

![Streaming tab](docs/images/streaming.png)

> **Disclaimer.** This is independent research software. It is not affiliated
> with or endorsed by OT Bioelettronica, and it is **not a medical device**: do
> not use it for diagnosis or patient monitoring.

---

## Contents

1. [What is new in version 1.1.0](#what-is-new-in-version-110)
2. [About this version](#about-this-version)
3. [Features](#features)
4. [Installation](#installation)
5. [Connecting the Novecento+](#connecting-the-novecento)
6. [Quick start](#quick-start)
7. [User guide](#user-guide)
8. [Output file format](#output-file-format)
9. [Troubleshooting](#troubleshooting)
10. [Versions](#versions)
11. [For developers](#for-developers)
12. [License](#license)

---

## What is new in version 1.1.0

With the default settings the program acquires and saves data as in 1.0.0, and
saved files keep every variable they had. What looks different from the start is
the colour theme: UCL by default, with *View > Theme > Classic* for the original
look. The complete list is in [CHANGELOG.md](CHANGELOG.md).

| New | In short | Where |
|---|---|---|
| **Noise check tab** | RMS of every EMG channel in µV, drawn as a map laid out like the electrode grid. Live, or measured for a few seconds with the subject at rest; channels above a threshold are flagged; the result can be saved with the recordings | [5. Noise check](#5-noise-check) |
| **RMS beside each streamed channel** | The RMS of the last second is written next to every trace, in red when above the threshold | [2. Streaming](#2-streaming) |
| **Newest evoked potential highlighted** | The traces of the newest stimulus turn purple and its title is shown on a purple banner | [4. Evoked potentials](#4-evoked-potentials) |
| **Saved file layout** | Choose how the EMG is written: `Data` or `EMG_MATRICE1`, `EMG_MATRICE2`…; samples × channels or channels × samples; mV or V; optionally as cells. `fsamp` and the amplifier settings (gain, bits, ADC range, LSB) are saved in every file | [1. Setup](#1-setup), [Output file format](#output-file-format) |
| **Force target types** | Besides the trapezoid: triangle, straight line, and a **noise** target (random fluctuations set by variability, cut-off frequency, duration and seed). The same seed gives the same target as the lab's MATLAB feedback tool | [3. Force feedback](#3-force-feedback) |
| **Colour themes** | *View > Theme* recolours the whole program at once, also while streaming: **UCL** (the default), **UCL pale purple**, **UCL dark purple**, **Paediatric** and **Classic** (the original look) | [Appearance and themes](#appearance-and-themes) |
| **Appearance window** | Change any colour, the feedback cursor (shape, size), the thickness of the feedback lines, the roundness of the buttons and the text size; keep your own themes and pass them to another computer as a file. The program says when text is hard to read or two lines look alike with red-green colour blindness | [Appearance and themes](#appearance-and-themes) |
| **Versions** | A version number in the window title, in *Help > About* and in every recording; a change log; one git tag per version | [Versions](#versions) |
| **Fixes** | Average evoked-potential plot showing values 1000 times too large; crash at the second *Start streaming*; EMG plots squashed into a strip when the Streaming tab was opened before streaming | [CHANGELOG.md](CHANGELOG.md) |

![Noise check tab](docs/images/noise_check.png)

![Noise force target](docs/images/force_noise_target.png)

![The built-in themes](docs/images/themes.png)

## About this version

* **Who wrote what.** The program is by
  [Alejandro Pascual Valdunciel](https://github.com/apvaldunciel)
  ([original repository](https://github.com/apvaldunciel/Novecento_GUI)). Version 1.1.0 adds the changes above to his
  version 1.0.0. They were made on 15 December 2026 in the fork
  [fnascimento-ucl/Novecento_GUI](https://github.com/fnascimento-ucl/Novecento_GUI), designed and written with the help of
  Claude (Anthropic's AI assistant).
* **Not the original.** These changes are not in the original repository and have
  not been reviewed by its author. The `main` branch of the fork is his version
  1.0.0, unchanged.
* **How it was checked.** With the built-in simulator (the tests in `tests/`) and,
  for the file layouts and the noise target, against MATLAB R2026b. It has **not
  yet been run on a Novecento+ amplifier**: try it with your set-up before relying
  on it for an experiment.
* **How to get it.** [Download version 1.1.0 as a ZIP](https://github.com/fnascimento-ucl/Novecento_GUI/archive/refs/tags/v1.1.0.zip)
  (or `git clone -b version-1.1.0 https://github.com/fnascimento-ucl/Novecento_GUI.git`) and follow
  [installation](#installation) option B or C. The standalone Windows program
  (option A) on the original repository's Releases page is version 1.0.0 and does
  not contain these changes.

---

## Features

| | |
|---|---|
| **Device** | TCP connection to the Novecento+ (default `169.254.1.10:23456`), automatic detection of the probes on IN1–IN10 (8 bipolar, 32/64/96 monopolar, 40 intramuscular), 16 rear-panel auxiliary channels (AUX1–4, load cells, EXT1–10), trigger BNC |
| **Setup** | Sampling frequency, per-probe electrode grid (list filtered by channel count, with channel maps), muscle label, gain, 16/24-bit resolution, high-pass filter, detection mode; AUX labels and unit scaling; force and trigger channels; analog output; **saved file layout** (names, shape and unit of the EMG in the file); save/load the configuration as JSON |
| **Streaming** | Live display of every probe (all channels stacked) and the AUX channels, decimated for display only (default 500 Hz); display-only band-pass/notch filters; RMS of every channel (µV) beside its trace |
| **Recording** | Manual or fixed-duration recordings (sample-accurate auto stop), `.mat` or `.pkl`, never overwrites a file, optional TRIGGER OUT high while recording |
| **Safety net** | If the data stream stops (cable, power...), the recording in progress is **saved immediately** and a warning tells you where |
| **Force feedback** | Offset (typed or measured), MVC (typed or "Record MVC" over 5 s), target trajectories with repetitions (trapezoid, triangle, straight line, or **noise**: seeded random fluctuations identical to the lab's MATLAB feedback tool), **scrolling view** with the current instant in the middle, **detachable feedback window** for the subject's screen (full screen; colours, cursor and line thickness from the theme) |
| **Evoked potentials** | Trigger from the BNC or any AUX channel; −5…50 ms window (adjustable); notch + band-pass (zero-phase); monopolar or **virtual bipolar** channels; 4 or 6 rotating stimulus plots; running average of all channels; peak-to-peak in an adjustable window |
| **Noise check** | RMS of every channel in µV, drawn on the layout of the electrode grid; live, or measured over a few seconds at rest and saved with the recordings; channels above a threshold are flagged |
| **Appearance** | Colour themes for the whole program (UCL, UCL pale purple, UCL dark purple, Paediatric, Classic); every colour adjustable; own themes kept per user and shared as files; text size |
| **Optional data** | Probe IMU quaternions, probe counters and device accessory channels (off by default) |
| **Simulator** | Same byte stream as the real device: EMG, force, triggers and evoked responses |

---

## Installation

Choose **one** of the three options.

| Option | For whom | Needs Python? |
|---|---|---|
| [A. Standalone Windows program](#a-standalone-windows-program-no-python-needed) | Just use the program | No |
| [B. Windows with Python](#b-windows-with-python-recommended-for-researchers) | Use it and change the code | Yes (installed for you) |
| [C. Conda or pip (Windows, Linux, macOS)](#c-conda-or-pip-any-operating-system) | Anaconda users, other operating systems | Yes |

### A. Standalone Windows program (no Python needed)

> The standalone program is **version 1.0.0** (the original). There is no
> standalone build of 1.1.0 yet: for 1.1.0 use option B or C.

1. Open the **[Releases](https://github.com/apvaldunciel/Novecento_GUI/releases)** page of the original repository and
   download `NovecentoGUI-windows.zip` (about 85 MB) from the latest release.
2. Unzip it anywhere you can write, e.g. `C:\NovecentoGUI` (avoid OneDrive or
   network folders: the program has many small files).
3. Double-click **`NovecentoGUI.exe`**.

Windows may warn that the program comes from an unknown publisher (the `.exe` is
not code-signed). Click **More info → Run anyway**. The first start can take a
while (see [Slow first start](#the-program-takes-long-to-start)).

### B. Windows with Python (recommended for researchers)

1. **Install Python 3.12** from <https://www.python.org/downloads/>.
   In the first installer screen, tick **"Add python.exe to PATH"**.
   (Python 3.9–3.12 all work.)
2. **Download the program**:
   [version 1.1.0 as a ZIP](https://github.com/fnascimento-ucl/Novecento_GUI/archive/refs/tags/v1.1.0.zip), and unzip it
   (or `git clone -b version-1.1.0 https://github.com/fnascimento-ucl/Novecento_GUI.git`). Avoid OneDrive folders if you can.
3. Double-click **`install_windows.bat`**. It creates a private Python
   environment (`.venv`) inside the folder and installs the packages
   (numpy, scipy, PyQt5, pyqtgraph, about 110 MB download). It takes a few
   minutes and needs internet.
4. Start the program by double-clicking **`run_novecento.bat`**.
   To try it without the amplifier, run `run_novecento.bat --simulate` from a
   command prompt in that folder.

<details>
<summary>The same steps typed in a command prompt</summary>

```bat
cd C:\path\to\novecento-gui
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py --simulate
```
</details>

### C. Conda or pip (any operating system)

**With Anaconda / Miniconda**, from an *Anaconda Prompt* in the repository folder:

```bash
conda env create -f environment.yml
conda activate novecento-gui
python main.py --simulate
```

The next times you only need `conda activate novecento-gui` and `python main.py`.

**With plain pip** (Linux / macOS, Python 3.9–3.12):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py --simulate
```

On Linux, Qt may need extra system libraries (on Ubuntu:
`sudo apt install libxcb-xinerama0 libxkbcommon-x11-0`).

> If you already have **Anaconda** with numpy, scipy, PyQt5 and pyqtgraph, you can
> skip the environment and simply run `python main.py` from an Anaconda Prompt.

---

## Connecting the Novecento+

1. Connect the Novecento+ **Ethernet** port to the PC (directly, or through a
   switch) and switch the device on.
2. The device's default address is **169.254.1.10**. A Windows PC connected
   directly with no fixed IP gets an automatic 169.254.x.x address, so both can
   talk. To check, open <http://169.254.1.10> in a browser: the device web
   page should appear.
3. Plug in the probes **before** starting streaming. The device only configures
   probes when communication starts, so after plugging a new probe, stop and
   start streaming again.
4. The first time, Windows Firewall may ask whether to allow the program on the
   network: allow it on private networks.

---

## Quick start

1. Start the program (`run_novecento.bat`, `NovecentoGUI.exe` or `python main.py`).
   Add `--simulate` to pre-select the simulator, or tick
   *Use simulated device* in the Setup tab.
2. **Setup tab** → **Connect & detect probes**. The detected probe appears on
   each input; choose the electrode grid, muscle, gain and resolution.
   Tick the AUX channels to record, choose the force channel and the trigger.
3. **Start streaming** (toolbar). The Streaming tab opens with the live signals.
4. In the **Recording** panel at the bottom: choose the folder and file name and
   press **Start recording** (optionally with a fixed duration).

---

## User guide

### 1. Setup

![Setup tab](docs/images/setup.png)

* **Device connection**: IP and port, or *Use simulated device*. The simulator
  can also replay a `.mat` file recorded with this program.
* **Acquisition**: sampling frequency (shared by all probes and AUX channels).
  The quaternions, probe counters and device accessory channels are always
  transmitted by the device but discarded unless you tick them.
* **Probes**: one row per input. *Electrode grid* lists the grids that fit the
  detected probe; its tooltip shows the channel map. *Gain* shows the input
  range and resolution for each option.
* **Auxiliary channels**: label, *scale* (your unit per Volt, e.g. N/V of your
  force amplifier) and unit. The force and trigger channels are always saved.
* **Force and trigger channels**: the trigger can be the TRIGGER BNC (digital) or
  any AUX channel with a threshold and edge.
* **Saved file layout**: how the EMG is written to the file. The recorded numbers
  are the same in every layout; only names, shape and unit change. Two presets:
  *Program default* (`Data`, samples × channels, mV) and *Lab pipeline*
  (`EMG_MATRICE1`, `EMG_MATRICE2`…, channels × samples, V); any other
  combination shows as *Custom*. See [Output file format](#output-file-format).
* **Load / Save configuration**: keep one JSON file per experiment (the file
  layout is stored in it too).

The configuration is locked while streaming.

### 2. Streaming

* Tick the probes and AUX panel to show; set the time window, display rate,
  channel spacing (or **Auto spacing**) and screen refresh rate.
* The band-pass and notch filters here affect **only the display**: the recorded
  data are never filtered by the program.
* **RMS beside each channel (µV)**: the number to the right of every trace is the
  RMS of the last second of that channel, rewritten twice per second. It is the
  same measurement as in the [Noise check](#5-noise-check) tab (full-rate signal,
  mean removed, 20–450 Hz unless changed there) and is **not** affected by the
  display filters above. Channels above the threshold set in the Noise check tab
  are written in red with a ▲. When the traces are too close together for a
  number on every row (many channels, small window), the font shrinks first and
  then only every 2nd, 4th... channel gets a value: enlarge the window, untick
  other probes, or open the Noise check tab to see all of them.

### 3. Force feedback

![Force feedback tab](docs/images/force_feedback.png)

1. **Offset**: with the subject relaxed, press **Measure offset (rest)**, or type it.
2. **MVC**: press **Record MVC** and ask for a maximal contraction. The maximum
   over 5 s (50 ms smoothing, offset removed) becomes the MVC. It can also be typed.
   From then on, the feedback is shown in **%MVC**.
3. **Trajectory**: choose the **Target type** and set its values; only the
   settings that type uses are shown, and the preview shows its shape.
   **Start trajectory** starts it, and also a recording of exactly the same
   duration if *Record during the trajectory* is ticked (both start on the same
   sample).

   | Target type | Settings |
   |---|---|
   | Trapezoid (default) | target (%MVC), rest, ramp up, plateau, ramp down, rest, repetitions |
   | Triangle | the same without plateau |
   | Straight line | level and duration |
   | Noise | level, rests, ramps, and the fluctuations: **Variability (SD)**, **Cut-off frequency**, duration, **Seed**, steady time before/after |

   **Noise target.** Rest → ramp up → steady → random fluctuations around the
   level → steady → ramp down → rest. *Variability (SD)* is the height of the
   fluctuations, the *cut-off frequency* makes them slower and smoother (low) or
   faster and rougher (high), and the *seed* selects which fluctuations: the
   same seed always gives the same target. It is built exactly like the "Noise"
   feedback of the lab's MATLAB tool (`feedback_SKILL_MSCA_SESSION_v2.m`):
   random numbers of MATLAB's `rng(seed); randn`, 3rd-order Butterworth low-pass
   run forwards and backwards (`filtfilt`), scaled to SD 1, on a 100 Hz grid.
   With the same values the target is the same curve as in MATLAB (compared
   with MATLAB R2026b: differences below 10⁻⁹ %MVC). *Ready-made setting*
   fills in the two settings built into that tool. Three things to know:

   * The ramps are given as a time here and as a slope in the MATLAB tool:
     time = level / slope.
   * The MATLAB tool takes a total window and centres the contraction in it.
     Here the rests are set directly and *Total duration* shows the sum.
   * The fluctuations do not start and end at the level, so the target has a
     small step where they begin and where they stop. The MATLAB tool does the
     same; it is kept so that the targets are identical.

   The straight line is identical to the MATLAB tool's; triangle and trapezoid
   are the same shapes with ideal ramps (the MATLAB tool's are sampled at
   100 Hz, half a sample earlier: 0.025 %MVC at 5 %MVC/s).

   ![Noise force target](docs/images/force_noise_target.png)

   *A noise target in the whole-trial view: yellow = target, blue = force.*
4. **Display**: by default the view *scrolls*: the current instant stays in the
   middle and the target moves from right to left (±5 s, adjustable), which
   gives precise control even in long trials. *Whole trial* shows the full
   trajectory on a fixed axis.
5. **Detach feedback panel** moves the feedback into its own window, opened on a
   second screen if there is one. **F11** toggles full screen. All other tabs
   keep working. Close the window to dock it back.

![Detached feedback window](docs/images/feedback_window.png)

### 4. Evoked potentials

![Evoked potentials tab](docs/images/evoked_potentials.png)

* Tick **Enable evoked potential detection**. The trigger is the one chosen in
  the Setup tab.
* Add channels: **Monopolar** (one channel) or **Virtual bipolar (A − B)**, two
  channels of the same grid subtracted.
* Each stimulus goes into the next of the **4 or 6 subplots**; when all are used,
  the oldest is overwritten. Every subplot overlays all channels, with their
  peak-to-peak values in the title (same colours). The **newest** stimulus is
  highlighted: its traces turn purple and its title is shown on a filled purple
  banner (▶ NEW); it returns to the usual colours when the next stimulus arrives.
* The bottom plot shows the **running average** of each channel.
* Settings: display window (default −5 … 50 ms), peak-to-peak window (yellow
  band), minimum interval between triggers, 50/60 Hz notch, band-pass
  (default 10–500 Hz, zero-phase), baseline removal, adaptive or fixed y-axis.
* **Reset averages** clears everything and restarts the stimulus count.

### 5. Noise check

![Noise check tab](docs/images/noise_check.png)

Shows the **RMS of every EMG channel in µV**, measured on the full-rate signal
after removing the mean. The number is noise only while the muscle is relaxed;
during a contraction it is the EMG amplitude.

* Probes with an electrode grid that has a channel map (chosen in the Setup tab)
  are drawn as a **map laid out like the grid**: one cell per electrode, darker =
  higher RMS, with the channel number and the value inside when they fit. Other
  probes (no grid chosen, linear arrays, bipolar probes) are drawn as **bars**.
  Hover over a cell or a bar to read its channel and value.
* **Live** shows the RMS of the last second, refreshed twice per second: useful
  while fitting the grid.
* **Start rest check**: ask the subject to relax and press it. The signal is
  measured for the chosen duration (default 5 s) and the result is then **frozen**
  on screen under a purple banner; *Live* switches back to the running signal.
* Channels above the **threshold** (default 15 µV, adjustable) get a red frame
  and a ▲, and are listed in the left panel, worst first. The colour scale runs
  from 0 to twice the threshold.
* *Band-pass 20–450 Hz before measuring* (on by default) gives the noise inside
  the EMG band; unticked, the raw signal is used. Power-line interference is
  never removed, because it is part of the noise. Recorded data are not affected.
* With *Save the last rest check with the recordings* ticked, every recording
  saved afterwards contains the result in `Info.noise_check`. The result is
  dropped when the probes or their settings change.
* Some stored grid maps repeat one channel or leave one out (a 13 × 5 grid has
  65 positions for 64 channels). Such channels are named under the maps, and a
  channel that is not in the map is listed there with its value.

### Recording panel (always visible)

* Folder, file name and format (`.mat` / `.pkl`).
* *Stop automatically after N s* for fixed-duration recordings.
* If a file with the same name exists, `_001`, `_002`... is added: nothing is
  ever overwritten. After each recording a trailing number in the name is
  increased (`trial01` → `trial02`).
* **If the data stream stops** while recording, the data are saved at once as
  `<name>_interrupted.mat` and a warning explains what happened.

### Appearance and themes

A theme sets the colours of everything: windows, tabs and buttons, the plots and
their traces, the highlight of the newest evoked potential, the colour scale of
the noise map, and what the subject sees on the feedback screen.

**Choosing a theme.** *View > Theme*. The change is immediate, also while
streaming or recording, and is remembered the next time the program starts.

| Theme | Looks like | Meant for |
|---|---|---|
| **UCL** (default) | White, dark purple text and header, bright purple for what is selected. Subject feedback: dark purple, mid purple target, heritage blue force | Everyday use |
| **UCL pale purple** | The same on a pale purple background | A softer screen |
| **UCL dark purple** | Dark purple windows and plots, white text, heritage blue highlights | A dim room |
| **Paediatric** | Cream and sky blue, rounder buttons. Subject feedback: a pink star follows a thick yellow path on night blue | Recordings with children |
| **Classic** | Standard grey windows, dark grey subject feedback | The original look (1.0.0) |

(Picture of the five themes: [above](#what-is-new-in-version-110).)

The UCL themes use the colours of the
[UCL visual guidelines](https://www.ucl.ac.uk/brand-and-experience/brand/visual-guidelines/colour)
and only the pairs of text and background colour listed there as accessible.
The trace colours of the four new themes stay distinguishable with red-green
colour blindness; Classic keeps the original ones, in which traces 2 and 3 (red
and green) do not.

**Changing a theme.** *View > Appearance...* opens a window that can stay open
beside the main window:

![Appearance window](docs/images/appearance_window.png)

* Click a colour to change it. The whole program follows at once, so open the tab
  you care about (or detach the feedback window) and adjust while looking at it.
* *Traces* are the colours of probes and channels in order; *Newest stimulus* the
  colours of the highlighted evoked potential; *Noise map* the scale from low to
  high RMS.
* *Subject feedback* also sets the **cursor** (circle, star, diamond...), its
  size and the thickness of the target and force lines.
* *Colour the windows, buttons and tabs*, unticked, keeps the standard grey
  windows and applies the theme only to the plots, the start / stop buttons and
  the subject feedback.
* Under the colours, the window says whether everything can be read: text with
  too little contrast, faint lines, and lines that look alike with red-green
  colour blindness are listed there. These are warnings, not limits.
* **Built-in themes are never altered.** The first change makes a copy called
  "My UCL" (or "My Paediatric"...), which becomes the chosen theme; *Copy as my
  theme* does the same without changing anything. *Rename...* and *Delete* work
  on your own themes.
* **Sharing.** *Export...* saves the chosen theme to a `.json` file; *Import...*
  on another computer adds it to the themes there.
* **Text size and font** apply to the whole program from its next start.

**Where this is kept.** In `appearance.json`, one per user of the computer:
`%APPDATA%\NovecentoGUI` on Windows, `~/.config/NovecentoGUI` elsewhere. It is
outside the program folder, so it survives an update. To go back to the original
state, delete that file. Recordings and configuration files do not depend on
the theme.

---

## Output file format

All signals share the same time base (the sampling frequency). Variables that
do not apply (for example no force channel) are saved as empty arrays `[]`.

| Variable | Content |
|---|---|
| `Data` | samples × channels, EMG in **mV**; probes concatenated in input order (IN1 → IN10) |
| `SamplingFrequency`, `fsamp` | Hz (the same number under both names; `fsamp` can be turned off) |
| `gridname` | cell (grids × 1) with the electrode grid of each probe |
| `muscles` | cell (grids × 1) with the muscle labels |
| `ref_signal` | 1 × N force with offset removed and normalised to MVC (**%MVC**) |
| `Trigger` | N × 1 binary trigger (0/1) |
| `AUXchannels.Aux1 … Aux16` | N × 1, each recorded rear-panel channel in your unit; `aux_labels` describes them |
| `AUXchannels.force{1}` | `.path` (= ref_signal), `.path_target` (target trajectory, NaN outside it), `.path_fsamp`, `.raw` (force before offset/MVC), `.offset`, `.MVC`, `.units`, `.channel`, `.trajectory_parameters` (the settings of the target: `.shape`, level, times, repetitions and, for a noise target, `.noise_seed`, `.noise_sd`, `.noise_cutoff_hz`, `.noise_duration_s`, `.noise_hold_s`, `.noise_rate_hz`) |
| `AUXchannels.Trigger` | raw signal used to detect the trigger |
| `AUXchannels.Quaternions` | cell (1 × grids), each N × 4 `[W X Y Z]`, only if enabled |
| `AUXchannels.ProbeCounters` | cell (1 × grids), each N × 2, only if enabled |
| `AUXchannels.DeviceAccessory` | N × 4 device counters / status bits, only if enabled |
| `Info` | date, duration, software version, interruption flag, `emg_units`, `emg_layout` and the full configuration (JSON text) |
| `Info.amplifier` | settings of each probe, 1 × grids each, in the order of `gridname`: `.probes`, `.gain`, `.bits`, `.adc_range_V`, `.input_range_mV`, `.high_pass_filter`, and **`.lsb_V` / `.lsb_uV` = the conversion factor that was applied** (EMG = counts × lsb) |
| `Info.noise_check` | last rest check of the Noise check tab, `[]` if none: `.rms_uV` cell (1 × grids), each 1 × channels in **µV**; `.date`, `.duration_s`, `.bandpass_hz`, `.probes`, `.units` |

**Other layouts** (Setup tab, *Saved file layout*). Only the EMG variables change:

| Option | Choices |
|---|---|
| EMG saved as | one matrix `Data` with all probes side by side (default), **or** one matrix per probe named `EMG_MATRICE1`, `EMG_MATRICE2`… (number = position in `gridname` / `muscles`). In this case `EMG_MATRICE1`…`EMG_MATRICE6` always exist, `[]` when unused, and `Data` is not written |
| Shape | samples × channels (default) or channels × samples |
| Unit | mV (default) or V; the unit used is written in `Info.emg_units` |
| Cell | each `EMG_MATRICEn` as a plain matrix (default) or as a 1 × 1 cell read with `EMG_MATRICE1{1}` |
| `fsamp` | written by default |

With the *Lab pipeline* preset: `load(file)` gives `EMG_MATRICE1` (channels ×
samples, V) and `fsamp` directly.

Two things do **not** change with the layout:

* **Channel order.** Rows / columns are always in amplifier input order (channel 1
  of the probe first). They are *not* rearranged to the electrode positions of
  the grid, and no `pchan` / `SIG` variables are written.
* **The conversion to volts.** The EMG is saved already converted with the
  factor in `Info.amplifier.lsb_V`, which follows the manual:
  `lsb = adc_range × comp / (gain × 2^24)`, with `comp` = 8 at 16 bit and 2 at
  24 bit (table values rounded to 4 digits, up to 0.04 % from the formula).
  `adc_range / (gain × 2^bits)` with the stored gain and bits does **not** give
  this factor (it is 32 × larger at 16 bit and half of it at 24 bit), so use
  `lsb_V` itself: `counts = EMG / lsb`.

The simulator's replay reads only files saved with the default layout.

Reading a file in Matlab:

```matlab
S = load('subject01_trial01.mat');
t = (0:size(S.Data,1)-1) / S.SamplingFrequency;
plot(t, S.Data(:, 1));                 % first EMG channel (mV)
force = S.AUXchannels.force{1};        % force struct
```

and in Python:

```python
from scipy.io import loadmat
S = loadmat("subject01_trial01.mat", squeeze_me=True, struct_as_record=False)
emg, fs = S["Data"], S["SamplingFrequency"]
```

`.pkl` files contain the same structure as a Python dictionary
(`pickle.load(open(path, "rb"))`).

Matlab v5 `.mat` files are limited to 2 GB per variable. Larger `Data` is saved
in single precision; for longer recordings use `.pkl`.

---

## Troubleshooting

### The program takes long to start

On some Windows computers the **first** start after a reboot or an antivirus
update can take from tens of seconds to a few minutes; the next starts take a
few seconds. The time is not spent by the program but by the **antivirus**
(e.g. Microsoft Defender), which scans every scientific-library file (numpy,
scipy, Qt) the first time it is loaded. As an example, on a university laptop
with Defender for Endpoint, loading the libraries of a freshly installed
environment took 182 s the first time and 1.9 s immediately afterwards. A
splash window shows that the program is loading.

To make every start fast, ask your IT department to exclude the program folder
(or the Python/Anaconda folder) from real-time scanning. Running it as `.exe`,
from the command prompt or from an IDE makes little difference: the same library
files are loaded in all cases.

### Cannot connect to the device

* Check that <http://169.254.1.10> opens the device web page. If not, check the
  cable, that the device is ON, and that the PC network adapter has a
  169.254.x.x address (or set it manually to e.g. `169.254.1.20`, mask `255.255.0.0`).
* Check that no other program (e.g. OTBioLab) is connected to the device.
* Allow the program in the Windows Firewall.

### A probe shows garbled signals / wrong number of channels

Stop and start streaming after connecting probes (the device configures
probes only when communication starts). See also
[Points to verify with new hardware](#points-to-verify-with-new-hardware).

### `This application failed to start because no Qt platform plugin could be initialized`

The PyQt5 installation is incomplete or mixed with another Qt. Reinstall it
inside the environment: `python -m pip install --force-reinstall PyQt5`.

### `install_windows.bat` says Python was not found

Install Python from python.org and tick **Add python.exe to PATH**. The
`python` command that opens the Microsoft Store is not a real Python.

---

## Versions

| Version | Date | In short |
|---|---|---|
| **1.1.0** | 2026-12-15 | Noise check tab, RMS beside each streamed channel, newest evoked potential highlighted, selectable saved file layout (`EMG_MATRICE1`…, `fsamp`, amplifier settings), force target types (triangle, straight line, noise), colour themes for the whole program (UCL, UCL pale purple, UCL dark purple, Paediatric, Classic) with an Appearance window to change and share them, three fixes. Modified version, made in a fork |
| 1.0.0 | 2026-12-15 | First public version, by Alejandro Pascual Valdunciel |

The full list for each version is in [CHANGELOG.md](CHANGELOG.md).

* **Which version am I running?** It is in the window title and in *Help > About*.
* **Which version made this recording?** `Info.software` in the file
  (for example `novecento_gui 1.1.0`).
* **Getting an older version.** Every version is a git tag, which is a snapshot of
  the whole folder as it was: `git checkout v1.0.0` (and `git checkout main` to come
  back), or download it from the [Tags](../../tags) page. Nothing is ever overwritten, so there is no need to keep
  copies of the folder by hand.
* **An older version in its own folder, beside this one** (to compare, or to run
  both): `git worktree add ../Novecento_GUI_v1.0.0 v1.0.0` makes that folder with
  exactly the files of 1.0.0; `git worktree remove ../Novecento_GUI_v1.0.0` deletes
  it again.
* The standalone Windows program of a release contains the features of that
  version; features of a later version need a later download (or option B or C of
  the installation).

---

## For developers

### Code structure

Every module starts with a docstring explaining what it does, **who calls it
and what it calls**. Following the data from the device to the file:

```
main.py                              entry point (splash screen, main window)
novecento_gui/
  config/device_constants.py         numbers from the device manual and protocol
  config/grid_definitions.py         electrode grids and channel maps
  config/acquisition_config.py       dataclasses edited by the Setup tab (+ JSON)
  device/crc8.py                     CRC8 of the commands
  device/novecento_protocol.py       configuration string, 2 ms packet layout, byte parsing
  device/novecento_device.py         TCP connection to the real device
  device/simulated_device.py         simulator producing the same byte stream
  device/acquisition_worker.py       thread: read -> parse -> convert -> emit; stall watchdog
  device/data_conversion.py          integers -> mV / V / quaternions
  core/acquisition_controller.py     glue: device, worker, processing, recording, GUI signals
  processing/                        ring buffer, decimation, filters, triggers, force and target
                                     trajectories, MATLAB-compatible random numbers, evoked potentials,
                                     channel noise
  data/                              data chunks, recording buffer, .mat / .pkl writer
  gui/                               main window, the 5 tabs, recording panel, feedback window
  gui/themes.py                      colour themes, their checks, the user's appearance settings file
  gui/style.py                       applies a theme: palette, style sheet, plot colours
  gui/appearance_dialog.py           the Appearance window
tests/                               protocol, end-to-end and GUI tests
docs/make_figures.py                 draws the pictures of this README with the simulator
packaging/                           PyInstaller recipe for the Windows .exe
```

### Running the tests

From the repository folder, with the environment active:

```bash
python tests/test_protocol.py      # CRC, configuration string, packet sizes, simulator round trip
python tests/test_controller.py    # stream -> record .mat/.pkl -> reload, evoked p2p, stall auto-save
python tests/test_noise_check.py   # per-channel RMS (live and rest check) against signals of known RMS
python tests/test_save_layout.py   # file layouts (Data / EMG_MATRICE1..., shape, unit, cell) and Info.amplifier
python tests/test_matlab_random.py # random numbers identical to MATLAB's rng(seed); randn / rand
python tests/test_force_targets.py # target types; noise target against the MATLAB feedback tool's values
python tests/test_themes.py        # themes: colours readable, theme files, the settings file (no window)
python tests/test_gui_smoke.py     # the whole GUI with the simulator; screenshots in tests/screenshots
python tests/test_gui_themes.py    # every theme applied while streaming; the Appearance window
```

The tests never read or write your own appearance settings: they use the default
theme and a temporary folder. To add a built-in theme, add it to `BUILT_IN` in
`novecento_gui/gui/themes.py`; `test_themes.py` then checks its colours.

### Building the Windows `.exe`

After option B of the installation:

```bat
packaging\build_exe.bat
```

The result is the folder `dist\NovecentoGUI` (with `NovecentoGUI.exe` inside).
Zip that folder as `NovecentoGUI-windows.zip` and attach it to a
[GitHub Release](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository).
It is a one-folder build on purpose: a one-file `.exe` unpacks all libraries to
a temporary folder at every start, which antivirus software rescans each time.

### Making a new version

1. Choose the number (see the top of [CHANGELOG.md](CHANGELOG.md): fix, new feature
   or change of the saved files).
2. Write it in three places: `__version__` in `novecento_gui/__init__.py`, a new
   section at the top of `CHANGELOG.md` listing what changed, and the version line
   and table of this README.
3. Run the tests (above). If a tab looks different, draw the pictures of this
   README again: `python docs/make_figures.py` (about two and a half minutes,
   nothing appears on screen).
4. Commit, tag and publish:

   ```bash
   git commit -am "Version 1.2.0"
   git tag -a v1.2.0 -m "Version 1.2.0"
   git push origin main --tags
   ```

5. For a standalone Windows program, build it (above) and attach
   `NovecentoGUI-windows.zip` to a GitHub Release made from the tag.

Commit work in progress as often as you like between versions; only step 4 gives
it a number.

### Points to verify with new hardware

The protocol implementation follows OT Bioelettronica's documentation
(*Novecento+ configuration protocol v2.3*, *User manual v1.6*) and their public
Python example. A few details are not fully specified there:

* **Probe packet sizes**: computed as (channels + 6) × bytes × Fs/500, the formula
  of OT's example script. It matches the manual for 32/64/96-channel probes;
  the manual's tables for the 8-bipolar and 40-intramuscular probes give smaller
  sizes. If those probes show garbled data, check
  `novecento_protocol.compute_packet_layout`.
* **Channel order inside a probe packet**: assumed `[bio…, qW, qX, qY, qZ, acc1, acc2]`.
* **AUX conversion**: AUX1–4 use 5/2¹⁶/0.5 V per bit (as OT's example). The
  offset/sign of LOADCELL and EXT channels is not documented: check with a
  known voltage and adjust the scale in the Setup tab, or
  `device_constants.AUX_RAW_TO_VOLTS`.
* **Analog output source code** for IN8–IN10 follows the protocol table literally.

### Adding an electrode grid

Append a `GridDefinition(name, n_channels, channel_map, ied_mm, description)`
to `GRID_CATALOGUE` in `novecento_gui/config/grid_definitions.py`. It then
appears in the Setup tab for probes with that many channels.

---

## License

Copyright (C) 2026 Alejandro Pascual Valdunciel

This program is free software: you can redistribute it and/or modify it under
the terms of the **GNU General Public License v3.0** as published by the Free
Software Foundation. See [LICENSE](LICENSE).

It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR
PURPOSE.

Novecento+, OTBioLab and OT Bioelettronica are trademarks of their respective
owner.
