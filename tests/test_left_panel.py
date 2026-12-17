"""Tests for the left panel splitter (offscreen)."""

import json
import os

import numpy as np
import pytest

from pygra.dataset import DataSet


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app


@pytest.fixture
def make_window(qapp, tmp_path, monkeypatch):
    """Factory of shown windows whose preferences live in tmp_path."""
    from pygra import preferences
    from pygra.mainwindow import MainWindow

    monkeypatch.setattr(preferences, "PREFS_PATH", tmp_path / "preferences.json")
    windows = []

    def make():
        win = MainWindow()
        windows.append(win)
        win.show()
        settle(qapp)
        return win

    yield make
    for win in windows:
        win.close()


def settle(app):
    """Let nested layouts propagate their size hints (takes several passes)."""
    for _ in range(10):
        app.processEvents()


def add_series(win, name="d"):
    ds = DataSet.__new__(DataSet)
    ds.path = f"<{name}>"
    ds.name = name
    ds.arr = np.arange(30.0).reshape(5, 6)
    ds.raw = ds.arr.tolist()
    ds.skipped_rows = []
    win.datasets.append(ds)
    return win._add_dataset_widget(ds)


def test_splitter_has_two_scrollable_sections(make_window):
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QScrollArea

    win = make_window()
    sp = win._left_splitter
    assert sp.orientation() == Qt.Vertical
    assert sp.count() == 2
    assert not sp.childrenCollapsible()
    for i in range(2):
        area = sp.widget(i)
        assert isinstance(area, QScrollArea)
        assert area.widgetResizable()
        assert area.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
        assert area.minimumHeight() > 0
    assert sp.widget(0).isAncestorOf(win.datasets_tab)
    assert sp.widget(0).isAncestorOf(win._fit_scroll)
    assert sp.widget(1).isAncestorOf(win.right_yaxis)


def test_right_yaxis_toggle_keeps_splitter_position(make_window, qapp):
    win = make_window()
    add_series(win)
    win._left_splitter.setSizes([400, 200])
    settle(qapp)
    before = win._left_splitter.sizes()
    for checked in (True, False):
        win.right_yaxis.setChecked(checked)
        settle(qapp)
        assert win._left_splitter.sizes() == before


@pytest.fixture
def scaled_font(qapp, request):
    """Application font enlarged by the given factor, restored afterwards."""
    original = qapp.font()
    font = qapp.font()
    font.setPointSizeF(original.pointSizeF() * request.param)
    qapp.setFont(font)
    yield request.param
    qapp.setFont(original)


def assert_not_cut(win):
    for i in range(2):
        area = win._left_splitter.widget(i)
        needed = area.widget().minimumSizeHint().width()
        assert needed <= area.viewport().width()
        assert area.widget().width() <= area.viewport().width()


# wide fonts stand in for platforms whose widgets are wider (e.g. Windows)
@pytest.mark.parametrize("scaled_font", [1, 2, 3], indirect=True)
def test_panel_width_follows_content(scaled_font, make_window, qapp):
    win = make_window()
    panel = win._splitter.widget(0)
    win._splitter.setSizes([1, 2000])   # as narrow as allowed
    settle(qapp)
    assert_not_cut(win)
    # from here on the panel must widen by itself
    widget = add_series(win)
    settle(qapp)
    assert_not_cut(win)
    for mode in ("histogram", "hist2d", "series"):
        widget.set_mode(mode)
        settle(qapp)
        assert_not_cut(win)
    win.right_yaxis.setChecked(True)
    settle(qapp)
    assert_not_cut(win)
    assert panel.maximumWidth() == max(500, panel.minimumSizeHint().width())


def test_sections_are_never_cut_horizontally(make_window, qapp):
    win = make_window()
    add_series(win, "a_very_long_file_name_" * 10 + ".dat")
    win.right_yaxis.setChecked(True)
    win._splitter.setSizes([1, 2000])   # as narrow as allowed
    settle(qapp)
    for i in range(2):
        area = win._left_splitter.widget(i)
        assert area.widget().width() <= area.viewport().width()


def test_splitter_position_saved_in_preferences(make_window, qapp, tmp_path):
    win = make_window()
    default = win._left_splitter.sizes()
    win._left_splitter.setSizes([200, sum(default) - 200])
    settle(qapp)
    moved = win._left_splitter.sizes()
    assert moved != default
    win.close()

    prefs = json.loads((tmp_path / "preferences.json").read_text())
    assert isinstance(prefs["left_splitter"], str) and prefs["left_splitter"]
    win2 = make_window()
    assert win2._left_splitter.sizes() == moved
    assert not win2._left_splitter.childrenCollapsible()


def test_invalid_saved_state_is_ignored(make_window, tmp_path):
    (tmp_path / "preferences.json").write_text('{"left_splitter": "garbage"}')
    win = make_window()
    assert all(s > 0 for s in win._left_splitter.sizes())
