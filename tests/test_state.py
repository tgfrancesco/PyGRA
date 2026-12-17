"""Tests for session save/load round-trips (pygra.state + MainWindow._apply_state)."""

import os

import numpy as np
import pytest

from pygra.dataset import DataSet
from pygra.state import save_state, load_state


def make_dataset(arr: np.ndarray, name: str = "d") -> DataSet:
    ds = DataSet.__new__(DataSet)
    ds.path = f"<{name}>"
    ds.name = name
    ds.raw = arr.tolist()
    ds.arr = arr.copy().astype(float)
    ds.skipped_rows = []
    return ds


class FakeDatasetWidget:
    def __init__(self, dataset, cfg, series_style, hist_style, hist2d_style):
        self.dataset = dataset
        self._cfg = cfg
        self._series_style = series_style
        self._hist_style = hist_style
        self._hist2d_style = hist2d_style

    def get_config(self):
        return dict(self._cfg)


def test_save_state_stores_every_style_dict(tmp_path):
    ds = make_dataset(np.arange(12.0).reshape(3, 4))
    dw = FakeDatasetWidget(
        ds,
        cfg={"hist_mode": True, "dy_low_col": 2, "dy_high_col": 3},
        series_style={"error_style": "Both", "band_alpha": 0.4, "zorder": 7,
                      "color": "#ff0000"},
        hist_style={"hist_nbins": 42, "color": "#00ff00"},
        hist2d_style={"colormap": "magma"},
    )
    path = tmp_path / "s.json"
    annotations = [{"text": "hi", "x": 0.1, "y": 0.2}]
    save_state(str(path), [dw], {}, {}, annotations)

    state = load_state(str(path))
    s = state["series"][0]
    assert s["config"]["dy_low_col"] == 2
    assert s["config"]["dy_high_col"] == 3
    assert s["series_style"]["zorder"] == 7
    assert s["series_style"]["error_style"] == "Both"
    assert s["series_style"]["band_alpha"] == 0.4
    assert s["series_style"]["color"] == "#ff0000"
    assert s["hist_style"]["color"] == "#00ff00"
    assert s["hist2d_style"]["colormap"] == "magma"
    assert state["annotations"] == annotations
    np.testing.assert_array_equal(s["data"], ds.arr)


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app


def _roundtrip(win, tmp_path):
    path = tmp_path / "session.json"
    save_state(str(path), win.dataset_widgets, win._get_axis_settings(),
               win.style_settings, win._annotations)
    win._load_state_from_path(str(path))
    return win.dataset_widgets


def test_mainwindow_roundtrip_restores_series_fields(qapp, tmp_path):
    from pygra.mainwindow import MainWindow

    win = MainWindow()
    ds = make_dataset(np.arange(30.0).reshape(5, 6))
    win.datasets.append(ds)
    dw = win._add_dataset_widget(ds)
    dw.set_mode("series")
    dw.dy_low_col.setValue(2)
    dw.dy_high_col.setValue(3)
    dw._series_style.update(error_style="Both", band_alpha=0.4, zorder=7)
    win._annotations = [{"text": "hi", "x": 0.1, "y": 0.2, "fontsize": 12,
                         "color": "#000000", "bold": False}]

    (restored,) = _roundtrip(win, tmp_path)
    assert restored.dy_low_col.value() == 2
    assert restored.dy_high_col.value() == 3
    assert restored._series_style["error_style"] == "Both"
    assert restored._series_style["band_alpha"] == 0.4
    assert restored._series_style["zorder"] == 7
    assert win._annotations[0]["text"] == "hi"


def test_mainwindow_roundtrip_keeps_inactive_mode_styles(qapp, tmp_path):
    from pygra.mainwindow import MainWindow

    win = MainWindow()
    ds = make_dataset(np.arange(30.0).reshape(5, 6))
    win.datasets.append(ds)
    dw = win._add_dataset_widget(ds)
    dw._series_style.update(zorder=9, color="#ff0000")
    dw._hist_style.update(hist_nbins=42, color="#00ff00")
    dw._hist2d_style.update(colormap="magma", bins_x=17)
    dw.xcol2.setValue(3)
    dw.ycol2.setValue(4)
    dw.hcol.setValue(5)
    dw.set_mode("hist2d")

    (restored,) = _roundtrip(win, tmp_path)
    assert restored._rb_hist2d.isChecked()
    assert restored.xcol2.value() == 3
    assert restored.ycol2.value() == 4
    assert restored.hcol.value() == 5
    assert restored._hist2d_style["colormap"] == "magma"
    assert restored._hist2d_style["bins_x"] == 17
    assert restored._series_style["zorder"] == 9
    assert restored._series_style["color"] == "#ff0000"
    assert restored._hist_style["hist_nbins"] == 42
    assert restored._hist_style["color"] == "#00ff00"


AXIS_COLORS = {"left_axis_auto_color": True, "left_axis_color": None,
               "right_axis_auto_color": False, "right_axis_color": "#123456"}


def test_axis_colors_roundtrip(qapp, tmp_path):
    from pygra.mainwindow import MainWindow

    win = MainWindow()
    win._set_axis_colors(AXIS_COLORS)
    path = tmp_path / "s.json"
    save_state(str(path), [], win._get_axis_settings(), win.style_settings)

    other = MainWindow()
    other._load_state_from_path(str(path))
    assert other._axis_colors == AXIS_COLORS


def test_old_session_gets_default_axis_colors(qapp, tmp_path):
    from pygra.constants import DEFAULT_AXIS_COLORS
    from pygra.mainwindow import MainWindow

    path = tmp_path / "old.json"
    path.write_text('{"version": "0.10.1", "series": [], '
                    '"axis_settings": {"xl": "time"}, "annotations": []}')
    settings = load_state(str(path))["axis_settings"]
    assert settings == {"xl": "time", **DEFAULT_AXIS_COLORS}

    win = MainWindow()
    win._set_axis_colors(AXIS_COLORS)
    win._load_state_from_path(str(path))
    assert win._axis_colors == DEFAULT_AXIS_COLORS


def test_axis_colors_from_appearance_undo_redo(qapp, monkeypatch):
    from pygra import widgets
    from pygra.constants import DEFAULT_AXIS_COLORS
    from pygra.mainwindow import MainWindow

    class AcceptedDialog(widgets.AppearanceDialog):
        def exec_(self):
            self.axis_auto["left"].setChecked(True)
            self._set_axis_color("right", "#123456")
            return 1

    monkeypatch.setattr(widgets, "AppearanceDialog", AcceptedDialog)
    win = MainWindow()
    ds = make_dataset(np.arange(30.0).reshape(5, 6))
    win.datasets.append(ds)
    win._add_dataset_widget(ds)._open_appearance()
    assert win._axis_colors == AXIS_COLORS
    win._undo()
    assert win._axis_colors == DEFAULT_AXIS_COLORS
    win._redo()
    assert win._axis_colors == AXIS_COLORS


def test_appearance_axis_color_picker(qapp, monkeypatch):
    from pygra import dialogs_style

    dlg = dialogs_style.AppearanceDialog({})
    monkeypatch.setattr(dialogs_style, "pick_color", lambda current, parent: current)
    dlg.axis_color_btn["left"].click()      # cancelled
    assert dlg.get_axis_colors()["left_axis_color"] is None
    monkeypatch.setattr(dialogs_style, "pick_color", lambda current, parent: "#000000")
    dlg.axis_color_btn["left"].click()
    assert dlg.get_axis_colors()["left_axis_color"] == "#000000"
    dlg.axis_reset_btn["left"].click()
    assert dlg.get_axis_colors()["left_axis_color"] is None


def test_right_axis_ticks_roundtrip(qapp, tmp_path):
    from pygra.mainwindow import MainWindow

    win = MainWindow()
    win.style_settings.update(major_y_right=2.5, minor_y_right=4)
    path = tmp_path / "s.json"
    save_state(str(path), [], win._get_axis_settings(), win.style_settings)

    other = MainWindow()
    other._load_state_from_path(str(path))
    assert other.style_settings["major_y_right"] == 2.5
    assert other.style_settings["minor_y_right"] == 4


def test_old_session_gets_default_right_axis_ticks(qapp, tmp_path):
    from pygra.mainwindow import MainWindow

    path = tmp_path / "old.json"
    path.write_text('{"version": "0.10.1", "series": [], "axis_settings": {}, '
                    '"style_settings": {"major_y": 3.0, "minor_y": 2}}')
    win = MainWindow()
    win.style_settings.update(major_y_right=2.5, minor_y_right=4)
    win._load_state_from_path(str(path))
    assert win.style_settings["major_y_right"] == 0     # auto
    assert win.style_settings["minor_y_right"] == 0     # off
    assert win.style_settings["major_y"] == 3.0
    assert win.style_settings["minor_y"] == 2


def test_style_dialog_right_axis_ticks_undo_redo(qapp, monkeypatch):
    from pygra import mainwindow

    enabled = []

    class AcceptedDialog(mainwindow.StyleDialog):
        def exec_(self):
            enabled.append((self.major_y_right.isEnabled(),
                            self.minor_y_right.isEnabled()))
            self.major_y_right.setValue(2.5)
            self.minor_y_right.setValue(4)
            return self.Accepted

    def ticks():
        return (win.style_settings["major_y_right"],
                win.style_settings["minor_y_right"])

    monkeypatch.setattr(mainwindow, "StyleDialog", AcceptedDialog)
    win = mainwindow.MainWindow()
    win.style_settings.update(major_y_right=0.0, minor_y_right=0)
    win._open_style()
    assert ticks() == (2.5, 4)
    win._undo()
    assert ticks() == (0, 0)
    win._redo()
    assert ticks() == (2.5, 4)

    win.right_yaxis.setChecked(True)
    win._open_style()
    assert enabled == [(False, False), (True, True)]


def test_right_axis_colors_hidden_when_axis_is_off(qapp, monkeypatch, tmp_path):
    from pygra import widgets
    from pygra.mainwindow import MainWindow

    seen = []

    class AcceptedDialog(widgets.AppearanceDialog):
        def exec_(self):
            seen.append({
                side: {not w.isHidden() for w in (self.axis_auto[side],
                                                  self.axis_color_btn[side],
                                                  self.axis_reset_btn[side])}
                for side in ("left", "right")})
            return 1

    monkeypatch.setattr(widgets, "AppearanceDialog", AcceptedDialog)
    win = MainWindow()
    ds = make_dataset(np.arange(30.0).reshape(5, 6))
    win.datasets.append(ds)
    dw = win._add_dataset_widget(ds)
    colors = {"left_axis_auto_color": False, "left_axis_color": None,
              "right_axis_auto_color": True, "right_axis_color": "#123456"}
    win._set_axis_colors(colors)

    # accept the dialog with the right axis on, off and on again
    for on in (True, False, True):
        win.right_yaxis.setChecked(on)
        dw._open_appearance()
        assert seen[-1] == {"left": {True}, "right": {on}}
        assert win._axis_colors == colors

    # saved in the session even when the axis is off
    win.right_yaxis.setChecked(False)
    path = tmp_path / "s.json"
    save_state(str(path), [], win._get_axis_settings(), win.style_settings)
    win._set_axis_colors({})
    win._load_state_from_path(str(path))
    assert not win.right_yaxis.isChecked()
    assert win._axis_colors == colors
