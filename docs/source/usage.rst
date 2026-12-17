Usage
=====

Starting PyGRA
--------------

.. code-block:: bash

   pygra

Interface overview
------------------

Left panel
~~~~~~~~~~

- **Load files** — opens one or more data files
- **Series selector** — dropdown menu to quickly navigate between loaded 
  series without scrolling through tabs
- **Series tabs** — one tab per loaded series; each tab has column selectors,
  mode selector (Series / Histogram / Histogram 2D), Appearance button,
  visibility checkbox, and a close button (✕)
- **Fit & interpolation layers** — lists active fit curves with visibility
  toggle, remove button, and double-click to edit style
- **Axis settings** — labels, title, log scale, limits
- **Splitter** — drag the divider above Axis settings to resize the two
  sections; each one scrolls when it does not fit
- **Hiding the panel** — drag the divider next to the plot to the left edge,
  double-click it, or use **View → Show control panel** (Ctrl+B). Double-click
  or Ctrl+B again brings the panel back at its last width. The panel is always
  visible at startup
- **Plot** — renders the figure (also Ctrl+Enter)
- **Double-click on a curve** in the plot to automatically switch to the 
  corresponding series tab in the left panel

Menu bar
~~~~~~~~

.. list-table::
   :widths: 15 40 15
   :header-rows: 1

   * - Menu
     - Action
     - Shortcut
   * - File
     - Open files
     - Ctrl+O
   * - File
     - Load session
     - Ctrl+L
   * - File
     - Save session
     - Ctrl+S
   * - File
     - Export figure
     - Ctrl+E
   * - File
     - Export active data
     - —
   * - File
     - Quit
     - Ctrl+Q
   * - Edit
     - Undo
     - Ctrl+Z
   * - Edit
     - Redo
     - Ctrl+Shift+Z
   * - Analysis
     - Transform data
     - Ctrl+T
   * - Analysis
     - Statistics
     - Ctrl+I
   * - Analysis
     - Edit data
     - Ctrl+D
   * - Analysis
     - Fit & Interpolation
     - Ctrl+F
   * - View
     - Show control panel
     - Ctrl+B
   * - View
     - Style settings
     - Ctrl+,
   * - View
     - Color palette
     - —
   * - View
     - Save preferences
     - —
   * - View
     - Reset preferences
     - —
   * - Help
     - Documentation
     - —
   * - Help
     - About PyGRA
     - —

Toolbar
~~~~~~~
- **↶ ↷ Undo / Redo** — step back or forward through changes to data,
  appearance, fits, annotations, legend position and settings
- **🔍 Zoom** — click and drag to zoom into a region
- **✋ Pan** — click and drag to pan the view
- **⌂ Reset** — restore the original axis limits after zoom/pan
  (does not affect data or settings)
- **↺ Legend** — reset the legend to its automatic position
- **✎ Text** — add a draggable text annotation to the plot
- **Coordinate display** — x and y values under the cursor, shown in real
  time on the right side of the toolbar when hovering over the plot

Undo / Redo
~~~~~~~~~~~

**Edit → Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z), or the ↶ ↷ toolbar
buttons. Undo covers loading, closing and reordering series, appearance,
mode changes, transforms, data edits, fits, annotations, legend position and
style/axis settings. Undoing a Transform or an Edit data restores the
previous dataset contents. Dragging the legend or an annotation counts as a
single step.

Showing/hiding a fit layer, dragging histogram percentage labels and
changing the color palette are not part of the history.

Unsaved changes
~~~~~~~~~~~~~~~

An asterisk before the window title means that the current session differs
from the last one saved or loaded; undoing back to that state removes it.
Closing PyGRA with unsaved changes asks whether to save the session, discard
the changes or cancel. Opening data files or adding another plot from a file
does not count as a change by itself. Only what a session file contains
counts: fit layers and the legend position, for example, are not saved in
sessions.

Right y-axis
~~~~~~~~~~~~

Tick **Right y-axis** in the axis settings of the left panel, then open
**Appearance** for a series and tick **Use right y-axis**. The right axis has
its own label, log scale and y min/max, shown only when it is enabled. The
legend combines entries from both axes, in tab order.

Its major tick spacing and minor ticks are in **View → Style settings**,
enabled only when the right axis is on. They are ignored when **Log y right**
is ticked. The grid follows the left axis.

.. note::
   The right y-axis applies to line/scatter series. Histograms are always
   drawn on the left axis.

Axis colors
~~~~~~~~~~~

**Appearance** (Series mode) has two options for each y-axis. They apply to
the whole plot, whichever series you open them from. Those of the right axis
are shown only when **Right y-axis** is on; their values are kept when it is
off.

- **Color axis like its series** — label, ticks, tick labels and spine take
  the color of the series drawn on that axis. With several series, the first
  one in tab order is used. Off by default.
- **Axis color** — a color chosen manually, which takes priority over the
  automatic one. **Default** removes it.

Error bars and confidence bands
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In Series mode each series can use symmetric errors (**dx**, **dy**) or
asymmetric errors (**dy low (-)**, **dy high (+)**), given as distances from
y, not absolute values. In **Appearance**, *Error style* chooses between
bars, a shaded band (``fill_between``) or both, and *Band alpha* sets the
transparency. *Z-order* decides which curve is drawn on top.

Fit & Interpolation
~~~~~~~~~~~~~~~~~~~

**Analysis → Fit & Interpolation** (Ctrl+F) offers spline, linear,
polynomial, Gaussian and Exponential curve fits, a custom formula, and
distribution fits for histograms (Gaussian, Exponential, Maxwell-Boltzmann,
Poisson). The fit can be restricted to a window with **x min / x max** or
with **Use zoom range**.

.. note::
   Curve fits work on (x, y) points in Series mode. Distribution fits work
   on the values of a histogram, so they appear as "(distribution)" in the
   method list. The custom formula follows the mode of the series: points in
   Series mode, histogram in Histogram mode.

Plot modes
~~~~~~~~~~

Each series can be displayed in one of three modes, selectable via radio
buttons in the series tab:

**Series** — standard x/y line or scatter plot with optional error bars.

**Histogram** — 1D histogram of a selected column. Options in Appearance:

- Bin count (manual or auto) and normalisation (count / density / probability)
- Horizontal orientation
- Color by value — bars colored using a matplotlib colormap based on height
- Percentage labels with configurable font size and bold option
- Show/hide percentages

**Histogram 2D** — 2D density map of two columns. Options in Appearance:

- Bins x / bins y (manual or auto)
- Colormap (viridis, plasma, coolwarm, etc.)
- Normalisation (count / density)
- Log scale for the color axis
- Colorbar on/off

Text annotations
~~~~~~~~~~~~~~~~

Click **✎ Text** in the toolbar to add a text annotation to the plot.
A dialog allows you to set:

- Text content (Shift+Enter for newline)
- Font size and bold
- Color
- Rotation angle (degrees)

Once placed, annotations can be:

- **Dragged** — click and drag to reposition
- **Edited** — double-click to reopen the dialog
- **Deleted** — right-click → Delete

Annotation positions are preserved across replots and saved in sessions.

Color picker
~~~~~~~~~~~~

The color picker uses the Qt dialog (same appearance on all platforms).
The **Basic colors** grid can be replaced with any scientific palette via
**View → Color palette**. A checkmark indicates the active palette, and
the name of the active palette is shown in the color picker itself
("Basic colors palette (active: ...)"). The chosen palette is saved in
preferences and restored at next launch.

On **Linux**, the **Pick Screen Color** button captures any color visible on
screen. On **macOS** and **Windows** this button is hidden, as platform
security restrictions prevent capturing colors outside the dialog window.

Custom colors added via **Add to Custom Colors** are saved in preferences
and restored at next launch on all platforms.

Draggable legend
~~~~~~~~~~~~~~~~

After plotting, click and drag the legend to reposition it anywhere on the
figure. The position is preserved across subsequent plots. Click **↺ Legend**
in the toolbar to reset to automatic positioning.

Legend style options are available in **View → Style settings**: frame on/off,
background transparency, number of columns, symbol size, default position,
and show/hide toggle.

Style settings
~~~~~~~~~~~~~~

**View → Style settings** (Ctrl+,) controls global appearance:

- Font sizes for title, axis labels, ticks, and legend
- Bold text options for each element independently
- Major/minor tick spacing (also for the right y-axis) and grid
- Plot theme (default, dark, seaborn, ggplot, bmh, grayscale)
- DPI for saving (also editable in **File → Export figure**)
- Legend options (position, frame, transparency, columns, symbol size)

Exporting the figure
~~~~~~~~~~~~~~~~~~~~

**File → Export figure** (Ctrl+E) opens a dialog with a preview of the saved
image and its final size in pixels and centimetres.

- **File / Format / Save DPI** — the DPI is the same setting as in
  **View → Style settings**
- **Export size** — *Same as window* keeps the proportions seen on screen;
  *Custom* sets width and height in cm, inches or pixels (at the save DPI).
  *Lock aspect ratio* changes both together

A custom size is the size of the whole image, including labels and a legend or
annotation dragged outside the axes. If it is too small for the text, the image
is saved larger and the dialog says so.

The format and size are remembered in preferences; the size is also saved in
sessions. They are not part of the undo history.

User preferences
~~~~~~~~~~~~~~~~

PyGRA saves preferences automatically to ``~/.config/pygra/preferences.json``
when you close the application. These include:

- Window geometry and panel proportions
- Style settings (fonts, grid, theme, DPI)
- Format and size of the last figure export
- Last used color palette
- Custom colors

Use **View → Save preferences** to save at any time, or
**View → Reset preferences** to restore defaults.

File format
-----------

Files should be whitespace-delimited with one data point per row.
Lines starting with ``#`` are treated as comments and ignored.

.. code-block:: text

   # x   y    dy
   0     1.0  0.05
   1     2.3  0.08
   2     1.8  0.06
