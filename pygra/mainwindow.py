"""
mainwindow.py — MainWindow with menu bar, fit layer management, custom toolbar
"""

import copy
import os
import sys
from contextlib import contextmanager

import numpy as np
from scipy.interpolate import make_interp_spline

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QGroupBox, QGridLayout, QSplitter,
    QCheckBox, QTabWidget, QFileDialog, QMessageBox, QSizePolicy,
    QDialog, QShortcut, QAction, QPushButton, QFrame,
    QScrollArea, QMenu, QComboBox,
)
from PyQt5.QtCore import QByteArray, Qt, QTimer, QUrl
from PyQt5.QtGui import QKeySequence, QIcon, QDesktopServices, QGuiApplication

import matplotlib
matplotlib.use("Qt5Agg")
import matplotlib.text  # noqa: E402
from matplotlib.backend_bases import MouseButton
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from .constants import (
    COLORS, DEFAULT_AXIS_COLORS, DEFAULT_EXPORT_SIZE, DEFAULT_STYLE_SETTINGS,
)
from .dataset import DataSet, apply_transform
from .dialogs import (
    StyleDialog, TransformDialog, StatsDialog, FitDialog,
    AppearanceDialog, DataEditorDialog, ExportDialog, Hist2DAppearanceDialog,
    TextAnnotationDialog,
    apply_basic_palette, restore_basic_palette,
)
from .fitting import FIT_FUNCTIONS, fit_custom, fit_gaussian_curve, fit_exponential_curve
from .widgets import DatasetWidget, SidePanel, VerticalScrollArea
from .state import save_state, load_state, state_fingerprint
from .preferences import DEFAULT_PREFS, load_prefs, save_prefs, PREFS_PATH
from .plot_engine import render_plot
from .history import History, snapshot_datasets, restore_datasets, clamp_column


class FitLayer:
    """
    Data container for a single fit or interpolation curve.

    Instances are created by :meth:`MainWindow._fit_active` and stored
    in :attr:`MainWindow.fit_layers`.

    Parameters
    ----------
    label : str
        Display label shown in the fit panel and plot legend.
    x : numpy.ndarray
        x-coordinates of the fit curve.
    y : numpy.ndarray
        y-coordinates of the fit curve.
    color : str
        Hex color string for the curve.
    source_label : str
        Label of the dataset series this fit was computed from.
    linestyle : str, optional
        Matplotlib linestyle string.  Default is ``"--"``.
    linewidth : float, optional
        Line width in points.  Default is ``1.8``.

    Attributes
    ----------
    visible : bool
        Whether the layer is currently shown on the plot.
        Initialised to ``True``.
    """

    def __init__(self, label: str, x: np.ndarray, y: np.ndarray,
                 color: str, source_label: str,
                 linestyle: str = "--", linewidth: float = 1.8):
        self.label        = label
        self.x            = x
        self.y            = y
        self.color        = color
        self.source_label = source_label
        self.linestyle    = linestyle
        self.linewidth    = linewidth
        self.visible      = True


class FitLayerWidget(QWidget):
    """
    Row widget in the fit panel representing one :class:`FitLayer`.

    Displays a visibility checkbox, a color dot, the layer label with its
    source series, and a remove button.  Double-clicking the label row
    opens the fit-layer appearance editor.

    Parameters
    ----------
    layer : FitLayer
        The fit layer this widget controls.
    on_remove : callable
        Called with *layer* when the ✕ button is clicked.
    on_toggle : callable
        Called with ``(layer, visible: bool)`` when the checkbox changes.
    on_edit : callable
        Called with ``(layer, widget)`` on double-click.
    parent : QWidget, optional
        Parent widget.
    """

    def __init__(self, layer: FitLayer, on_remove, on_toggle, on_edit, parent=None):
        super().__init__(parent)
        self.layer   = layer
        self.on_edit = on_edit
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(4)

        self.chk = QCheckBox()
        self.chk.setChecked(layer.visible)
        self.chk.toggled.connect(lambda v: on_toggle(layer, v))
        layout.addWidget(self.chk)

        self.color_dot = QLabel("●")
        self.color_dot.setStyleSheet(f"color: {layer.color}; font-size: 14px;")
        layout.addWidget(self.color_dot)

        self.lbl = QLabel()
        self._refresh_label()
        self.lbl.setWordWrap(True)
        self.lbl.setToolTip("Double-click to edit appearance")
        layout.addWidget(self.lbl, stretch=1)

        rm_btn = QPushButton("✕")
        rm_btn.setFixedSize(22, 22)
        rm_btn.clicked.connect(lambda: on_remove(layer))
        layout.addWidget(rm_btn)

    def _refresh_label(self):
        self.lbl.setText(f"<b>{self.layer.label}</b>  <small>← {self.layer.source_label}</small>")

    def mouseDoubleClickEvent(self, event):
        if self.on_edit:
            self.on_edit(self.layer, self)


class MainWindow(QMainWindow):
    """
    Application main window for PyGRA.

    Manages the left-side series panel (one :class:`~widgets.DatasetWidget`
    per series tab), the matplotlib canvas, axis controls, a fit-layer
    panel, the menu bar, and a custom toolbar.  Application state can be
    saved and restored as JSON session files.

    Attributes
    ----------
    datasets : list of DataSet
        All loaded datasets.  A single dataset may be shared between
        multiple series widgets (via the duplicate action).
    dataset_widgets : list of DatasetWidget
        One widget per visible series tab, in tab order.
    fit_layers : list of FitLayer
        Fit and interpolation curves currently overlaid on the plot.
    style_settings : dict
        Active global style settings; mirrors
        :data:`constants.DEFAULT_STYLE_SETTINGS`.
    confirm_close : bool
        Whether closing with unsaved changes asks for confirmation.  Off
        by default without a display (offscreen) or when the environment
        variable ``PYGRA_NO_CLOSE_PROMPT`` is set.
    """

    TITLE = "PyGRA — interactive plotter"

    def __init__(self):
        super().__init__()
        self.setWindowTitle(self.TITLE)
        self.confirm_close = (
            QGuiApplication.platformName() not in ("offscreen", "minimal")
            and not os.environ.get("PYGRA_NO_CLOSE_PROMPT"))
        self._saved_fingerprints: set = set()  # see _mark_saved()
        self._saved_dpis: set = set()
        self._modified_timer = QTimer(self)    # debounces the title update
        self._modified_timer.setSingleShot(True)
        self._modified_timer.setInterval(300)
        self._modified_timer.timeout.connect(self._update_modified)
        self.resize(1200, 760)
        self.datasets:        list = []
        self.dataset_widgets: list = []
        self.fit_layers:      list = []       # list of FitLayer
        self._prefs = load_prefs()
        self.style_settings = {k: self._prefs.get(k, v)
                               for k, v in DEFAULT_STYLE_SETTINGS.items()}
        # not part of the undo history: it does not change the plot on screen
        self._export_size = {**DEFAULT_EXPORT_SIZE,
                             **self._prefs.get("export_size", {})}
        self._export_dir = None                # folder of the last export
        self._legend_pos = None
        self._dragging_legend = False
        self._pct_text_artists: list = []
        self._pct_label_positions: list = []   # (x, y) per artist, or None for default
        self._pct_series_key: tuple = ()
        self._dragging_pct_idx: int = -1
        self._annotations: list = []           # list of annotation dicts
        self._annot_artists: list = []         # matplotlib Text objects, rebuilt each _plot()
        self._dragging_annot_idx: int = -1
        self._palette_actions: dict = {}
        self._syncing_series_nav = False
        self._history = History()
        self._restoring = False                # True while _restore() runs
        self._pending_snap = None              # pre-drag snapshot, pushed on release
        self._drag_moved = False
        self._legend_press_pos = None
        self._axis_colors = dict(DEFAULT_AXIS_COLORS)   # edited in Appearance
        self._last_axis_settings: dict = {}
        self._build_ui()
        self._build_menu()
        self._restore_geometry()
        self._last_axis_settings = self._get_axis_settings()
        self._update_undo_actions()
        self._mark_saved()

    # ------------------------------------------------------------------
    # Menu bar
    # ------------------------------------------------------------------

    def _build_menu(self):
        mb = self.menuBar()

        file_menu = mb.addMenu("File")
        self._act(file_menu, "Open files...",      "Ctrl+O", self._load_files)
        self._act(file_menu, "Load session...",    "Ctrl+L", self._load_state)
        file_menu.addSeparator()
        self._act(file_menu, "Save session...",    "Ctrl+S", self._save_state)
        self._act(file_menu, "Export figure...",   "Ctrl+E", self._export_figure)
        file_menu.addSeparator()
        self._act(file_menu, "Export active data...", None,  self._export_active)
        file_menu.addSeparator()
        quit_act = self._act(file_menu, "Quit",    "Ctrl+Q", self.close)
        quit_act.setMenuRole(QAction.QuitRole)   # application menu on macOS

        edit_menu = mb.addMenu("Edit")
        self._undo_act = self._act(edit_menu, "Undo", "Ctrl+Z",       self._undo)
        self._redo_act = self._act(edit_menu, "Redo", "Ctrl+Shift+Z", self._redo)

        analysis_menu = mb.addMenu("Analysis")
        self._act(analysis_menu, "Transform data...",        "Ctrl+T", self._transform_active)
        self._act(analysis_menu, "Statistics...",            "Ctrl+I", self._stats_active)
        self._act(analysis_menu, "Edit data...",             "Ctrl+D", self._edit_data_active)
        analysis_menu.addSeparator()
        self._act(analysis_menu, "Fit & Interpolation...",   "Ctrl+F", self._fit_active)

        view_menu = mb.addMenu("View")
        self._panel_act = QAction("Show control panel", self)
        self._panel_act.setShortcut("Ctrl+B")
        self._panel_act.setCheckable(True)
        self._panel_act.setChecked(True)
        # triggered, not toggled: only user actions must move the splitter
        self._panel_act.triggered.connect(self._set_panel_visible)
        view_menu.addAction(self._panel_act)
        view_menu.addSeparator()
        self._act(view_menu, "Style settings...", "Ctrl+,", self._open_style)
        view_menu.addSeparator()

        # Color palette submenu
        from PyQt5.QtWidgets import QMenu, QActionGroup
        from .palettes import PALETTE_GROUPS
        palette_menu = view_menu.addMenu("Color palette")
        ag = QActionGroup(self)
        ag.setExclusive(True)
        default_act = palette_menu.addAction("Qt default")
        default_act.setCheckable(True)
        default_act.triggered.connect(lambda: self._set_palette(""))
        ag.addAction(default_act)
        self._palette_actions[""] = default_act
        palette_menu.addSeparator()
        for group, names in PALETTE_GROUPS.items():
            grp_menu = palette_menu.addMenu(group)
            for name in names:
                act = grp_menu.addAction(name)
                act.setCheckable(True)
                act.triggered.connect(lambda checked, n=name: self._set_palette(n))
                ag.addAction(act)
                self._palette_actions[name] = act

        view_menu.addSeparator()
        self._act(view_menu, "Save preferences",  None,     self._save_preferences)
        self._act(view_menu, "Reset preferences", None,     self._reset_preferences)

        help_menu = mb.addMenu("Help")
        self._act(help_menu, "Documentation",  None, self._open_docs)
        self._act(help_menu, "About PyGRA",    None, self._about)

        # plot shortcut (also triggered by the Plot button)
        from PyQt5.QtWidgets import QShortcut
        from PyQt5.QtGui import QKeySequence
        QShortcut(QKeySequence("Ctrl+Return"), self).activated.connect(self._on_plot_requested)

    def _open_docs(self):
        QDesktopServices.openUrl(QUrl("https://pygra.readthedocs.io"))

    def _about(self):
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel
        from PyQt5.QtGui import QPixmap
        from PyQt5.QtCore import Qt
        from pygra import __version__

        dlg = QDialog(self)
        dlg.setWindowTitle("About PyGRA")
        lay = QVBoxLayout(dlg)
        lay.setSpacing(6)

        logo_path = os.path.join(os.path.dirname(__file__),
                                 "..", "logo", "pygra_logo.png")
        logo_path = os.path.normpath(logo_path)
        if os.path.exists(logo_path):
            pix = QPixmap(logo_path).scaledToWidth(
                120, Qt.SmoothTransformation)
            logo_lbl = QLabel()
            logo_lbl.setPixmap(pix)
            logo_lbl.setAlignment(Qt.AlignCenter)
            lay.addWidget(logo_lbl)

        for text, align in [
            ("<b>PyGRA</b>",                        Qt.AlignCenter),
            (f"Version {__version__}",              Qt.AlignCenter),
            ("Interactive scientific data plotter", Qt.AlignCenter),
            ("Author: Francesco Tosti Guerra",      Qt.AlignCenter),
            ("License: MIT",                        Qt.AlignCenter),
        ]:
            lbl = QLabel(text)
            lbl.setAlignment(align)
            lay.addWidget(lbl)

        for url, label in [
            ("https://github.com/tgfrancesco/PyGRA",  "GitHub"),
            ("https://pygra.readthedocs.io",          "Documentation"),
        ]:
            lnk = QLabel(f'<a href="{url}">{label}</a>')
            lnk.setAlignment(Qt.AlignCenter)
            lnk.setOpenExternalLinks(True)
            lay.addWidget(lnk)

        from PyQt5.QtWidgets import QDialogButtonBox
        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        dlg.exec_()

    def _act(self, menu, label, shortcut, slot):
        a = QAction(label, self)
        if shortcut:
            a.setShortcut(shortcut)
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        self._splitter = QSplitter(Qt.Horizontal)
        splitter = self._splitter
        root.addWidget(splitter)

        # ---- LEFT PANEL ----
        left = SidePanel(max_width=500)
        lv = QVBoxLayout(left); lv.setContentsMargins(6, 6, 6, 6); lv.setSpacing(6)

        # load button
        load_btn = QPushButton("Load files...")
        load_btn.clicked.connect(self._load_files)
        lv.addWidget(load_btn)

        # upper section: series and fit layers
        data_panel = QWidget()
        dv = QVBoxLayout(data_panel); dv.setContentsMargins(0, 0, 0, 0); dv.setSpacing(6)

        self._series_combo = QComboBox()
        # long series names must not widen the panel
        self._series_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self._series_combo.setMinimumContentsLength(10)
        self._series_combo.setPlaceholderText("Go to series...")
        self._series_combo.setToolTip("Go to series...")
        self._series_combo.currentIndexChanged.connect(self._on_series_combo_changed)
        dv.addWidget(self._series_combo)

        # series tabs
        self.datasets_tab = QTabWidget()
        self.datasets_tab.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.datasets_tab.setTabsClosable(True)
        self.datasets_tab.setMovable(True)
        self.datasets_tab.tabBar().tabMoved.connect(self._on_tab_moved)
        self.datasets_tab.tabBar().installEventFilter(self)
        self.datasets_tab.tabCloseRequested.connect(self._close_tab)
        self.datasets_tab.currentChanged.connect(self._on_datasets_tab_changed)
        dv.addWidget(self.datasets_tab, stretch=1)

        # fit layer panel
        fit_group = QGroupBox("Fit & interpolation layers")
        fit_group.setMaximumHeight(180)
        fg = QVBoxLayout(fit_group)
        self._fit_scroll = QScrollArea()
        self._fit_scroll.setWidgetResizable(True)
        self._fit_scroll.setFrameShape(QFrame.NoFrame)
        self._fit_container = QWidget()
        self._fit_layout    = QVBoxLayout(self._fit_container)
        self._fit_layout.setContentsMargins(0, 0, 0, 0)
        self._fit_layout.setSpacing(2)
        self._fit_layout.addStretch()
        self._fit_scroll.setWidget(self._fit_container)
        fg.addWidget(self._fit_scroll)
        dv.addWidget(fit_group)

        # lower section: axis settings
        axis_group = QGroupBox("Axis settings")
        ag = QGridLayout(axis_group); ag.setSpacing(4)
        ag.addWidget(QLabel("x label:"), 0, 0); self.xl = QLineEdit(); ag.addWidget(self.xl, 0, 1)
        ag.addWidget(QLabel("y label:"), 1, 0); self.yl = QLineEdit(); ag.addWidget(self.yl, 1, 1)
        ag.addWidget(QLabel("title:"),   2, 0); self.title_edit = QLineEdit(); ag.addWidget(self.title_edit, 2, 1)
        self.logx = QCheckBox("log x"); self.logy = QCheckBox("log y")
        ag.addWidget(self.logx, 3, 0); ag.addWidget(self.logy, 3, 1)
        ag.addWidget(QLabel("x min:"), 4, 0); self.xmin = QLineEdit(); self.xmin.setPlaceholderText("auto"); ag.addWidget(self.xmin, 4, 1)
        ag.addWidget(QLabel("x max:"), 5, 0); self.xmax = QLineEdit(); self.xmax.setPlaceholderText("auto"); ag.addWidget(self.xmax, 5, 1)
        ag.addWidget(QLabel("y min:"), 6, 0); self.ymin = QLineEdit(); self.ymin.setPlaceholderText("auto"); ag.addWidget(self.ymin, 6, 1)
        ag.addWidget(QLabel("y max:"), 7, 0); self.ymax = QLineEdit(); self.ymax.setPlaceholderText("auto"); ag.addWidget(self.ymax, 7, 1)
        self.right_yaxis = QCheckBox("Right y-axis"); ag.addWidget(self.right_yaxis, 8, 0, 1, 2)
        self._right_ylabel_lbl = QLabel("Right y label:"); ag.addWidget(self._right_ylabel_lbl, 9, 0); self.right_ylabel = QLineEdit(); ag.addWidget(self.right_ylabel, 9, 1)
        self.logy_right = QCheckBox("Log y right"); ag.addWidget(self.logy_right, 10, 0, 1, 2)
        self._ymin_right_lbl = QLabel("y min right:"); ag.addWidget(self._ymin_right_lbl, 11, 0); self.ymin_right_edit = QLineEdit(); self.ymin_right_edit.setPlaceholderText("auto"); ag.addWidget(self.ymin_right_edit, 11, 1)
        self._ymax_right_lbl = QLabel("y max right:"); ag.addWidget(self._ymax_right_lbl, 12, 0); self.ymax_right_edit = QLineEdit(); self.ymax_right_edit.setPlaceholderText("auto"); ag.addWidget(self.ymax_right_edit, 12, 1)
        self.right_yaxis.toggled.connect(self._toggle_right_yaxis_controls)
        self._toggle_right_yaxis_controls(False)
        axis_panel = QWidget()
        av = QVBoxLayout(axis_panel); av.setContentsMargins(0, 0, 0, 0)
        av.addWidget(axis_group)
        av.addStretch()

        self._left_splitter = QSplitter(Qt.Vertical)
        self._left_splitter.addWidget(
            VerticalScrollArea(data_panel, min_height=160, min_width=268))
        self._left_splitter.addWidget(
            VerticalScrollArea(axis_panel, min_height=120, min_width=268))
        self._left_splitter.setChildrenCollapsible(False)
        self._left_splitter.setStretchFactor(0, 3)
        self._left_splitter.setStretchFactor(1, 2)
        self._left_splitter.setSizes([360, 240])
        lv.addWidget(self._left_splitter, stretch=1)

        # plot button
        plot_btn = QPushButton("Plot")
        plot_btn.setFixedHeight(38)
        font = plot_btn.font(); font.setBold(True); plot_btn.setFont(font)
        plot_btn.clicked.connect(self._on_plot_requested)
        lv.addWidget(plot_btn)

        splitter.addWidget(left)
        splitter.splitterMoved.connect(lambda *_: self._sync_panel_action())

        # ---- RIGHT PANEL ----
        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(0, 0, 0, 0)

        # minimal custom toolbar — backed by a hidden NavigationToolbar2QT
        from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT

        self.fig    = Figure(figsize=(7, 5), tight_layout=True)
        self.canvas = FigureCanvas(self.fig)

        self._nav = NavigationToolbar2QT(self.canvas, self)
        self._nav.hide()   # hidden: we drive it through our own buttons

        tb_row = QHBoxLayout(); tb_row.setSpacing(4); tb_row.setContentsMargins(4, 4, 4, 0)
        self._undo_btn = QPushButton("↶")
        self._undo_btn.setToolTip("Undo (Ctrl+Z)")
        self._redo_btn = QPushButton("↷")
        self._redo_btn.setToolTip("Redo (Ctrl+Shift+Z)")
        for b in [self._undo_btn, self._redo_btn]:
            b.setFixedSize(34, 28)
            b.setEnabled(False)
            tb_row.addWidget(b)
        self._undo_btn.clicked.connect(self._undo)
        self._redo_btn.clicked.connect(self._redo)
        _sep = QFrame()
        _sep.setFrameShape(QFrame.VLine)
        _sep.setFrameShadow(QFrame.Sunken)
        _sep.setFixedHeight(22)
        tb_row.addWidget(_sep)

        self._zoom_btn = QPushButton("🔍 Zoom")
        self._pan_btn  = QPushButton("✋ Pan")
        self._home_btn = QPushButton("⌂ Reset")
        self._zoom_btn.setToolTip("Zoom: drag a rectangle on the plot")
        self._pan_btn.setToolTip("Pan: drag to move the view")
        self._home_btn.setToolTip(
            "Reset view: restore the original axis limits after zoom/pan\n"
            "(does not affect data or settings)")
        self._zoom_btn.setCheckable(True)
        self._pan_btn.setCheckable(True)
        for b in [self._zoom_btn, self._pan_btn, self._home_btn]:
            b.setFixedHeight(28)
            tb_row.addWidget(b)
        tb_row.addStretch()
        self._coord_label = QLabel("—")
        self._coord_label.setFixedHeight(28)
        self._coord_label.setMinimumWidth(200)
        self._coord_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        from PyQt5.QtGui import QFont
        if sys.platform == "darwin":
            _mono_family = "Menlo"
        elif sys.platform == "win32":
            _mono_family = "Courier New"
        else:
            _mono_family = "DejaVu Sans Mono"
        _mono = QFont(_mono_family)
        _mono.setStyleHint(QFont.Monospace)
        self._coord_label.setFont(_mono)
        tb_row.addWidget(self._coord_label)
        rv.addLayout(tb_row)
        rv.addWidget(self.canvas)

        self._reset_leg_btn = QPushButton("↺ Legend")
        self._reset_leg_btn.setFixedHeight(28)
        self._reset_leg_btn.setToolTip("Reset the legend to its automatic position")
        self._reset_leg_btn.clicked.connect(self._reset_legend_pos)
        tb_row.insertWidget(tb_row.indexOf(self._home_btn) + 1, self._reset_leg_btn)

        self._annot_btn = QPushButton("✎ Text")
        self._annot_btn.setFixedHeight(28)
        self._annot_btn.setToolTip("Add a text annotation")
        self._annot_btn.clicked.connect(self._add_annotation)
        tb_row.insertWidget(tb_row.indexOf(self._reset_leg_btn) + 1, self._annot_btn)

        self._zoom_btn.toggled.connect(self._toggle_zoom)
        self._pan_btn.toggled.connect(self._toggle_pan)
        self._home_btn.clicked.connect(self._home)

        # legend drag events
        self.canvas.mpl_connect("button_press_event",   self._on_mouse_press)
        self.canvas.mpl_connect("motion_notify_event",  self._on_mouse_move)
        self.canvas.mpl_connect("button_release_event", self._on_mouse_release)

        splitter.addWidget(right)
        splitter.handle(1).installEventFilter(self)
        splitter.handle(1).setToolTip("Double-click to hide or show the control panel")
        splitter.setStretchFactor(1, 1)

    # ------------------------------------------------------------------
    # Custom toolbar
    # ------------------------------------------------------------------

    def _toggle_zoom(self, on: bool):
        if on:
            self._pan_btn.setChecked(False)
            self._nav.zoom()
        else:
            # call zoom again to deactivate if currently in zoom mode
            if "zoom" in str(self._nav.mode):
                self._nav.zoom()

    def _toggle_pan(self, on: bool):
        if on:
            self._zoom_btn.setChecked(False)
            self._nav.pan()
        else:
            if "pan" in str(self._nav.mode):
                self._nav.pan()

    def _home(self):
        self._zoom_btn.setChecked(False)
        self._pan_btn.setChecked(False)
        self._nav.home()

    def _reset_legend_pos(self):
        """Reset legend to automatic positioning."""
        self._legend_pos = None
        self._plot()

    # ------------------------------------------------------------------
    # Geometry / preferences
    # ------------------------------------------------------------------

    def _remember_panel_width(self):
        """Store the left panel width, unless the panel is collapsed."""
        width = self._splitter.sizes()[0]
        if width > 0:
            self._panel_width = width

    def _sync_panel_action(self):
        """Make the View menu entry reflect the real splitter state."""
        self._panel_act.setChecked(self._splitter.sizes()[0] > 0)

    def _set_panel_visible(self, visible: bool):
        """Collapse the left panel, or reopen it at its last width."""
        self._remember_panel_width()
        total = sum(self._splitter.sizes())
        # setSizes() never goes below the minimum width, except for 0
        width = self._panel_width if visible else 0
        self._splitter.setSizes([width, max(1, total - width)])
        self._sync_panel_action()

    def _restore_geometry(self):
        p = self._prefs
        self.move(p.get("window_x", 100), p.get("window_y", 100))
        self.resize(p.get("window_w", 1200), p.get("window_h", 760))
        # the panel is always visible at startup (0 was saved when collapsed)
        sp = p.get("splitter_pos") or DEFAULT_PREFS["splitter_pos"]
        self._panel_width = sp
        total = self._splitter.width() or (p.get("window_w", 1200))
        self._splitter.setSizes([sp, max(1, total - sp)])
        left_state = p.get("left_splitter")
        if left_state and isinstance(left_state, str):
            self._left_splitter.restoreState(
                QByteArray.fromBase64(left_state.encode()))
            # restoreState() also restores these properties
            self._left_splitter.setOrientation(Qt.Vertical)
            self._left_splitter.setChildrenCollapsible(False)
        # restore saved color palette
        saved_palette = p.get("last_basic_palette", "")
        if saved_palette:
            apply_basic_palette(saved_palette)
        def _check_palette_action():
            act = self._palette_actions.get(saved_palette) or self._palette_actions.get("")
            if act:
                act.setChecked(True)
        QTimer.singleShot(0, _check_palette_action)

    def _collect_geometry(self) -> dict:
        geo  = self.geometry()
        self._remember_panel_width()
        return {
            "window_x":   geo.x(),
            "window_y":   geo.y(),
            "window_w":   geo.width(),
            "window_h":   geo.height(),
            "splitter_pos": self._panel_width,
            "left_splitter": bytes(
                self._left_splitter.saveState().toBase64()).decode("ascii"),
        }

    def _set_palette(self, name: str):
        """Apply a color palette to the basic colors grid and save to prefs."""
        if name:
            apply_basic_palette(name)
        else:
            restore_basic_palette()
        self._prefs["last_basic_palette"] = name
        if name in self._palette_actions:
            self._palette_actions[name].setChecked(True)
        try:
            from .preferences import save_prefs
            prefs = dict(self._prefs)
            prefs.update(self._collect_geometry())
            prefs.update(self.style_settings)
            save_prefs(prefs)
        except Exception as e:
            print(f"Warning: could not save preferences: {e}", file=sys.stderr)

    def _save_preferences(self):
        """Save current geometry + style settings as user preferences."""
        prefs = dict(self._prefs)
        prefs.update(self._collect_geometry())
        prefs.update(self.style_settings)
        # preserve custom colors
        prefs["custom_colors"] = self._prefs.get("custom_colors", [])
        save_prefs(prefs)
        self._prefs = prefs
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.information(self, "Preferences saved",
                                f"Preferences saved to:\n{PREFS_PATH}")

    def _reset_preferences(self):
        from PyQt5.QtWidgets import QMessageBox
        reply = QMessageBox.question(self, "Reset preferences",
                                     "Reset all preferences to defaults?",
                                     QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            save_prefs(dict(DEFAULT_PREFS))
            self._prefs = dict(DEFAULT_PREFS)
            QMessageBox.information(self, "Done",
                                    "Preferences reset. Restart PyGRA to apply.")

    def closeEvent(self, event):
        """Offer to save unsaved changes, then auto-save the geometry."""
        if self.confirm_close and self._update_modified():
            choice = self._show_save_prompt()
            if choice == QMessageBox.Cancel or (
                    choice == QMessageBox.Save and not self._save_state()):
                event.ignore()
                return
        self._modified_timer.stop()
        prefs = dict(self._prefs)
        prefs.update(self._collect_geometry())
        save_prefs(prefs)
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Unsaved changes
    # ------------------------------------------------------------------

    def _fingerprint(self) -> str:
        """Comparable form of the session (see :func:`state.state_fingerprint`)."""
        style = dict(self.style_settings)
        if style.get("dpi") in self._saved_dpis:
            style["dpi"] = None
        return state_fingerprint(self.dataset_widgets, self._get_axis_settings(),
                                 style, self._annotations)

    def _mark_saved(self):
        """Take the current session as the reference for unsaved changes."""
        # DPI values that count as unchanged: exporting a figure adds its own
        self._saved_dpis = {self.style_settings.get("dpi")}
        self._saved_fingerprints = {self._fingerprint()}
        self._update_modified()

    @contextmanager
    def _loading_data(self):
        """
        Keep an unmodified session unmodified while series are added.

        The new state is added to the references rather than replacing
        them, so undoing the load is not a change either.
        """
        was_modified = self._is_modified()
        yield
        if not was_modified:
            self._saved_fingerprints.add(self._fingerprint())

    def _is_modified(self) -> bool:
        """Whether there are series and the session differs from the references."""
        if not self.dataset_widgets:
            return False
        try:
            return self._fingerprint() not in self._saved_fingerprints
        except (TypeError, ValueError) as e:
            # better one question too many than losing work
            print(f"Warning: could not compare the session: {e}", file=sys.stderr)
            return True

    def _update_modified(self) -> bool:
        """Compare with the reference now and show the result in the title."""
        self._modified_timer.stop()
        modified = self._is_modified()
        self.setWindowTitle(("*" if modified else "") + self.TITLE)
        return modified

    def _build_save_prompt(self) -> QMessageBox:
        """Message box about unsaved changes, not shown yet."""
        box = QMessageBox(QMessageBox.Warning, "PyGRA",
                          "The session has unsaved changes.",
                          QMessageBox.Save | QMessageBox.Discard
                          | QMessageBox.Cancel, self)
        box.setInformativeText("Save the session before closing?")
        box.setDefaultButton(QMessageBox.Save)
        box.setEscapeButton(QMessageBox.Cancel)
        return box

    def _show_save_prompt(self) -> int:
        """Ask what to do with unsaved changes: Save, Discard or Cancel."""
        return self._build_save_prompt().exec_()

    # ------------------------------------------------------------------
    # Legend drag
    # ------------------------------------------------------------------

    def _on_mouse_press(self, event):
        if self._zoom_btn.isChecked() or self._pan_btn.isChecked():
            return
        ax = self.fig.axes[0] if self.fig.axes else None
        if ax is None:
            return

        # check annotation artists
        self._dragging_annot_idx = -1
        for i, txt in enumerate(self._annot_artists):
            try:
                hit, _ = txt.contains(event)
            except Exception:
                hit = False
            if not hit:
                continue
            if event.button == 3:                          # right-click → delete
                menu = QMenu(self)
                del_act = menu.addAction("Delete annotation")
                from PyQt5.QtGui import QCursor
                chosen = menu.exec_(QCursor.pos())
                if chosen == del_act:
                    self._push_history()
                    self._annotations.pop(i)
                    self._plot()
                return
            if event.dblclick:                             # double-click → edit
                dlg = TextAnnotationDialog(self._annotations[i], self)
                if dlg.exec_():
                    cfg = dlg.get_config()
                    self._push_history()
                    self._annotations[i].update(cfg)
                    self._plot()
                return
            self._dragging_annot_idx = i                   # single left-click → drag
            self._begin_drag()
            return

        # check percentage labels
        self._dragging_pct_idx = -1
        for i, txt in enumerate(self._pct_text_artists):
            try:
                if txt.contains(event)[0]:
                    self._dragging_pct_idx = i
                    return
            except Exception:
                pass

        if event.dblclick and event.button in (1, MouseButton.LEFT):
            if self._activate_tab_for_clicked_curve(ax, event):
                return

        # check legend
        leg = ax.get_legend()
        if leg and leg.contains(event)[0]:
            self._dragging_legend = True
            self._begin_drag()

    def _activate_tab_for_clicked_curve(self, ax, event) -> bool:
        """Switch to the series tab for a double-clicked plot line."""
        if event.inaxes is None or event.inaxes not in self.fig.axes:
            return False
        lines = [ln for a in self.fig.axes for ln in a.get_lines()]
        for line in lines:
            old_pickradius = None
            try:
                old_pickradius = line.get_pickradius()
                line.set_pickradius(8)
                hit, _ = line.contains(event)
            except Exception:
                hit = False
            finally:
                try:
                    if old_pickradius is not None:
                        line.set_pickradius(old_pickradius)
                except Exception:
                    pass
            if not hit:
                continue
            label = line.get_label()
            for index, dw in enumerate(self.dataset_widgets):
                if label == dw.get_config().get("label"):
                    self.datasets_tab.setCurrentIndex(index)
                    return True
        return False

    def _on_mouse_move(self, event):
        # coordinate display
        if event.inaxes is not None and not (self._zoom_btn.isChecked() or self._pan_btn.isChecked()):
            self._coord_label.setText(f"x = {event.xdata:.4g}   y = {event.ydata:.4g}")
        else:
            self._coord_label.setText("—")

        # drag annotation
        if self._dragging_annot_idx >= 0:
            ax = self.fig.axes[0] if self.fig.axes else None
            if ax is not None:
                try:
                    fx, fy = ax.transAxes.inverted().transform((event.x, event.y))
                    txt = self._annot_artists[self._dragging_annot_idx]
                    txt.set_position((fx, fy))
                    self._annotations[self._dragging_annot_idx]["x"] = fx
                    self._annotations[self._dragging_annot_idx]["y"] = fy
                    self._drag_moved = True
                    self.canvas.draw_idle()
                except (ValueError, RuntimeError, IndexError):
                    pass
            return

        # drag percentage label
        if self._dragging_pct_idx >= 0:
            ax = self.fig.axes[0] if self.fig.axes else None
            if ax is not None and event.xdata is not None:
                try:
                    x_d, y_d = ax.transData.inverted().transform((event.x, event.y))
                    txt = self._pct_text_artists[self._dragging_pct_idx]
                    txt.set_position((x_d, y_d))
                    while len(self._pct_label_positions) <= self._dragging_pct_idx:
                        self._pct_label_positions.append(None)
                    self._pct_label_positions[self._dragging_pct_idx] = (x_d, y_d)
                    self.canvas.draw_idle()
                except (ValueError, RuntimeError, IndexError):
                    pass
            return

        if not self._dragging_legend:
            return
        ax = self.fig.axes[0] if self.fig.axes else None
        if ax is None:
            return
        # convert display (pixel) coords to axes fraction via transform
        try:
            inv = ax.transAxes.inverted()
            fx, fy = inv.transform((event.x, event.y))
        except (ValueError, RuntimeError):
            return
        self._legend_pos = (fx, fy)
        self._drag_moved = True
        leg = ax.get_legend()
        if leg:
            leg.set_bbox_to_anchor((fx, fy), transform=ax.transAxes)
            leg._loc = 6
            self.canvas.draw_idle()

    def _on_mouse_release(self, event):
        self._dragging_legend = False
        self._dragging_pct_idx = -1
        self._dragging_annot_idx = -1
        self._end_drag()

    def _begin_drag(self):
        """Take the pre-drag snapshot; it is pushed on release if anything moved."""
        self._pending_snap = None if self._restoring else self._snapshot()
        self._drag_moved = False

    def _end_drag(self):
        if self._pending_snap is not None and self._drag_moved:
            self._push_history(self._pending_snap)
        self._pending_snap = None
        self._drag_moved = False

    def eventFilter(self, obj, event):
        from PyQt5.QtCore import QEvent
        if obj is self.datasets_tab.tabBar():
            if event.type() == QEvent.MouseButtonPress:
                self._begin_drag()
            elif event.type() == QEvent.MouseButtonRelease:
                self._end_drag()
        elif obj is self._splitter.handle(1):
            if event.type() == QEvent.MouseButtonPress:
                # width before the drag, which may collapse the panel
                self._remember_panel_width()
            elif (event.type() == QEvent.MouseButtonDblClick
                  and event.button() == Qt.LeftButton):
                self._set_panel_visible(self._splitter.sizes()[0] == 0)
                return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # File actions
    # ------------------------------------------------------------------

    def _load_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Open data files", "",
            "Data files (*.dat *.txt *.csv *);;All files (*)",
        )
        if not paths:
            return
        snap = self._snapshot()
        n_before = len(self.dataset_widgets)
        for path in paths:
            self._load_file(path)
        if len(self.dataset_widgets) != n_before:
            self._push_history(snap)

    def _load_file(self, path: str, xcol: int = 0, ycol: int = 1,
                   dxcol: int = 0, dycol: int = 0, dy_low_col: int = 0,
                   dy_high_col: int = 0, step: int = 1):
        try:
            ds = DataSet(path, step=step)
            if ds.skipped_rows:
                n = len(ds.skipped_rows)
                examples = "\n".join(
                    f"  line {ln}: {content}"
                    for ln, content in ds.skipped_rows[:5]
                )
                tail = f"\n  … and {n - 5} more" if n > 5 else ""
                QMessageBox.warning(
                    self, "Rows skipped",
                    f"{n} row{'s' if n != 1 else ''} could not be parsed in:\n{path}\n\n"
                    f"Non-numeric content was ignored:\n{examples}{tail}"
                )
            if ds.ncols == 0:
                QMessageBox.warning(self, "Empty file", f"No numeric data in:\n{path}")
                return None
            with self._loading_data():
                self.datasets.append(ds)
                dw = self._add_dataset_widget(ds)
                if xcol != 0 and xcol < ds.ncols: dw.xcol.setValue(xcol)
                if ycol != 1 and ycol < ds.ncols: dw.ycol.setValue(ycol)
                if dxcol > 0 and dxcol < ds.ncols: dw.dxcol.setValue(dxcol)
                if dycol > 0 and dycol < ds.ncols: dw.dycol.setValue(dycol)
                if dy_low_col > 0 and dy_low_col < ds.ncols: dw.dy_low_col.setValue(dy_low_col)
                if dy_high_col > 0 and dy_high_col < ds.ncols: dw.dy_high_col.setValue(dy_high_col)
            return dw
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not load {path}:\n{e}")
            return None

    def _add_dataset_widget(self, ds: DataSet) -> DatasetWidget:
        color = COLORS[len(self.dataset_widgets) % len(COLORS)]
        n = sum(1 for dw in self.dataset_widgets if dw.dataset is ds)
        tab_name = ds.name if n == 0 else f"{ds.name} [{n + 1}]"
        dw = DatasetWidget(
            ds, color,
            on_duplicate=self._duplicate_series,
            on_replot=self._refresh_series_combo_and_plot,
            on_before_change=self._push_history,
            get_axis_colors=lambda: dict(self._axis_colors),
            set_axis_colors=self._set_axis_colors,
            is_right_yaxis_on=self.right_yaxis.isChecked,
        )
        self._modified_timer.start()     # also reached from the command line
        self.dataset_widgets.append(dw)
        self.datasets_tab.addTab(dw, tab_name)
        self.datasets_tab.setCurrentWidget(dw)
        self._refresh_series_combo()
        return dw

    def _duplicate_series(self, ds: DataSet) -> DatasetWidget:
        self._push_history()
        with self._loading_data():
            return self._add_dataset_widget(ds)

    def _close_tab(self, index: int):
        """Remove a series tab and its associated data."""
        if index < 0 or index >= len(self.dataset_widgets):
            return
        self._push_history()
        dw = self.dataset_widgets[index]
        # also remove the dataset if no other widget references it
        ds = dw.dataset
        self.dataset_widgets.pop(index)
        self.datasets_tab.removeTab(index)
        other_refs = [w for w in self.dataset_widgets if w.dataset is ds]
        if not other_refs and ds in self.datasets:
            self.datasets.remove(ds)
        self._refresh_series_combo()

    def _on_series_combo_changed(self, index: int):
        if self._syncing_series_nav:
            return
        if 0 <= index < self.datasets_tab.count():
            self._syncing_series_nav = True
            self.datasets_tab.setCurrentIndex(index)
            self._syncing_series_nav = False

    def _on_tab_moved(self, from_idx: int, to_idx: int):
        # keep dataset_widgets in tab order (drives plot and legend order);
        # no replot needed — user will press Plot.
        # A drag may emit several moves: the pre-drag snapshot taken on
        # tab-bar press is pushed once on release (see eventFilter).
        if self._pending_snap is not None:
            self._drag_moved = True
        else:
            self._push_history()
        widget = self.dataset_widgets.pop(from_idx)
        self.dataset_widgets.insert(to_idx, widget)
        self._refresh_series_combo()

    def _on_datasets_tab_changed(self, index: int):
        if self._syncing_series_nav:
            return
        if index != self._series_combo.currentIndex():
            self._syncing_series_nav = True
            self._series_combo.setCurrentIndex(index)
            self._syncing_series_nav = False

    def _refresh_series_combo(self):
        current = self.datasets_tab.currentIndex()
        self._syncing_series_nav = True
        self._series_combo.clear()
        for dw in self.dataset_widgets:
            label = dw.get_config().get("label") or dw.dataset.name
            self._series_combo.addItem(label)
        if 0 <= current < self._series_combo.count():
            self._series_combo.setCurrentIndex(current)
        self._syncing_series_nav = False

    def _refresh_series_combo_and_plot(self):
        self._refresh_series_combo()
        self._plot()

    def _export_active(self):
        idx = self.datasets_tab.currentIndex()
        if idx < 0 or idx >= len(self.dataset_widgets):
            return
        ds = self.dataset_widgets[idx].dataset
        path, _ = QFileDialog.getSaveFileName(
            self, "Export data", ds.name + "_export.dat",
            "Data files (*.dat *.txt);;All files (*)"
        )
        if path:
            try:
                header = "  ".join(f"col{i}" for i in range(ds.ncols))
                np.savetxt(path, ds.arr, header=header, fmt="%.10g")
                QMessageBox.information(self, "Exported", f"Data saved to:\n{path}")
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    # ------------------------------------------------------------------
    # View actions
    # ------------------------------------------------------------------

    def _open_style(self):
        dlg = StyleDialog(self.style_settings, self,
                          right_yaxis=self.right_yaxis.isChecked())
        if dlg.exec_() == QDialog.Accepted:
            self._push_history()
            self.style_settings = dlg.get_settings()

    # ------------------------------------------------------------------
    # Analysis actions
    # ------------------------------------------------------------------

    def _active_widget(self):
        idx = self.datasets_tab.currentIndex()
        if 0 <= idx < len(self.dataset_widgets):
            return self.dataset_widgets[idx]
        return None

    def _transform_active(self):
        dw = self._active_widget()
        if not dw:
            return
        dlg = TransformDialog(dw.dataset.ncols, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        cfg = dlg.get_config()
        snap = self._snapshot()
        try:
            apply_transform(dw.dataset, cfg)
            self._push_history(snap)
            dw.refresh_col_ranges()
            msg = (f"New column {dw.dataset.ncols - 1} added."
                   if cfg["new_col"] else f"Column {cfg['col']} updated.")
            QMessageBox.information(self, "Done", msg)
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def _stats_active(self):
        dw = self._active_widget()
        if dw:
            StatsDialog(dw.dataset, self).exec_()

    def _edit_data_active(self):
        """Open a table editor for the active series data."""
        dw = self._active_widget()
        if not dw:
            return
        snap = self._snapshot()      # the dialog writes ds.arr before accept()
        dlg = DataEditorDialog(dw.dataset, self)
        if dlg.exec_() == QDialog.Accepted:
            self._push_history(snap)
            for w in self.dataset_widgets:
                if w.dataset is dw.dataset:
                    w.refresh_col_ranges()
            self._plot()

    def _fit_active(self):
        dw = self._active_widget()
        if not dw:
            return
        cfg = dw.get_config()

        # build fit dialog with last settings if available
        fit_cfg = getattr(dw, "_last_fit_cfg", {
            "fit_method":     "Gaussian (distribution)",
            "poly_deg":       3,
            "custom_formula": "a * exp(-b * x)",
            "custom_params":  ["a", "b"],
            "custom_p0":      "",
            "fit_color":      "#d62728",
        })
        dlg = FitDialog(fit_cfg, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        fit_cfg = dlg.get_config()
        dw._last_fit_cfg = fit_cfg

        method = fit_cfg["fit_method"]
        color  = fit_cfg["fit_color"]

        # pick data column
        if cfg["hist_mode"]:
            data = dw.dataset.col(cfg["hcol"])
        else:
            data = dw.dataset.col(cfg["xcol"])

        if data is None:
            QMessageBox.warning(self, "Fit", "No data in selected column.")
            return

        x_src = dw.dataset.col(cfg["xcol"]) if not cfg["hist_mode"] else None
        y_src = dw.dataset.col(cfg["ycol"]) if not cfg["hist_mode"] else None

        # --- resolve fit x range ---
        if fit_cfg.get("fit_use_zoom", False):
            ax = self.fig.axes[0] if self.fig.axes else None
            if ax:
                xmin, xmax = ax.get_xlim()
            else:
                xmin, xmax = None, None
        else:
            raw_min = fit_cfg.get("fit_xmin", -1e10)
            raw_max = fit_cfg.get("fit_xmax",  1e10)
            xmin = raw_min if raw_min > -1e9 else None
            xmax = raw_max if raw_max <  1e9 else None

        if x_src is not None and y_src is not None:
            mask = np.ones(len(x_src), dtype=bool)
            if xmin is not None:
                mask &= x_src >= xmin
            if xmax is not None:
                mask &= x_src <= xmax
            x_src = x_src[mask]
            y_src = y_src[mask]

        if cfg["hist_mode"]:
            if xmin is not None:
                data = data[data >= xmin]
            if xmax is not None:
                data = data[data <= xmax]

        try:
            if method in ("spline", "linear fit", "polynomial fit"):
                if x_src is None or y_src is None:
                    QMessageBox.warning(self, "Fit", "Interpolation requires x and y columns.")
                    return
                x_plot_min = xmin if xmin is not None else x_src.min()
                x_plot_max = xmax if xmax is not None else x_src.max()
                xi = np.linspace(x_plot_min, x_plot_max, 300)
                if method == "spline":
                    idx_s = np.argsort(x_src)
                    from scipy.interpolate import make_interp_spline as mbs
                    spl = mbs(x_src[idx_s], y_src[idx_s], k=min(3, len(x_src) - 1))
                    yi = spl(xi)
                    lbl = "spline"
                elif method == "linear fit":
                    p = np.polyfit(x_src, y_src, 1)
                    yi = np.polyval(p, xi)
                    lbl = f"linear  a={p[0]:.4g}  b={p[1]:.4g}"
                else:
                    deg = fit_cfg["poly_deg"]
                    p   = np.polyfit(x_src, y_src, deg)
                    yi  = np.polyval(p, xi)
                    lbl = f"poly deg={deg}"
                xf, yf = xi, yi

            elif method in ("Gaussian curve", "Exponential curve"):
                if x_src is None or y_src is None:
                    QMessageBox.warning(self, "Fit", "Curve fit requires x and y columns.")
                    return
                if method == "Gaussian curve":
                    xf, yf, lbl, params = fit_gaussian_curve(x_src, y_src)
                else:
                    xf, yf, lbl, params = fit_exponential_curve(x_src, y_src)
                param_str = "\n".join(f"  {k} = {v:.6g}" for k, v in params.items())
                QMessageBox.information(self, f"Fit: {method}", f"{lbl}\n\nParameters:\n{param_str}")

            elif method == "Custom...":
                raw_p0 = fit_cfg.get("custom_p0", "").strip()
                p0_arg = None
                if raw_p0:
                    try:
                        p0_arg = [float(v) for v in raw_p0.split(",")]
                    except ValueError:
                        QMessageBox.warning(self, "Fit", "Invalid initial parameters — using auto.")
                if cfg["hist_mode"]:
                    xf, yf, lbl, params = fit_custom(
                        data, None,
                        fit_cfg["custom_formula"], fit_cfg["custom_params"], p0=p0_arg,
                    )
                else:
                    if x_src is None or y_src is None:
                        QMessageBox.warning(self, "Fit", "Custom fit requires x and y columns.")
                        return
                    xf, yf, lbl, params = fit_custom(
                        x_src, y_src,
                        fit_cfg["custom_formula"], fit_cfg["custom_params"], p0=p0_arg,
                    )
                param_str = "\n".join(f"  {k} = {v:.6g}" for k, v in params.items())
                QMessageBox.information(self, "Custom fit", f"{lbl}\n\nParameters:\n{param_str}")

            else:
                xf, yf, lbl, params = FIT_FUNCTIONS[method](data)

                # scale PDF to match histogram normalisation
                if cfg["hist_mode"]:
                    norm = cfg.get("hist_norm", "count")
                    bins = cfg["hist_nbins"] if cfg["hist_bins"] == "manual" else cfg["hist_bins"]
                    counts, edges = np.histogram(data, bins=bins)
                    bin_width = np.mean(np.diff(edges))
                    if norm == "count":
                        # PDF × N × bin_width gives expected counts per bin
                        yf = yf * counts.sum() * bin_width
                    elif norm == "probability":
                        # PDF × bin_width gives probability per bin
                        yf = yf * bin_width
                    # density: no scaling needed, PDF already in correct units

                param_str = "\n".join(f"  {k} = {v:.6g}" for k, v in params.items())
                QMessageBox.information(self, f"Fit: {method}", f"{lbl}\n\nParameters:\n{param_str}")

            layer = FitLayer(
                label=lbl,
                x=xf, y=yf,
                color=color,
                source_label=cfg["label"] or dw.dataset.name,
            )
            self._push_history()
            self.fit_layers.append(layer)
            self._add_fit_layer_widget(layer)
            self._plot()

        except Exception as e:
            QMessageBox.critical(self, "Fit error", str(e))

    # ------------------------------------------------------------------
    # Fit layer panel
    # ------------------------------------------------------------------

    def _add_fit_layer_widget(self, layer: FitLayer):
        w = FitLayerWidget(
            layer,
            on_remove=self._remove_fit_layer,
            on_toggle=self._toggle_fit_layer,
            on_edit=self._edit_fit_layer,
        )
        # insert before the trailing stretch
        count = self._fit_layout.count()
        self._fit_layout.insertWidget(count - 1, w)

    def _remove_fit_layer(self, layer: FitLayer):
        self._push_history()
        self.fit_layers.remove(layer)
        # rebuild fit panel
        self._rebuild_fit_panel()
        self._plot()

    def _toggle_fit_layer(self, layer: FitLayer, visible: bool):
        layer.visible = visible
        self._plot()

    def _edit_fit_layer(self, layer: FitLayer, widget: "FitLayerWidget"):
        """Open appearance dialog for a fit layer on double-click."""
        from PyQt5.QtWidgets import (QDialog, QDialogButtonBox,
                                     QFormLayout, QVBoxLayout, QLineEdit,
                                     QPushButton, QComboBox, QDoubleSpinBox)
        from .constants import LINESTYLES, LINESTYLE_LABELS

        dlg = QDialog(self)
        dlg.setWindowTitle("Edit fit layer")
        layout = QVBoxLayout(dlg)
        form = QFormLayout()

        label_edit = QLineEdit(layer.label)
        form.addRow("Label:", label_edit)

        ls_combo = QComboBox()
        ls_combo.addItems(LINESTYLE_LABELS)
        ls = layer.linestyle if layer.linestyle != "None" else "--"
        if ls in LINESTYLES:
            ls_combo.setCurrentIndex(LINESTYLES.index(ls))
        form.addRow("Line style:", ls_combo)

        lw_spin = QDoubleSpinBox()
        lw_spin.setRange(0.1, 10); lw_spin.setSingleStep(0.5)
        lw_spin.setValue(layer.linewidth)
        form.addRow("Line width:", lw_spin)

        _color = [layer.color]
        color_btn = QPushButton(layer.color)
        color_btn.setStyleSheet(
            f"background-color: {layer.color}; border: 1px solid #888; "
            f"border-radius: 4px; padding: 4px 8px;"
        )
        def pick_color():
            from .dialogs import pick_color as _pick
            new_c = _pick(_color[0], dlg)
            if new_c != _color[0]:
                _color[0] = new_c
                color_btn.setText(_color[0])
                color_btn.setStyleSheet(
                    f"background-color: {_color[0]}; border: 1px solid #888; "
                    f"border-radius: 4px; padding: 4px 8px;"
                )
        color_btn.clicked.connect(pick_color)
        form.addRow("Line color:", color_btn)

        layout.addLayout(form)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        layout.addWidget(btns)

        if dlg.exec_() == QDialog.Accepted:
            self._push_history()
            layer.label     = label_edit.text()
            layer.linestyle = LINESTYLES[ls_combo.currentIndex()]
            layer.linewidth = lw_spin.value()
            layer.color     = _color[0]
            widget._refresh_label()
            widget.color_dot.setStyleSheet(f"color: {layer.color}; font-size: 14px;")
            self._plot()

    def _rebuild_fit_panel(self):
        # clear all widgets except the stretch
        while self._fit_layout.count() > 1:
            item = self._fit_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for layer in self.fit_layers:
            self._add_fit_layer_widget(layer)

    # ------------------------------------------------------------------
    # Session save / load
    # ------------------------------------------------------------------

    def _get_axis_settings(self) -> dict:
        return {
            "xl": self.xl.text(), "yl": self.yl.text(),
            "title": self.title_edit.text(),
            "logx": self.logx.isChecked(), "logy": self.logy.isChecked(),
            "xmin": self.xmin.text(), "xmax": self.xmax.text(),
            "ymin": self.ymin.text(), "ymax": self.ymax.text(),
            "right_yaxis": self.right_yaxis.isChecked(),
            "right_ylabel": self.right_ylabel.text(),
            "logy_right": self.logy_right.isChecked(),
            "ymin_right": self.ymin_right_edit.text(),
            "ymax_right": self.ymax_right_edit.text(),
            **self._axis_colors,
        }

    def _set_axis_colors(self, colors: dict):
        """Set the y-axis color options; missing keys get their default."""
        self._axis_colors = {k: colors.get(k, default)
                             for k, default in DEFAULT_AXIS_COLORS.items()}

    def _apply_axis_settings(self, s: dict):
        self.xl.setText(s.get("xl", ""))
        self.yl.setText(s.get("yl", ""))
        self.title_edit.setText(s.get("title", ""))
        self.logx.setChecked(s.get("logx", False))
        self.logy.setChecked(s.get("logy", False))
        self.xmin.setText(s.get("xmin", "")); self.xmax.setText(s.get("xmax", ""))
        self.ymin.setText(s.get("ymin", "")); self.ymax.setText(s.get("ymax", ""))
        self.right_yaxis.setChecked(s.get("right_yaxis", False))
        self.right_ylabel.setText(s.get("right_ylabel", ""))
        self.logy_right.setChecked(s.get("logy_right", False))
        self.ymin_right_edit.setText(s.get("ymin_right", ""))
        self.ymax_right_edit.setText(s.get("ymax_right", ""))
        self._set_axis_colors(s)
        # toggled only fires on a change, so sync visibility explicitly
        self._toggle_right_yaxis_controls(self.right_yaxis.isChecked())

    def _toggle_right_yaxis_controls(self, checked: bool):
        """Show the right y-axis controls only when the right axis is enabled."""
        for widget in (self._right_ylabel_lbl, self.right_ylabel,
                       self.logy_right,
                       self._ymin_right_lbl, self.ymin_right_edit,
                       self._ymax_right_lbl, self.ymax_right_edit):
            widget.setVisible(checked)

    def _save_state(self) -> bool:
        """Ask for a file and save the session; return whether it was saved."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save session", "session.json", "JSON (*.json);;All files (*)"
        )
        if not path:
            return False
        try:
            save_state(path, self.dataset_widgets,
                       self._get_axis_settings(), self.style_settings,
                       self._annotations, self._export_size)
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            return False
        self._mark_saved()
        QMessageBox.information(self, "Saved", f"Session saved to:\n{path}")
        return True

    def _load_state(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Load session", "", "JSON (*.json);;All files (*)"
        )
        if not paths:
            return
        try:
            self._apply_state(load_state(paths[0]))
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def _load_state_from_path(self, path: str):
        self._apply_state(load_state(path))

    def _apply_state(self, state: dict):
        self.datasets.clear()
        self.dataset_widgets.clear()
        self.fit_layers.clear()
        self._rebuild_fit_panel()
        while self.datasets_tab.count():
            self.datasets_tab.removeTab(0)

        for s in state["series"]:
            ds = DataSet.__new__(DataSet)
            ds.path = s["path"]; ds.name = s["name"]
            ds.raw  = s["data"].tolist(); ds.arr  = s["data"]
            self.datasets.append(ds)
            dw = self._add_dataset_widget(ds)
            cfg = s["config"]
            hist2d = cfg.get("hist2d_mode", False)
            # in hist2d mode get_config() reports xcol2/ycol2 as xcol/ycol
            (dw.xcol2 if hist2d else dw.xcol).setValue(cfg.get("xcol", 0))
            (dw.ycol2 if hist2d else dw.ycol).setValue(cfg.get("ycol", 1))
            dw.dxcol.setValue(cfg.get("dxcol", -1))
            dw.dycol.setValue(cfg.get("dycol", -1))
            dw.dy_low_col.setValue(cfg.get("dy_low_col", -1))
            dw.dy_high_col.setValue(cfg.get("dy_high_col", -1))
            dw.hcol.setValue(cfg.get("hcol", 0))
            dw._series_style["label"] = cfg.get("label", ds.name)
            if hist2d:
                dw.set_mode("hist2d")
            elif cfg.get("hist_mode", False):
                dw.set_mode("histogram")
            else:
                dw.set_mode("series")
            dw.visible.setChecked(cfg.get("visible", True))
            # per-mode style dicts (v0.9.0+); older sessions only have the
            # flat config, which holds the active mode's style
            for key, style in (("series_style", dw._series_style),
                               ("hist_style",   dw._hist_style),
                               ("hist2d_style", dw._hist2d_style)):
                saved = s.get(key, cfg)
                for k in style:
                    if k in saved: style[k] = saved[k]

        self._apply_axis_settings(state.get("axis_settings", {}))
        self.style_settings = state.get("style_settings", dict(DEFAULT_STYLE_SETTINGS))
        self._annotations = state.get("annotations", [])
        self._export_size = {**DEFAULT_EXPORT_SIZE, **state.get("export_size", {})}
        self._last_axis_settings = self._get_axis_settings()
        self._refresh_series_combo()
        self._mark_saved()

    def _add_annotation(self):
        """Open TextAnnotationDialog and add a new annotation at axes centre."""
        dlg = TextAnnotationDialog(parent=self)
        if not dlg.exec_():
            return
        cfg = dlg.get_config()
        cfg["x"] = 0.5
        cfg["y"] = 0.5
        self._push_history()
        self._annotations.append(cfg)
        self._plot()

    # ------------------------------------------------------------------
    # Undo / redo snapshots
    # ------------------------------------------------------------------

    def _push_history(self, snap: "dict | None" = None):
        """
        Record an undo step (no-op during restore).

        *snap* defaults to the current state; pass a snapshot taken
        earlier when the change has already been applied (drags, dialogs
        that write the data before closing).
        """
        if self._restoring:
            return
        self._history.push(self._snapshot() if snap is None else snap)
        self._modified_timer.start()
        self._update_undo_actions()

    def _update_undo_actions(self):
        if hasattr(self, "_undo_act"):
            self._undo_act.setEnabled(self._history.can_undo())
            self._redo_act.setEnabled(self._history.can_redo())
        if hasattr(self, "_undo_btn"):
            self._undo_btn.setEnabled(self._history.can_undo())
            self._redo_btn.setEnabled(self._history.can_redo())

    def _undo(self):
        snap = self._history.undo(self._snapshot())
        if snap is not None:
            self._restore(snap)
        self._update_undo_actions()

    def _redo(self):
        snap = self._history.redo(self._snapshot())
        if snap is not None:
            self._restore(snap)
        self._update_undo_actions()

    def _on_plot_requested(self):
        """Plot button / Ctrl+Return: record axis-setting edits as one undo step."""
        current = self._get_axis_settings()
        if current != self._last_axis_settings and not self._restoring:
            snap = self._snapshot()
            snap["axis_settings"] = dict(self._last_axis_settings)
            self._push_history(snap)
        self._plot()

    def _snapshot(self) -> dict:
        """
        Capture all user-editable state.

        Dataset arrays are not copied: each dataset is stored with a
        reference to the ``arr`` (and ``raw``) it had at snapshot time.
        This relies on transforms and data edits assigning a new array to
        ``ds.arr`` instead of modifying it in place.  Fit-layer arrays are
        likewise kept by reference, since they are never modified.
        """
        datasets = list(self.datasets)
        for dw in self.dataset_widgets:
            if not any(dw.dataset is ds for ds in datasets):
                datasets.append(dw.dataset)
        series = []
        for dw in self.dataset_widgets:
            series.append({
                "dataset":      dw.dataset,
                # tab bar may already be reordered during a tab drag
                "tab_name":     self.datasets_tab.tabText(self.datasets_tab.indexOf(dw)),
                "mode":         dw.mode(),
                "visible":      dw.visible.isChecked(),
                "columns": {
                    "xcol":  dw.xcol.value(),  "ycol":  dw.ycol.value(),
                    "dxcol": dw.dxcol.value(), "dycol": dw.dycol.value(),
                    "dy_low_col":  dw.dy_low_col.value(),
                    "dy_high_col": dw.dy_high_col.value(),
                    "hcol":  dw.hcol.value(),
                    "xcol2": dw.xcol2.value(), "ycol2": dw.ycol2.value(),
                },
                # label lives in series_style
                "series_style": copy.deepcopy(dw._series_style),
                "hist_style":   copy.deepcopy(dw._hist_style),
                "hist2d_style": copy.deepcopy(dw._hist2d_style),
                "last_fit_cfg": copy.deepcopy(getattr(dw, "_last_fit_cfg", None)),
            })
        current = self.datasets_tab.currentWidget()
        return {
            "datasets":       list(self.datasets),
            "data":           snapshot_datasets(datasets),
            "series":         series,
            "current_tab":    (self.dataset_widgets.index(current)
                               if current in self.dataset_widgets else -1),
            "axis_settings":  self._get_axis_settings(),
            "style_settings": copy.deepcopy(self.style_settings),
            "annotations":    copy.deepcopy(self._annotations),
            "legend_pos":     self._legend_pos,
            "fit_layers": [
                {"label": fl.label, "x": fl.x, "y": fl.y, "color": fl.color,
                 "source_label": fl.source_label, "linestyle": fl.linestyle,
                 "linewidth": fl.linewidth, "visible": fl.visible}
                for fl in self.fit_layers
            ],
        }

    def _restore(self, snap: dict):
        """
        Rebuild series tabs, fit panel and plot from a :meth:`_snapshot`.

        Mutable parts of *snap* are copied, so the snapshot can be restored
        again later (e.g. undo → redo → undo).  Never pushes to the history.
        """
        self._restoring = True
        try:
            # series tabs
            self.dataset_widgets.clear()
            while self.datasets_tab.count():
                w = self.datasets_tab.widget(0)
                self.datasets_tab.removeTab(0)
                w.deleteLater()
            self.datasets = list(snap["datasets"])
            # before widget creation: column counts drive spinbox ranges
            restore_datasets(snap["data"])
            for s in snap["series"]:
                ds = s["dataset"]
                dw = self._add_dataset_widget(ds)
                dw.refresh_col_ranges()
                self.datasets_tab.setTabText(self.datasets_tab.count() - 1,
                                             s["tab_name"])
                cols = s["columns"]
                for name in ("xcol", "ycol", "dxcol", "dycol", "dy_low_col",
                             "dy_high_col", "hcol", "xcol2", "ycol2"):
                    optional = name in ("dxcol", "dycol", "dy_low_col", "dy_high_col")
                    getattr(dw, name).setValue(
                        clamp_column(cols[name], ds.ncols, optional))
                dw.set_mode(s["mode"])
                dw.visible.setChecked(s["visible"])
                for key, style in (("series_style", dw._series_style),
                                   ("hist_style",   dw._hist_style),
                                   ("hist2d_style", dw._hist2d_style)):
                    style.clear()
                    style.update(copy.deepcopy(s[key]))
                if s["last_fit_cfg"] is not None:
                    dw._last_fit_cfg = copy.deepcopy(s["last_fit_cfg"])
            if 0 <= snap["current_tab"] < self.datasets_tab.count():
                self.datasets_tab.setCurrentIndex(snap["current_tab"])

            # global settings
            self._apply_axis_settings(snap["axis_settings"])
            self._last_axis_settings = dict(snap["axis_settings"])
            self.style_settings = copy.deepcopy(snap["style_settings"])
            self._annotations   = copy.deepcopy(snap["annotations"])
            self._legend_pos    = snap["legend_pos"]

            # fit layers
            self.fit_layers.clear()
            for f in snap["fit_layers"]:
                layer = FitLayer(f["label"], f["x"], f["y"], f["color"],
                                 f["source_label"], linestyle=f["linestyle"],
                                 linewidth=f["linewidth"])
                layer.visible = f["visible"]
                self.fit_layers.append(layer)
            self._rebuild_fit_panel()

            self._refresh_series_combo()
            self._plot()
        finally:
            self._restoring = False

    # ------------------------------------------------------------------
    # Plot
    # ------------------------------------------------------------------

    def _plot(self):
        import matplotlib.pyplot as plt
        ss    = self.style_settings
        theme = ss.get("theme", "default")
        try:
            plt.rcdefaults() if theme == "default" else plt.style.use(theme)
        except Exception as e:
            print(f"Warning: could not apply theme '{theme}': {e}", file=sys.stderr)

        self._last_axis_settings = self._get_axis_settings()
        # every plot, undo and redo included; some edits (e.g. the column
        # selectors) are not in the history but are part of the session
        self._modified_timer.start()
        self.fig.clear()
        ax = self.fig.add_subplot(111)

        # reset pct-label positions when the series identity changes
        new_pct_key = tuple(
            (dw.dataset.name, dw.get_config()["hcol"],
             dw.get_config()["hist_bins"], dw.get_config()["hist_nbins"],
             dw.get_config().get("hist_horizontal", False))
            for dw in self.dataset_widgets
            if dw.get_config()["visible"]
            and dw.get_config()["hist_mode"]
            and dw.get_config().get("hist_show_pct", False)
        )
        if new_pct_key != self._pct_series_key:
            self._pct_label_positions = []
            self._pct_series_key = new_pct_key

        result = render_plot(
            fig=self.fig,
            ax=ax,
            dataset_widgets=self.dataset_widgets,
            fit_layers=self.fit_layers,
            annotations=self._annotations,
            style_settings=self.style_settings,
            axis_settings=self._get_axis_settings(),
            legend_pos=self._legend_pos,
            pct_label_positions=self._pct_label_positions,
        )

        self._current_legend  = result["legend"]
        self._pct_text_artists = result["pct_texts"]
        self._annot_artists    = result["annot_artists"]

        self._report_mathtext_errors(result.get("mathtext_errors", []))

        try:
            self.canvas.draw()
        except ValueError as e:
            # safety net: some text still failed to parse; show it literally
            QMessageBox.critical(
                self, "Rendering error",
                f"The figure could not be drawn:\n{e}\n\n"
                "Math formatting has been disabled for all text.")
            for t in self.fig.findobj(matplotlib.text.Text):
                t.set_parse_math(False)
            self.canvas.draw()

    def _report_mathtext_errors(self, errors):
        """Warn (non-blocking) about user strings with unparseable mathtext."""
        if not errors:
            self._last_mathtext_errors = []
            self.statusBar().clearMessage()
            return
        quoted = ", ".join(f'"{t}"' for t in errors)
        msg = (f"Could not parse math in: {quoted}. Mathtext is case-sensitive, "
               "e.g. \\Delta not \\DELTA. The text is shown unformatted.")
        self.statusBar().showMessage(msg)
        # _plot() runs on every edit: pop up the dialog only when the set
        # of offending strings changes
        if errors == getattr(self, "_last_mathtext_errors", []):
            return
        self._last_mathtext_errors = list(errors)
        box = QMessageBox(QMessageBox.Warning, "Invalid math text", msg,
                          QMessageBox.Ok, self)
        box.setModal(False)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.show()

    def _export_figure(self):
        """Open the export dialog and remember the options used to save."""
        dlg = ExportDialog(
            self.fig,
            dpi=self.style_settings.get("dpi", 150),
            fmt=self._prefs.get("export_format", "png"),
            size=self._export_size,
            directory=self._export_dir,
            parent=self,
        )
        accepted = dlg.exec_() == QDialog.Accepted
        # rendering off screen moved the artists used for mouse hit-testing
        self.canvas.draw_idle()
        if not accepted:
            return
        # exporting is not a change to the session, even with another DPI
        if self.style_settings.get("dpi") in self._saved_dpis:
            self._saved_dpis.add(dlg.dpi.value())
        self.style_settings["dpi"] = dlg.dpi.value()
        self._export_size = dlg.get_size_settings()
        self._export_dir = dlg.directory()
        try:
            # start from the file: the color picker also writes to it
            prefs = load_prefs()
            for p in (prefs, self._prefs):
                p["export_format"] = dlg.format()
                p["export_size"] = dict(self._export_size)
            save_prefs(prefs)
        except OSError as e:
            print(f"Warning: could not save preferences: {e}", file=sys.stderr)
