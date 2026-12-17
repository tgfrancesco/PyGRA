# Changelog

## [0.11.1] - 2026-12-17

### Fixed
- Export to SVG, PDF and EPS failing in the packaged app (missing Matplotlib backends in the
  PyInstaller bundle). Every build now exports a test figure in all formats before it is
  released.

### Known issues
- Fit layers and the legend position are not part of the session.
- "Reset preferences" does not restore the window geometry, including the splitter position.
- With a logarithmic y-axis, the left axis still applies the linear tick spacing (the right
  axis ignores it).
- The series-level "Use right y-axis" checkbox stays visible when the right axis is disabled;
  the series is then drawn on the left axis.
- Sessions saved with 0.11.x open correctly in older versions, but the new options are ignored.

## [0.11.0] - 2026-12-17

### Added
- **Resizable left panel**: a vertical splitter separates the data area (series tabs,
  Appearance, fit layers) from "Axis settings". Each section scrolls on its own when needed,
  and "Load files..." and "Plot" stay always visible. The splitter position is remembered
  in `preferences.json`.
- **Axis coloring**: optional "Color axis like its series" and a manual "Axis color" for
  the left and right y-axes (label, ticks, tick labels and spine). Available in Appearance;
  the right-axis options are shown only when "Right y-axis" is enabled. Saved in sessions
  and included in undo/redo.
- **Right y-axis ticks**: "Major tick spacing y (right)" and "Minor ticks y (right)" in
  Style settings, enabled only when the right axis is active.
- **Export figure** (File → Export figure..., Ctrl+E): choose format, DPI and output size
  independently of the window (cm, inch or px, with aspect-ratio lock), with a live preview.
  "Same as window" remains the default and produces the same file as before. Size settings
  are remembered in preferences and saved in sessions.
- **Show control panel** (View menu, Ctrl+B): hides or shows the left panel, and stays in sync
  when the panel is collapsed by dragging. Double-clicking the divider does the same. The panel
  reopens at its last width and is always visible at startup.
- **Unsaved changes warning**: closing with changes not saved in a session asks to save, discard
  or cancel, and an asterisk in the window title marks a modified session. Undoing back to the
  saved state clears it. Just opening data files does not count as a change.
- **Open files** (File → Open files..., Ctrl+O): same as the "Load files..." button.
- **Quit** (File → Quit, Ctrl+Q; in the application menu on macOS).

### Changed
- The legend order now follows the tab order, regardless of which axis a series is drawn on
  (left or right). Histograms also follow the tab order. Fit layers are listed after all series.
- The left panel adapts its minimum width to its content, and long file names are abbreviated
  with "…" (full name in the tooltip).
- "Save figure..." has been replaced by "Export figure...".

### Fixed
- The grid of the right y-axis is now always disabled, so themes such as ggplot or seaborn
  no longer draw a second, misaligned grid.
- The left panel is no longer cut off horizontally when its content needs more than
  500 px (large system fonts, Windows widget metrics): its maximum width now follows
  the content.

### Known issues
- Fit layers and the legend position are not part of the session.
- "Reset preferences" does not restore the window geometry, including the new splitter position.
- With a logarithmic y-axis, the left axis still applies the linear tick spacing (the right
  axis ignores it).
- The series-level "Use right y-axis" checkbox stays visible when the right axis is disabled;
  the series is then drawn on the left axis.
- Sessions saved with 0.11.0 open correctly in older versions, but the new options are ignored.

## [0.10.1] - 2026-12-15

### Fixed
- Invalid mathtext in labels (e.g. `\DELTA` instead of `\Delta`) no longer
  crashes the application: the text is shown unformatted and a warning
  explains the error
- Unhandled exceptions are now reported in a dialog instead of closing PyGRA

## [0.10.0] - 2026-11-27

### Added
- Undo/Redo (Ctrl+Z / Ctrl+Shift+Z, Edit menu and toolbar buttons) for data
  loading, closing and reordering series, appearance, transforms, data edits,
  fits, annotations, legend position and settings. Undoing a Transform or an
  Edit data restores the previous dataset contents
- Right y-axis: global "Right y-axis" toggle with its own label, log scale and
  y min/max, shown only when the right axis is enabled. Each series can be
  assigned to the right axis from Appearance
- Legend combines entries from both y-axes; double-clicking a curve on the
  right axis opens its series tab
- Z-order field in Appearance to choose which curve is drawn on top
- Draggable series tabs: the tab order sets the plot and legend order
- Tooltips on all toolbar buttons

### Fixed
- Session save/load: series, histogram and 2D histogram styles are now saved
  separately, so switching mode no longer loses the other styles
- Session load: `dy_low`/`dy_high` columns are restored
- Session load: 2D histogram x/y columns and the histogram column are
  restored correctly
- Older session files still load

### Changed
- "dy low (-)" and "dy high (+)" selectors are now clearly labelled
- Transform now writes to a new array instead of modifying the existing one
  in place
- CI: expanded ruff configuration for existing code style

## [0.9.0] - 2026-07-22

### Added
- Asymmetric error bars: new `dy_low` and `dy_high` column selectors in 
  the series panel for bootstrap/confidence intervals (e.g. q16/q84)
- Confidence band: `fill_between` shading as alternative or complement to 
  error bars, configurable in Appearance (style: Bars / Band / Both, alpha)
- CLI: `--dy_low` and `--dy_high` options for asymmetric error bar columns
- Series navigation dropdown above the tab panel for quick switching 
  between loaded series
- Double-click on a curve in the plot to jump to the corresponding series tab
- Fit range selection in Fit & Interpolation: manual x min/x max or 
  "Use zoom range" to fit only the visible region
- Gaussian curve fit: f(x) = A·exp(-(x-μ)²/2σ²) for arbitrary (x,y) data
- Exponential curve fit: f(x) = A·exp(-x/τ)+C for arbitrary (x,y) data

### Changed
- Distribution fits renamed for clarity: "Gaussian (distribution)", 
  "Exponential (distribution)", "Maxwell-Boltzmann (distribution)", 
  "Poisson (distribution)"
- Custom fit now correctly operates on (x,y) data in Series mode and 
  on histogram data in Histogram mode

## [0.8.3] - 2026-07-22

### Fixed
- Custom fit now correctly fits (x,y) data in Series mode and histogram 
  data in Histogram mode (previously always fitted the histogram)
- Improved placeholder text for "Initial parameters" field in Fit dialog

### Added
- Custom fit: optional initial parameters field in Fit dialog

## [0.8.2] - 2026-05-14

### Added
- CLI: `--dx` and `--dy` options to specify error bar columns per file 
  or globally (same semantics as `--x`/`--y`)
- CLI: `-s`/`--downsampling N` option to load every N-th row, useful 
  for very large files (e.g. `pygra idx_*.csv --x 3 --y 4 -s 100`)

### Fixed
- CSV files with comma delimiter now load correctly (auto-delimiter detection)
- Lines starting with `#` are silently skipped without triggering a warning
- Non-numeric header lines (first line) are silently skipped

## [0.8.1] - 2026-04-30

### Added
- Series navigation dropdown above the tab panel for quick switching 
  between loaded series
- Double-click on a curve in the plot to jump to the corresponding 
  series tab

## [0.8.0] - 2026-04-13

### Added
- Fit range selection in Fit & Interpolation dialog: manual x min/x max 
  fields or "Use zoom range" checkbox to fit only the visible region
- Gaussian curve fit: fits A·exp(-(x-μ)²/2σ²) to (x,y) data using 
  scipy.optimize.curve_fit
- Exponential curve fit: fits A·exp(-x/τ)+C to (x,y) data

### Changed
- Distribution fits renamed for clarity: "Gaussian (distribution)", 
  "Exponential (distribution)", "Maxwell-Boltzmann (distribution)", 
  "Poisson (distribution)" — distinguishes them from the new curve fits

## [0.7.1] - 2026-04-07

### Added
- CI/CD workflow: automatic testing on macOS, Linux, and Windows via 
  GitHub Actions on every push and pull request (pytest + ruff)
- CI badge added to README

### Fixed
- Windows: series tab and plot label now show filename only instead of full path

## [0.7.0] - 2026-03-31

### Added
- Histogram 2D: new series mode with heatmap display, configurable bins (x/y 
  separately with auto option), colormap, log scale, colorbar, and 
  count/density normalisation
- Horizontal histogram: "Horizontal" checkbox in Histogram Appearance
- Color by value in 1D histogram: bars colored by height using a 
  configurable matplotlib colormap
- Percentage font size control in Histogram Appearance
- Draggable text annotations: add via ✎ Text toolbar button, drag to 
  reposition, double-click to edit (text, font size, color, bold, rotation), 
  right-click to delete, Shift+Enter for multiline text
- Help menu: "Documentation" opens pygra.readthedocs.io, "About PyGRA" 
  shows version, author, license and links
- Bold text options in Style settings for title, axis labels, ticks, 
  legend, and percentage labels
- Legend show/hide option in Style settings

### Changed
- dialogs.py split into dialogs_style.py, dialogs_analysis.py, dialogs_misc.py
- _plot() logic extracted into plot_engine.py
- Docstrings updated across dataset.py, fitting.py, dialogs, preferences.py, 
  state.py, palettes.py, plot_engine.py
- Updated project description to reflect full feature set

## [0.6.1] - 2026-03-28

### Fixed
- macOS DMG now includes Applications folder shortcut (drag-to-install)
- Documented macOS Gatekeeper and Windows SmartScreen security warnings

### Changed
- Documentation: Download moved to a dedicated page separate from Installation
- Documentation: added security notes for macOS and Windows first launch

## [0.6.0] - 2026-03-28

### Added
- Coordinate display: mouse coordinates (x, y) shown in real time in the toolbar when hovering over the plot
- Checkmark in View → Color palette menu to indicate the active palette
- Active palette name shown in the color picker pre-dialog ("Basic colors palette (active: ...)")
- GitHub Actions workflow: automatic builds for macOS (.dmg), Linux (.tar.gz), and Windows (.exe) on every release

### Fixed
- CLI parser: per-file `--x`/`--y` no longer bleed into subsequent files without explicit column settings
- Version aligned to `0.6.0` across `pyproject.toml`, `__init__.py`, and `state.py`
- Package data path corrected to include `logo/` directory

## [0.5.1] - 2026-03-27

### Added
- 83 pytest tests covering `DataSet` loading, all `apply_transform` operations,
  all fit functions, and CLI parser behavior
  (`tests/test_dataset.py`, `tests/test_fitting.py`, `tests/test_cli.py`)

### Fixed
- Dataset loading now shows a warning dialog listing skipped row count, line
  numbers, and content instead of silently discarding malformed rows
- `fit_custom`: math functions (e.g. `exp`, `sin`) no longer overwrite numpy
  ufuncs in the formula namespace; array formulas now work correctly
- Replaced bare `except:` and `except Exception: pass` blocks across `main.py`,
  `dialogs.py`, `mainwindow.py`, `palettes.py`, and `preferences.py` with
  specific exception types and stderr warnings so failures are visible

## [0.5.0] - 2026-03-27

### Added
- Draggable legend: click and drag the legend anywhere on the plot; position persists across replots
- Legend style options in Style settings: frame on/off, background transparency, number of columns, symbol size, default position
- ↺ Legend button in toolbar to reset legend to automatic position
- Color palette browser: View → Color palette replaces the Basic colors grid in the color picker with scientific palettes (colorblind-friendly, matplotlib categorical, sequential/diverging, CSS color families)
- Custom colors saved to preferences and restored at next launch on all platforms
- Pick Screen Color hidden on macOS and Windows (platform limitation); works correctly on Linux
- Closeable series tabs: click ✕ to remove a series
- DataEditorDialog: Analysis → Edit data (Ctrl+D) — editable table, add/delete rows, non-destructive
- FitLayer double-click: edit label, line style, line width, and color of fit curves
- Persistent user preferences saved to `~/.config/pygra/preferences.json`: window geometry, splitter position, style settings, color palette
- View → Save preferences / Reset preferences
- Window geometry and panel proportions restored automatically on launch
- Save figure (Ctrl+E) added to File menu
- Configurable figure size (width × height in inches) for saving, independent of window size
- Resizable left panel (drag the splitter)
- Linux dock/launcher icon via `install_icon_linux.sh`
- Scientific palettes module (`palettes.py`): Okabe-Ito, Wong, Tol, tab10/20, Set1/2/3, Paired, Dark2, Pastel1, viridis, plasma, coolwarm, RdYlBu, CSS color families

### Fixed
- Colors from Appearance dialog now correctly applied to the plot
- Histogram mode no longer crashes with `KeyError: 'label'`
- CLI: positional file arguments supported (`pygra *.dat` works as expected)

### Changed
- Left panel width is now flexible (min 280px, max 500px) instead of fixed
- Label moved from series panel into Appearance dialog
- Qt color dialog used on all platforms (`DontUseNativeDialog`) for consistent appearance and custom color support

## [0.4.0] - 2026-03-26

### Changed — UI redesign
- "Plot" button always visible at bottom of left panel
- "Load files" button always visible at top of left panel
- Toolbar replaced with minimal custom toolbar: Zoom, Pan, Reset
- "Transform data" and "Statistics" moved to Analysis menu
- "Fit & Interpolation" unified in Analysis menu
- "Appearance" dialog separated from data panel; triggers auto-replot on OK
- Fit layers panel with per-layer visibility toggle, remove button, double-click to edit
- Cross-platform: macOS (menu in system bar), Linux, Windows

### Added
- FitDialog: formula shown read-only for predefined methods; Custom fields enabled only with "Custom..."
- Fit line color, style, width configurable per layer
- Ctrl+Enter shortcut for Plot

### Removed
- Undo/Redo
- Duplicate matplotlib toolbar buttons

## [0.3.0] - 2026-03-26

### Added
- Menu bar (File, Analysis, View)
- Distribution fits: Gaussian, Exponential, Maxwell-Boltzmann, Poisson, Custom
- Statistics dialog, data export, plot themes, DPI control

## [0.2.0] - 2026-03-20

### Added
- Multiple plots from the same file, histogram mode, data transforms
- Session save/load (JSON), CLI interface, interpolation overlays

## [0.1.0] - 2026-03-15

### Added
- Initial release
