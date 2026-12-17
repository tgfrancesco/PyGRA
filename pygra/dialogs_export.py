"""
dialogs_export.py — figure export dialog with preview
"""

import os
from pathlib import Path

from PyQt5.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QVBoxLayout, QHBoxLayout,
    QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox, QFileDialog,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy,
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPixmap

from .constants import DEFAULT_EXPORT_SIZE
from .export import CM_PER_INCH, EXPORT_FORMATS, export_figure, render_preview

_FORMATS = list(EXPORT_FORMATS)
_FORMAT_ALIASES = {"jpeg": "jpg", "tiff": "tif"}
_UNITS = ["cm", "in", "px"]
_UNIT_LABELS = ["cm", "inch", "px"]
_MIN_INCHES, _MAX_INCHES = 0.5, 40.0
_PREVIEW_DELAY_MS = 300


class PreviewLabel(QLabel):
    """Label showing a pixmap scaled to fit, keeping its proportions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 200)
        # the pixmap must not drive the size of the dialog
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def set_image(self, pixmap: QPixmap):
        self._image = pixmap
        self._rescale()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self):
        if self._image is None or self._image.isNull():
            return
        ratio = self.devicePixelRatioF()
        scaled = self._image.scaled(self.size() * ratio, Qt.KeepAspectRatio,
                                    Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.setPixmap(scaled)


class ExportDialog(QDialog):
    """
    Export the figure to a file, at the window size or at a custom size.

    The file is written when *Save* is clicked; the dialog stays open if
    that fails.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        The figure to export; it is left unchanged.
    dpi : int
        Initial save DPI.
    fmt : str, optional
        Initial format, one of :data:`export.EXPORT_FORMATS`.
    size : dict, optional
        Initial size options (see :data:`constants.DEFAULT_EXPORT_SIZE`).
    directory : str, optional
        Initial folder.  Defaults to the current one, or to the home folder
        when that is not writable.
    parent : QWidget, optional
        Parent widget.
    """

    def __init__(self, fig, dpi: int, fmt: str = "png",
                 size: "dict | None" = None, directory: "str | None" = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export figure")
        self._fig = fig
        self._confirmed_path = None     # overwrite already accepted in Browse
        self._updating = False          # True while fields are set by code
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._update_preview)

        if fmt not in EXPORT_FORMATS:
            fmt = "png"
        if directory is None:
            cwd = os.getcwd()
            directory = cwd if os.access(cwd, os.W_OK) else str(Path.home())
        self._build(dpi, fmt, {**DEFAULT_EXPORT_SIZE, **(size or {})}, directory)
        self.resize(560, 640)
        self._timer.start(0)

    def _build(self, dpi, fmt, size, directory):
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        # file
        self.path_edit = QLineEdit(os.path.join(directory, f"plot.{fmt}"))
        browse_btn = QPushButton("Browse...")
        browse_btn.setAutoDefault(False)
        browse_btn.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, stretch=1)
        row.addWidget(browse_btn)
        form.addRow("File:", row)

        self.fmt_combo = QComboBox()
        for ext, name in EXPORT_FORMATS.items():
            self.fmt_combo.addItem(f"{name} (.{ext})", ext)
        self.fmt_combo.setCurrentIndex(_FORMATS.index(fmt))
        form.addRow("Format:", self.fmt_combo)

        self.dpi = QSpinBox(); self.dpi.setRange(72, 600); self.dpi.setValue(dpi)
        form.addRow("Save DPI:", self.dpi)
        self._last_dpi = self.dpi.value()

        # size
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Same as window", "window")
        self.mode_combo.addItem("Custom", "custom")
        self.mode_combo.setCurrentIndex(1 if size["mode"] == "custom" else 0)
        form.addRow("Export size:", self.mode_combo)

        self.width_spin, self.height_spin = QDoubleSpinBox(), QDoubleSpinBox()
        self.unit_combo = QComboBox()
        self.unit_combo.addItems(_UNIT_LABELS)
        unit = size["unit"] if size["unit"] in _UNITS else "cm"
        self.unit_combo.setCurrentIndex(_UNITS.index(unit))
        row = QHBoxLayout()
        row.addWidget(self.width_spin, stretch=1)
        row.addWidget(QLabel("×"))
        row.addWidget(self.height_spin, stretch=1)
        row.addWidget(self.unit_combo)
        form.addRow("Width × height:", row)
        self.lock_aspect = QCheckBox("Lock aspect ratio")
        self.lock_aspect.setChecked(bool(size["lock_aspect"]))
        form.addRow("", self.lock_aspect)
        layout.addLayout(form)

        # the size is kept in inches; the fields show it in the chosen unit
        if size["width"] and size["height"]:
            self._inches = [size["width"] / self._per_inch(),
                            size["height"] / self._per_inch()]
        else:
            self._inches = [float(v) for v in self._fig.get_size_inches()]
        self._ratio = self._inches[0] / self._inches[1]
        self._show_size()

        # preview
        self.preview = PreviewLabel()
        layout.addWidget(self.preview, stretch=1)
        self.info_label = QLabel()
        self.info_label.setAlignment(Qt.AlignCenter)
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        self.path_edit.editingFinished.connect(self._on_path_edited)
        self.fmt_combo.currentIndexChanged.connect(self._on_format_changed)
        self.dpi.valueChanged.connect(self._on_dpi_changed)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.width_spin.valueChanged.connect(lambda _: self._on_size_edited(0))
        self.height_spin.valueChanged.connect(lambda _: self._on_size_edited(1))
        self.unit_combo.currentIndexChanged.connect(self._on_unit_changed)
        self.lock_aspect.toggled.connect(self._on_lock_toggled)
        self._on_mode_changed()

    # ------------------------------------------------------------------
    # Size
    # ------------------------------------------------------------------

    def _unit(self) -> str:
        return _UNITS[self.unit_combo.currentIndex()]

    def _per_inch(self) -> float:
        """How many of the chosen unit make one inch."""
        return {"cm": CM_PER_INCH, "in": 1.0, "px": self.dpi.value()}[self._unit()]

    def _show_size(self):
        """Show the size in the chosen unit."""
        factor = self._per_inch()
        self._updating = True
        for spin, inches in zip((self.width_spin, self.height_spin), self._inches):
            spin.setDecimals(0 if self._unit() == "px" else 2)
            spin.setSingleStep(10 if self._unit() == "px" else 0.5)
            spin.setRange(_MIN_INCHES * factor, _MAX_INCHES * factor)
            spin.setValue(inches * factor)
        self._updating = False

    def _on_size_edited(self, index: int):
        if self._updating:
            return
        spins = (self.width_spin, self.height_spin)
        self._inches[index] = spins[index].value() / self._per_inch()
        if self.lock_aspect.isChecked():
            other = 1 - index
            value = (self._inches[0] / self._ratio if index == 0
                     else self._inches[1] * self._ratio)
            self._inches[other] = min(max(value, _MIN_INCHES), _MAX_INCHES)
            self._updating = True
            spins[other].setValue(self._inches[other] * self._per_inch())
            self._updating = False
        self._schedule_preview()

    def _on_unit_changed(self):
        self._show_size()
        self._schedule_preview()

    def _on_dpi_changed(self):
        if self._unit() == "px":
            # the pixels typed by the user stay the same
            scale = self._last_dpi / self.dpi.value()
            self._inches = [min(max(v * scale, _MIN_INCHES), _MAX_INCHES)
                            for v in self._inches]
            self._show_size()
        self._last_dpi = self.dpi.value()
        self._schedule_preview()

    def _on_lock_toggled(self, checked: bool):
        if checked:
            self._ratio = self._inches[0] / self._inches[1]

    def _on_mode_changed(self):
        custom = self.mode_combo.currentData() == "custom"
        for w in (self.width_spin, self.height_spin, self.unit_combo,
                  self.lock_aspect):
            w.setEnabled(custom)
        self._schedule_preview()

    def size_inches(self) -> "tuple | None":
        """Return the custom ``(width, height)`` in inches, or ``None``."""
        if self.mode_combo.currentData() != "custom":
            return None
        return tuple(self._inches)

    def get_size_settings(self) -> dict:
        """
        Return the size options chosen by the user.

        Returns
        -------
        dict
            Same keys as :data:`constants.DEFAULT_EXPORT_SIZE`.
        """
        return {
            "mode":        self.mode_combo.currentData(),
            "width":       self.width_spin.value(),
            "height":      self.height_spin.value(),
            "unit":        self._unit(),
            "lock_aspect": self.lock_aspect.isChecked(),
        }

    # ------------------------------------------------------------------
    # File
    # ------------------------------------------------------------------

    def format(self) -> str:
        """Return the chosen format, e.g. ``"png"``."""
        return self.fmt_combo.currentData()

    def directory(self) -> str:
        """Return the folder of the chosen file."""
        return os.path.dirname(os.path.abspath(self._path()))

    def _path(self) -> str:
        return os.path.expanduser(self.path_edit.text().strip())

    def _on_path_edited(self):
        """Follow a known extension typed in the path, or add the missing one."""
        path = self.path_edit.text().strip()
        if not path:
            return
        ext = os.path.splitext(path)[1][1:].lower()
        ext = _FORMAT_ALIASES.get(ext, ext)
        if ext in EXPORT_FORMATS:
            if ext != self.format():
                self._updating = True
                self.fmt_combo.setCurrentIndex(_FORMATS.index(ext))
                self._updating = False
        else:
            self.path_edit.setText(f"{path}.{self.format()}")

    def _on_format_changed(self):
        if not self._updating:
            path = self.path_edit.text().strip()
            root, ext = os.path.splitext(path)
            ext = ext[1:].lower()
            if _FORMAT_ALIASES.get(ext, ext) not in EXPORT_FORMATS:
                root = path
            if root:
                self.path_edit.setText(f"{root}.{self.format()}")
        self._schedule_preview()

    def _browse(self):
        filters = [f"{name} (*.{ext})" for ext, name in EXPORT_FORMATS.items()]
        path, _ = QFileDialog.getSaveFileName(
            self, "Export figure", self._path(), ";;".join(filters),
            filters[_FORMATS.index(self.format())])
        if path:
            self.path_edit.setText(path)
            self._on_path_edited()
            # the file dialog has already asked about overwriting this path
            if self.path_edit.text() == path:
                self._confirmed_path = path

    # ------------------------------------------------------------------
    # Preview and save
    # ------------------------------------------------------------------

    def _schedule_preview(self):
        self._timer.start(_PREVIEW_DELAY_MS)

    def _update_preview(self):
        dpi, size = self.dpi.value(), self.size_inches()
        try:
            png, (w, h) = render_preview(self._fig, dpi, size)
        except Exception as e:
            self.info_label.setText(f"Preview not available: {e}")
            return
        pixmap = QPixmap()
        pixmap.loadFromData(png, "PNG")
        self.preview.set_image(pixmap)
        text = (f"{w} x {h} px at {dpi} dpi "
                f"({w / dpi * CM_PER_INCH:.1f} x {h / dpi * CM_PER_INCH:.1f} cm)")
        if size is not None and (abs(w - size[0] * dpi) > 1
                                 or abs(h - size[1] * dpi) > 1):
            text += "\nThe requested size is too small for the text: the image is larger"
        self.info_label.setText(text)

    def _save(self):
        self._on_path_edited()
        path = self._path()
        if not path:
            QMessageBox.warning(self, "Export figure", "Choose a file name.")
            return
        if os.path.exists(path) and path != self._confirmed_path:
            reply = QMessageBox.question(
                self, "Export figure",
                f"{path}\nalready exists. Do you want to replace it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                return
        try:
            export_figure(self._fig, path, self.format(), self.dpi.value(),
                          self.size_inches())
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not save {path}:\n{e}")
            return
        self.accept()

    def done(self, result):
        self._timer.stop()
        super().done(result)
