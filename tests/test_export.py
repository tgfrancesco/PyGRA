"""Tests for figure export: pygra.export and the export dialog (offscreen)."""

import importlib
import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import numpy as np
import pytest
from matplotlib.backend_bases import get_registered_canvas_class
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from pygra.constants import DEFAULT_EXPORT_SIZE, DEFAULT_STYLE_SETTINGS
from pygra.export import EXPORT_FORMATS, export_figure, render_preview
from pygra.plot_engine import render_plot
from pygra.state import load_state, save_state

CM = 1 / 2.54


def make_figure(legend_pos=None, annotations=()):
    fig = Figure(figsize=(8.6, 7.0), tight_layout=True)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.plot([0, 1, 2], [0, 1, 4], label="curve")
    render_plot(fig, ax, [], [], list(annotations),
                dict(DEFAULT_STYLE_SETTINGS), {"xl": "x", "yl": "y"},
                legend_pos, [])
    if legend_pos is not None:
        leg = ax.legend()
        leg.set_bbox_to_anchor(legend_pos, transform=ax.transAxes)
        leg._loc = 6
    fig.canvas.draw()
    return fig


def figure_state(fig):
    sp = fig.subplotpars
    return (fig.canvas, fig.dpi, tuple(fig.get_size_inches()),
            fig.get_layout_engine(), sp.left, sp.right, sp.bottom, sp.top)


def image(data):
    return Image.open(BytesIO(data) if isinstance(data, bytes) else data)


def content_margins(img):
    """Blank pixels on each side of *img*."""
    ink = np.asarray(img.convert("L")) < 250
    return [int(np.argmax(v)) for v in (ink.any(0), ink.any(0)[::-1],
                                        ink.any(1), ink.any(1)[::-1])]


@pytest.mark.parametrize("fmt", EXPORT_FORMATS)
class TestEveryFormat:
    """Runs on the constant used by the dialog, so new formats are covered."""

    @staticmethod
    def backend(fmt):
        """Module that savefig() imports by name for this format."""
        return get_registered_canvas_class(fmt).__module__

    def test_backend_and_file(self, fmt, tmp_path):
        assert hasattr(importlib.import_module(self.backend(fmt)), "FigureCanvas")
        path = tmp_path / f"figure.{fmt}"
        export_figure(make_figure(), str(path), fmt, dpi=50)
        assert path.stat().st_size > 0

    def test_backend_is_in_the_bundles(self, fmt):
        root = Path(__file__).parent.parent
        spec = (root / "PyGRA.spec").read_text(encoding="utf-8")
        assert f"'{self.backend(fmt)}'" in spec
        workflow = (root / ".github/workflows/build.yml").read_text(encoding="utf-8")
        builds = workflow.count("pyinstaller --windowed")
        assert builds == 3
        assert workflow.count(f"--hidden-import {self.backend(fmt)} ") == builds


class TestSelftestOption:
    def test_all_formats_written(self, tmp_path):
        out = tmp_path / "new" / "folder"
        run = subprocess.run(
            [sys.executable, str(Path(__file__).parent.parent / "pygra.py"),
             "--selftest-export", str(out)],
            capture_output=True, text=True, timeout=120, check=False,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        assert run.returncode == 0, run.stdout + run.stderr
        for fmt in EXPORT_FORMATS:
            assert (out / f"selftest.{fmt}").stat().st_size > 0
        assert "FAILED" not in (out / "selftest.log").read_text()

    def test_failing_format_is_reported(self, tmp_path, monkeypatch, capsys):
        from pygra import export
        from pygra.main import _selftest_export

        def broken(fig, path, fmt, dpi):
            if fmt == "svg":
                raise ModuleNotFoundError("No module named 'backend_svg'")
            Path(path).write_text("" if fmt == "pdf" else "x")

        monkeypatch.setattr(export, "export_figure", broken)
        assert _selftest_export(str(tmp_path)) == 1
        failed = [line.split()[1] for line in capsys.readouterr().out.splitlines()
                  if line.startswith("FAILED")]
        assert failed == ["pdf", "svg"]

    def test_not_in_help(self):
        from pygra.main import HELP_TEXT
        assert "selftest" not in HELP_TEXT


class TestExportFigure:
    def test_preview_proportions_and_figure_unchanged(self):
        fig = make_figure()
        before, pixels = figure_state(fig), bytes(fig.canvas.buffer_rgba())
        png, size = render_preview(fig, 300, (10 * CM, 6 * CM))
        w, h = image(png).size
        assert w / h == pytest.approx(10 / 6, rel=0.01)
        assert size == (1181, 709)
        assert figure_state(fig) == before
        # the canvas on screen was neither redrawn nor resized
        assert bytes(fig.canvas.buffer_rgba()) == pixels

    def test_custom_size_in_pixels(self, tmp_path):
        fig = make_figure()
        before = figure_state(fig)
        path = tmp_path / "a.png"
        export_figure(fig, str(path), "png", 300, (10 * CM, 6 * CM))
        assert image(path).size == (1181, 709)
        assert figure_state(fig) == before

    def test_pdf_size(self, tmp_path):
        import re
        path = tmp_path / "a.pdf"
        export_figure(make_figure(), str(path), "pdf", 300, (10 * CM, 6 * CM))
        box = re.search(rb"/MediaBox \[([^\]]*)\]", path.read_bytes()).group(1)
        _, _, w, h = map(float, box.split())
        assert (w, h) == pytest.approx((10 * CM * 72, 6 * CM * 72), abs=0.1)

    def test_same_as_window_is_identical_to_plain_savefig(self):
        new, old = BytesIO(), BytesIO()
        fig = make_figure()
        png, size = render_preview(fig, 150)
        export_figure(fig, new, "png", 150)
        fig.savefig(old, dpi=150, bbox_inches="tight")
        assert new.getvalue() == old.getvalue()
        assert size == image(new).size

    def test_artists_outside_the_axes_are_not_cut(self):
        fig = make_figure(legend_pos=(1.2, 0.5), annotations=[
            {"x": -0.2, "y": 1.1, "text": "outside"}])
        ax = fig.axes[0]
        out = BytesIO()
        export_figure(fig, out, "png", 300, (12 * CM, 9 * CM))
        img = image(out)
        assert img.size == (1417, 1063)
        assert min(content_margins(img)) > 0
        # still anchored at the same place relative to the axes
        anchor = ax.get_legend().get_bbox_to_anchor().p0
        assert ax.transAxes.inverted().transform(anchor) == pytest.approx((1.2, 0.5))
        assert ax.texts[0].get_position() == (-0.2, 1.1)

    def test_too_small_size_is_not_cut(self):
        out = BytesIO()
        fig = make_figure()
        export_figure(fig, out, "png", 300, (1.3 * CM, 1.3 * CM))
        assert min(content_margins(image(out))) > 0
        assert render_preview(fig, 300, (1.3 * CM, 1.3 * CM))[1] == image(out).size


# ---------------------------------------------------------------------------
# dialog
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def make_dialog(qapp, tmp_path):
    from pygra.dialogs_export import ExportDialog

    def make(size=None, dpi=300, **kwargs):
        return ExportDialog(make_figure(), dpi, size=size,
                            directory=str(tmp_path), **kwargs)
    return make


CUSTOM = {"mode": "custom", "width": 10.0, "height": 6.0, "unit": "cm",
          "lock_aspect": True}


class TestExportDialog:
    def test_defaults_to_window_size_and_ratio(self, make_dialog):
        dlg = make_dialog()
        assert dlg.size_inches() is None
        assert not dlg.width_spin.isEnabled()
        dlg.mode_combo.setCurrentIndex(1)
        assert dlg.width_spin.isEnabled()
        assert dlg.size_inches() == pytest.approx((8.6, 7.0))
        dlg.width_spin.setValue(10.0)
        assert dlg.height_spin.value() == pytest.approx(10 * 7 / 8.6, abs=0.01)

    def test_units_lock_and_dpi(self, make_dialog):
        dlg = make_dialog(CUSTOM)
        dlg.unit_combo.setCurrentIndex(2)       # px
        assert (dlg.width_spin.value(), dlg.height_spin.value()) == (1181, 709)
        dlg.dpi.setValue(150)                   # pixels stay, inches double
        assert (dlg.width_spin.value(), dlg.height_spin.value()) == (1181, 709)
        assert dlg.size_inches() == pytest.approx((20 * CM, 12 * CM))
        dlg.unit_combo.setCurrentIndex(0)
        dlg.height_spin.setValue(6.0)
        assert dlg.width_spin.value() == pytest.approx(10.0)
        dlg.lock_aspect.setChecked(False)
        dlg.width_spin.setValue(15.0)
        assert dlg.height_spin.value() == pytest.approx(6.0)

    def test_preview_is_debounced(self, make_dialog, monkeypatch):
        dlg = make_dialog(CUSTOM)
        dlg._update_preview()
        assert dlg.info_label.text() == "1181 x 709 px at 300 dpi (10.0 x 6.0 cm)"
        assert not dlg.preview.pixmap().isNull()
        for change in (lambda: dlg.width_spin.setValue(12.0),
                       lambda: dlg.unit_combo.setCurrentIndex(1),
                       lambda: dlg.fmt_combo.setCurrentIndex(1),
                       lambda: dlg.mode_combo.setCurrentIndex(0)):
            dlg._timer.stop()
            change()
            assert dlg._timer.isActive() and dlg._timer.interval() == 300

    def test_format_follows_path_and_back(self, make_dialog):
        dlg = make_dialog()
        dlg.fmt_combo.setCurrentIndex(1)
        assert dlg.path_edit.text().endswith("plot.pdf")
        dlg.path_edit.setText("fig.v2.JPEG"); dlg._on_path_edited()
        assert (dlg.format(), dlg.path_edit.text()) == ("jpg", "fig.v2.JPEG")
        dlg.path_edit.setText("fig.v2"); dlg._on_path_edited()
        assert dlg.path_edit.text() == "fig.v2.jpg"

    def test_existing_file_needs_confirmation(self, make_dialog, tmp_path, monkeypatch):
        from pygra import dialogs_export
        (tmp_path / "plot.png").write_text("keep")
        answers = [dialogs_export.QMessageBox.No, dialogs_export.QMessageBox.Yes]
        monkeypatch.setattr(dialogs_export.QMessageBox, "question",
                            lambda *a: answers.pop(0))
        dlg = make_dialog()
        dlg._save()
        assert (tmp_path / "plot.png").read_text() == "keep"
        dlg._save()
        assert image(tmp_path / "plot.png").format == "PNG"
        assert dlg.result() == dlg.Accepted

    def test_error_keeps_dialog_open(self, make_dialog, tmp_path, monkeypatch):
        from pygra import dialogs_export
        errors = []
        monkeypatch.setattr(dialogs_export.QMessageBox, "critical",
                            lambda *a: errors.append(a))
        dlg = make_dialog()
        dlg.path_edit.setText(str(tmp_path / "missing" / "a.png"))
        dlg._save()
        assert errors and dlg.result() != dlg.Accepted


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from pygra import preferences
    from pygra.mainwindow import MainWindow
    monkeypatch.setattr(preferences, "PREFS_PATH", tmp_path / "preferences.json")
    return MainWindow()


def test_export_from_main_window(window, tmp_path, monkeypatch):
    from pygra import mainwindow

    class AutoDialog(mainwindow.ExportDialog):
        def exec_(self):
            self.mode_combo.setCurrentIndex(1)
            self.lock_aspect.setChecked(False)
            self.width_spin.setValue(10.0)
            self.height_spin.setValue(6.0)
            self.dpi.setValue(300)
            self.path_edit.setText(str(tmp_path / "out.tif"))
            self._save()
            return self.result()

    monkeypatch.setattr(mainwindow, "ExportDialog", AutoDialog)
    window._plot()
    size = tuple(window.fig.get_size_inches())
    window._export_figure()

    expected = {**CUSTOM, "lock_aspect": False}
    assert image(tmp_path / "out.tif").size == (1181, 709)
    assert tuple(window.fig.get_size_inches()) == size
    assert window.fig.canvas is window.canvas
    assert window.style_settings["dpi"] == 300
    assert window._export_size == expected
    assert not window._history.can_undo()
    prefs = json.loads((tmp_path / "preferences.json").read_text())
    assert (prefs["export_format"], prefs["export_size"]) == ("tif", expected)
    assert type(window)()._export_size == expected


def test_export_size_in_sessions(window, tmp_path):
    path = tmp_path / "s.json"
    save_state(str(path), [], {}, {}, export_size=CUSTOM)
    window._load_state_from_path(str(path))
    assert window._export_size == CUSTOM

    path.write_text('{"version": "0.10.1", "series": []}')      # old file
    assert load_state(str(path))["export_size"] == DEFAULT_EXPORT_SIZE
    window._load_state_from_path(str(path))
    assert window._export_size == DEFAULT_EXPORT_SIZE
