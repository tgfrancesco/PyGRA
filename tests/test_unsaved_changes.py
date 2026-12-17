"""Tests for the unsaved-changes warning and File → Open files (offscreen)."""

import json
from pathlib import Path

import numpy as np
import pytest

from test_left_panel import make_window, qapp, settle  # noqa: F401


@pytest.fixture
def data_file(tmp_path):
    path = tmp_path / "data.dat"
    np.savetxt(path, np.arange(12.0).reshape(4, 3) / 7)
    return str(path)


@pytest.fixture
def dialogs(monkeypatch, tmp_path):
    """Scripted dialogs: set .answer / .save_path, read .asked."""
    from PyQt5.QtWidgets import QFileDialog, QMessageBox

    from pygra.mainwindow import MainWindow

    class Script:
        answer = QMessageBox.Cancel
        save_path = str(tmp_path / "session.json")
        open_paths = []
        asked = 0
        errors = 0

    def ask(win):
        Script.asked += 1
        return Script.answer

    def critical(*args):
        Script.errors += 1

    monkeypatch.setattr(MainWindow, "_show_save_prompt", ask)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "critical", critical)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (Script.save_path, ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                        lambda *a, **k: (Script.open_paths, ""))
    return Script


@pytest.fixture
def win(make_window, dialogs):  # noqa: F811
    w = make_window()
    w.confirm_close = True      # off by default offscreen
    yield w
    w.confirm_close = False     # let make_window close it


@pytest.fixture
def saved(win, dialogs, data_file):
    """Window with one series, just saved."""
    win._load_file(data_file)
    assert win._save_state()
    return win


def edit_label(win, text="time"):
    win.xl.setText(text)
    win._on_plot_requested()


def starred(win):
    """
    Whether the title has the asterisk.

    Refreshes it now instead of waiting for the debounce timer, which may
    be late on a slow machine; test_title_is_refreshed_by_the_timer covers
    the timer.
    """
    win._update_modified()
    return win.windowTitle().startswith("*")


def wait_until(condition, timeout_ms=10_000):
    """Process events until *condition* holds; return whether it did."""
    from PyQt5.QtCore import QElapsedTimer
    from PyQt5.QtTest import QTest
    clock = QElapsedTimer()
    clock.start()
    while not condition() and clock.elapsed() < timeout_ms:
        QTest.qWait(20)
    return condition()


def test_title_is_refreshed_by_the_timer(saved, data_file):
    """Every kind of change schedules the refresh, and the refresh arrives."""
    timer = saved._modified_timer
    assert timer.isSingleShot() and timer.interval() == 300
    for change in (lambda: edit_label(saved),
                   saved._undo,
                   saved._redo,
                   lambda: saved._load_file(data_file),
                   saved.dataset_widgets[0]._duplicate,
                   saved._push_history):
        timer.stop()
        change()
        assert timer.isActive()
    assert not saved.windowTitle().startswith("*")      # not refreshed yet
    assert wait_until(lambda: saved.windowTitle().startswith("*"))
    saved.xl.setText("")                # back to what was saved...
    for _ in range(2):                  # ...without the two added series
        saved._close_tab(1)
    saved._plot()
    assert wait_until(lambda: not saved.windowTitle().startswith("*"))


def test_no_prompt_without_data(win, dialogs):
    edit_label(win)
    assert not starred(win)
    assert win.close()
    assert dialogs.asked == 0


def test_no_prompt_offscreen_by_default(make_window, dialogs, data_file):  # noqa: F811
    w = make_window()
    w._load_file(data_file)
    edit_label(w)
    assert w._is_modified()
    assert w.close()
    assert dialogs.asked == 0


def test_opening_files_is_not_a_change(win, dialogs, data_file):
    dialogs.open_paths = [data_file, data_file]
    win._load_files()                                   # menu and button
    assert not starred(win)
    win._load_file(data_file, xcol=1, ycol=2)           # command line
    assert not starred(win)
    win.dataset_widgets[0]._duplicate()                 # "Add another plot"
    assert len(win.dataset_widgets) == 4
    assert not starred(win)
    win._undo()
    assert not starred(win)
    win._undo()
    win._redo()
    assert not starred(win)
    assert win.close()
    assert dialogs.asked == 0


def test_file_opened_then_changed(win, dialogs, data_file):
    win._load_file(data_file)
    edit_label(win)
    assert starred(win)
    assert not win.close()
    assert dialogs.asked == 1


@pytest.mark.parametrize("how", ["file", "duplicate"])
def test_loading_more_data_keeps_earlier_changes(win, dialogs, data_file, how):
    win._load_file(data_file)
    edit_label(win)
    if how == "file":
        win._load_file(data_file)
    else:
        win.dataset_widgets[0]._duplicate()
    assert starred(win)
    assert not win.close()
    assert dialogs.asked == 1


def test_files_added_to_a_loaded_session(dialogs, data_file, saved, make_window):  # noqa: F811
    other = make_window()
    other._load_state_from_path(dialogs.save_path)
    other._load_file(data_file)
    assert not starred(other)


def test_quit_goes_through_the_prompt(saved, dialogs):
    from PyQt5.QtGui import QKeySequence
    from PyQt5.QtWidgets import QAction, QMessageBox
    menu = next(a.menu() for a in saved.menuBar().actions() if a.text() == "File")
    act = next(a for a in menu.actions() if a.text() == "Quit")
    assert act.shortcut() == QKeySequence("Ctrl+Q")
    assert act.menuRole() == QAction.QuitRole
    edit_label(saved)
    act.trigger()
    assert dialogs.asked == 1 and saved.isVisible()
    dialogs.answer = QMessageBox.Discard
    act.trigger()
    assert dialogs.asked == 2 and not saved.isVisible()


def test_cancel_keeps_window_open(saved, dialogs):
    edit_label(saved)
    assert starred(saved)
    assert not saved.close()
    assert dialogs.asked == 1
    assert saved.isVisible()


def test_discard_closes(saved, dialogs):
    from PyQt5.QtWidgets import QMessageBox
    edit_label(saved)
    dialogs.answer = QMessageBox.Discard
    before = Path(dialogs.save_path).read_text()
    assert saved.close()
    assert dialogs.asked == 1 and not saved.isVisible()
    assert Path(dialogs.save_path).read_text() == before


def test_save_closes(saved, dialogs):
    from PyQt5.QtWidgets import QMessageBox
    edit_label(saved)
    dialogs.answer = QMessageBox.Save
    assert saved.close()
    with open(dialogs.save_path) as f:
        assert json.load(f)["axis_settings"]["xl"] == "time"


@pytest.mark.parametrize("path, errors", [("", 0), ("/no/such/dir/s.json", 1)])
def test_save_cancelled_or_failed_keeps_window_open(saved, dialogs, path, errors):
    from PyQt5.QtWidgets import QMessageBox
    edit_label(saved)
    dialogs.answer = QMessageBox.Save
    dialogs.save_path = path
    assert not saved.close()
    assert saved.isVisible() and starred(saved)
    assert dialogs.errors == errors


def test_no_prompt_after_saving(saved, dialogs):
    edit_label(saved)
    assert starred(saved)
    assert saved._save_state()
    assert not saved.windowTitle().startswith("*")
    assert saved.close()
    assert dialogs.asked == 0


def test_no_prompt_after_undo(saved, dialogs):
    edit_label(saved)
    assert starred(saved)
    saved._undo()
    assert not starred(saved)
    saved._redo()
    assert starred(saved)
    saved._undo()
    assert saved.close()
    assert dialogs.asked == 0


def test_data_edit_and_undo(saved):
    ds = saved.datasets[0]
    saved._push_history()
    ds.arr = ds.arr * 2
    assert saved._is_modified()
    saved._undo()
    assert not saved._is_modified()


def test_edit_not_plotted_yet_is_seen_on_close(saved, dialogs):
    saved.xl.setText("typed, Plot not pressed")
    assert not saved.close()
    assert dialogs.asked == 1


@pytest.mark.parametrize("mode", ["series", "histogram", "hist2d"])
def test_no_prompt_after_loading_session(saved, dialogs, make_window, mode):  # noqa: F811
    saved.dataset_widgets[0].set_mode(mode)
    assert saved._save_state()
    other = make_window()
    other.confirm_close = True
    other._load_state_from_path(dialogs.save_path)
    assert not starred(other)
    other._plot()
    assert not starred(other)
    assert other.close()
    assert dialogs.asked == 0


def test_changes_outside_the_session_do_not_count(saved, qapp):  # noqa: F811
    from pygra.mainwindow import FitLayer
    layer = FitLayer("f", np.arange(3.0), np.arange(3.0), "#000000", "d")
    saved.fit_layers.append(layer)
    saved._toggle_fit_layer(layer, False)
    saved._pct_label_positions = [(1, 1)]
    saved._set_palette("")
    saved._set_panel_visible(False)
    saved.resize(900, 700)
    saved._export_size["width"] = 3.0
    settle(qapp)
    assert not starred(saved)


def test_export_does_not_count_but_dpi_setting_does(saved, monkeypatch, tmp_path):
    from pygra import mainwindow

    class FakeExport:
        def __init__(self, *args, **kwargs):
            self.dpi = self

        def value(self): return 432
        def exec_(self): return mainwindow.QDialog.Accepted
        def get_size_settings(self): return {"mode": "custom", "width": 5.0}
        def directory(self): return str(tmp_path)
        def format(self): return "pdf"

    original = saved.style_settings["dpi"]
    monkeypatch.setattr(mainwindow, "ExportDialog", FakeExport)
    saved._export_figure()
    assert saved.style_settings["dpi"] == 432
    assert not saved._is_modified()
    saved.style_settings["dpi"] = original
    assert not saved._is_modified()
    saved.style_settings["dpi"] = 77        # changed in Style settings
    assert saved._is_modified()


def test_save_prompt_content(win):
    """Built but never shown: showing it crashes on Windows offscreen."""
    from PyQt5.QtWidgets import QMessageBox
    box = win._build_save_prompt()
    assert box.text() == "The session has unsaved changes."
    assert box.informativeText() == "Save the session before closing?"
    assert box.standardButtons() == (QMessageBox.Save | QMessageBox.Discard
                                     | QMessageBox.Cancel)
    assert box.standardButton(box.defaultButton()) == QMessageBox.Save
    assert box.standardButton(box.escapeButton()) == QMessageBox.Cancel


def test_no_prompt_while_reporting_a_crash(saved, monkeypatch):
    from PyQt5 import QtWidgets

    from pygra.main import _gui_excepthook
    edit_label(saved)
    during = []

    class FakeBox:
        Critical = 3

        def __init__(self, *args): pass
        def setDetailedText(self, text): pass
        def exec_(self): during.append(saved.confirm_close)

    monkeypatch.setattr(QtWidgets, "QMessageBox", FakeBox)
    _gui_excepthook(RuntimeError, RuntimeError("boom"), None)
    assert during == [False]
    assert saved.confirm_close              # the app goes on afterwards


def test_open_files_menu_entry(win, dialogs, data_file):
    from PyQt5.QtGui import QKeySequence
    menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "File")
    act = next(a for a in menu.actions() if a.text() == "Open files...")
    assert act.shortcut() == QKeySequence("Ctrl+O")
    dialogs.open_paths = [data_file]
    act.trigger()
    assert [ds.path for ds in win.datasets] == [data_file]
    assert win._history.can_undo()
