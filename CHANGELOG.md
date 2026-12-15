# Change log

What changed in each version of the Novecento+ acquisition GUI, newest first.

The version number is `__version__` in `novecento_gui/__init__.py`. The program shows
it in the window title and in *Help > About*, and writes it in every recording
(`Info.software`), so a file always tells which version made it. Each version is a git
tag (`v1.1.0`), which is a snapshot of the whole folder as it was for that version.

Numbers are MAJOR.MINOR.PATCH:

* PATCH (1.1.**1**): fixes only.
* MINOR (1.**2**.0): new features; recordings and configuration files keep working.
* MAJOR (**2**.0.0): saved files or configuration files change in a way that existing
  analysis code or older configurations cannot read.

## 1.1.0 - 2026-12-15

A modified version of 1.0.0, which is the work of Alejandro Pascual Valdunciel
([apvaldunciel/Novecento_GUI](https://github.com/apvaldunciel/Novecento_GUI)). It is kept on the branch `version-1.1.0` of a
copy (fork) of his repository, [fnascimento-ucl/Novecento_GUI](https://github.com/fnascimento-ucl/Novecento_GUI); it is not part
of the original repository and has not been reviewed by its author. The changes were
designed and written with the help of Claude (Anthropic's AI assistant).

With the default settings the program acquires and saves data as in 1.0.0, and saved
files keep every variable they had (they gain a few, listed under *Saved file*). What
looks different from the start is the colour theme: UCL by default, with
*View > Theme > Classic* for the original look.

### Added

* **Noise check tab (5).** RMS of every EMG channel in µV, drawn as a map laid out like
  the electrode grid (or as bars for probes without a grid map). *Live* shows the last
  second; *Start rest check* measures for a set duration with the subject relaxed and
  freezes the result. Channels above an adjustable threshold (default 15 µV) are marked
  and listed. Optional 20-450 Hz band-pass before measuring. The last rest check can be
  saved with the recordings (`Info.noise_check`).
* **Streaming tab: RMS beside each channel.** The RMS of the last second is written to
  the right of every trace, twice per second, in red with a mark when above the
  threshold of the Noise check tab. Not affected by the display filters. Can be
  switched off with a tick box.
* **Evoked potentials tab: newest stimulus highlighted.** The traces of the newest
  stimulus turn purple and its title is shown on a filled purple banner; it returns to
  the usual colours when the next stimulus arrives.
* **Setup tab: Saved file layout.** How the EMG is written to the file can be chosen:
  one matrix `Data` (default) or one matrix per probe named `EMG_MATRICE1`,
  `EMG_MATRICE2`...; samples x channels (default) or channels x samples; mV (default)
  or V; optionally each `EMG_MATRICEn` as a 1 x 1 cell. Two presets: *Program default*
  and *Lab pipeline*. The choice is stored in the configuration file.
* **Force feedback tab: Target type.** Besides the trapezoid (default): triangle,
  straight line, and **noise** (random fluctuations around a level, set by variability
  (SD), cut-off frequency, duration and seed). The noise target is built like the
  "Noise" feedback of the lab's MATLAB tool (`feedback_SKILL_MSCA_SESSION_v2.m`) and
  uses the same random numbers, so a seed gives the same target in both programs
  (compared with MATLAB R2026b). The two settings built into that tool are available
  as ready-made settings.
* **Colour themes for the whole program.** *View > Theme* changes the colours of the
  windows, tabs, buttons, plots and subject feedback at once, also while streaming or
  recording (nothing is rebuilt, the traces keep running). Five built-in themes:
  * **UCL** (the default): white layout, dark purple text and header, bright purple for
    what is selected; the subject feedback is dark purple with a mid purple target and a
    heritage blue force line.
  * **UCL pale purple**: the same on a pale purple background.
  * **UCL dark purple**: dark layout for a dim room, mid purple for what is selected,
    heritage blue highlights.
  * **Paediatric**: bright and friendly, rounder buttons; on the subject's screen a
    pink star follows a thick yellow path across a night-blue background.
  * **Classic**: the original look (version 1.0.0).

  The UCL themes use the colours of the
  [UCL visual guidelines](https://www.ucl.ac.uk/brand-and-experience/brand/visual-guidelines/colour)
  and only the pairs of text and background colour that the guidelines list as accessible.
* **Appearance window** (*View > Appearance...*). Every colour of a theme can be changed
  (interface, plots, traces, newest-stimulus highlight, noise map scale, subject
  feedback), as well as the shape and size of the feedback cursor, the thickness of the
  feedback lines and the roundness of the buttons. Changes show at once in the whole
  program. Built-in themes are never altered: the first change makes a copy ("My UCL").
  Own themes can be renamed, deleted, and saved to / loaded from a `.json` file to use
  the same look on another computer.
* **Checks of the colours.** The Appearance window says when text has too little
  contrast with its background, when a trace or feedback line is faint, when two lines
  look alike with red-green colour blindness, and when the noise map scale does not
  get steadily darker (or lighter).
* **Text size and font** of the whole program (85 % to 150 %), used from the next start.
* **Settings file.** The chosen theme, the text size and the user's own themes are kept
  per user in `appearance.json` (Windows: `%APPDATA%\NovecentoGUI`), not in the program
  folder, so they survive an update of the program. Tests and `docs/make_figures.py`
  never read or write that file.
* `processing/matlab_random.py`: normal random numbers identical to MATLAB's
  `rng(seed); randn`.
* Tests: `test_noise_check.py`, `test_save_layout.py`, `test_matlab_random.py`,
  `test_force_targets.py`, `test_themes.py`, `test_gui_themes.py`.
* This change log, and a *Versions* section in the README.
* README: credit to the original author at the top, *What is new in version 1.1.0*,
  *About this version*, and new pictures of every tab. `docs/make_figures.py` draws
  those pictures with the simulator, so they can be remade for each version.
* *Help > About* names the original author and says that this is a modified version.

### Saved file

* New in every file: `fsamp` (the sampling frequency, same number as
  `SamplingFrequency`; can be switched off), `Info.emg_units`, `Info.emg_layout`, and
  `Info.amplifier` with gain, bits, ADC range, input range, high-pass filter and the
  conversion factor that was applied (`lsb_V`, `lsb_uV`) for each probe.
* `AUXchannels.force{1}.trajectory_parameters` gains `.shape` and, for a noise target,
  the noise settings including the seed.
* `Info.noise_check` when a rest check was made and its tick box is on.
* With a layout other than the default, `Data` is replaced by `EMG_MATRICE1`...
  (see *Output file format* in the README). The simulator's replay reads only files
  saved with the default layout.

### Changed

* **The default look is the UCL theme.** Choose *View > Theme > Classic* for the
  original look.
* **New trace colours in the new themes.** Eight colours chosen to stay apart with
  red-green colour blindness and to be visible on the plot background. Classic keeps
  the ten colours of 1.0.0, in which traces 2 and 3 (red and green) are hard to tell
  apart with red-green colour blindness; the Appearance window says so.
* **Colour scale of the noise map** is part of the theme (purple in the UCL themes and
  Classic, blue in Paediatric, reversed on the dark theme so that high values stand out).
* **Start recording** is green as soon as streaming starts (before, only after a first
  recording), and start / stop buttons are greyed when they cannot be used.
* In Classic, the trajectory preview line is a darker shade of the target colour (it
  was orange).
* The group *Trapezoidal trajectory* of the Force feedback tab is now *Target
  trajectory* and starts with the *Target type* list.
* In the whole-trial feedback view a target with thousands of points (noise) is drawn
  with fewer points, keeping every peak. Only the picture: the saved target is complete.
* Code: `TrapezoidParameters` and `build_trapezoid_breakpoints` are now
  `TrajectoryParameters` and `build_trajectory_breakpoints`; the old names still work.

### Fixed

* **Evoked potentials: wrong scale on the average plot.** After *Apply settings* the
  axis of the running-average plot could show values 1000 times too large while its
  label still said mV. The tick values now stay in mV.
* **EMG plots squashed in the Streaming tab.** When the Streaming tab had been opened
  before *Start streaming*, the EMG plots appeared as a thin strip at the top and the
  auxiliary channels took the rest of the height (also in 1.0.0). They get 4/5 of the
  height again; a split changed by hand is kept.
* **Crash when streaming was stopped and started again.** On some screen set-ups (seen
  with a large window on a display scaled to 200 %) the program could close without a
  message at the second *Start streaming*; the cause was the auxiliary-channels panel
  of the Streaming tab being rebuilt.

### Not tested

* Everything above was checked with the built-in simulator and, where it concerns
  MATLAB (file layouts, noise target), against MATLAB R2026b. It has not yet been run
  on a Novecento+ amplifier.

## 1.0.0 - 2026-12-15

First public version: set-up of the amplifier and probes, streaming, recording to
`.mat` / `.pkl`, force feedback with trapezoidal targets, evoked potentials, built-in
simulator, standalone Windows program.
