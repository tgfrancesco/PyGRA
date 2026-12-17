"""Tests for hiding and showing the control panel (offscreen)."""

import json

import pytest

from test_left_panel import add_series, make_window, qapp, settle  # noqa: F401


def width(win):
    return win._splitter.sizes()[0]


def drag_handle(app, win, x):
    """Drag the main splitter handle to window position x with mouse events."""
    from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt5.QtGui import QMouseEvent

    handle = win._splitter.handle(1)
    start = handle.rect().center()
    target = win._splitter.mapToGlobal(QPoint(x, 100))

    def send(kind, global_pos, button, buttons):
        local = QPointF(handle.mapFromGlobal(global_pos))
        app.sendEvent(handle, QMouseEvent(
            kind, local, QPointF(global_pos), button, buttons, Qt.NoModifier))

    begin = handle.mapToGlobal(start)
    send(QEvent.MouseButtonPress, begin, Qt.LeftButton, Qt.LeftButton)
    for i in range(1, 11):              # several steps, as a real drag
        send(QEvent.MouseMove, begin + (target - begin) * (i / 10),
             Qt.NoButton, Qt.LeftButton)
    send(QEvent.MouseButtonRelease, target, Qt.LeftButton, Qt.NoButton)
    settle(app)


def double_click(app, win):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    handle = win._splitter.handle(1)
    QTest.mouseClick(handle, Qt.LeftButton)
    QTest.mouseDClick(handle, Qt.LeftButton)
    settle(app)


@pytest.fixture
def win(make_window, qapp):  # noqa: F811
    """
    Window with the panel wider than its minimum, where possible.

    Widget sizes depend on platform and fonts (the panel needs far more
    room on Windows), so nothing here assumes a width in pixels: tests
    compare with ``start_width``, the one actually obtained.
    """
    w = make_window()
    w.resize(w.minimumSizeHint().width() + 400, w.height())
    settle(qapp)
    wanted = w._splitter.widget(0).minimumSizeHint().width() + 80
    w._splitter.setSizes([wanted, w._splitter.width() - wanted])
    settle(qapp)
    w.start_width = width(w)
    return w


def test_menu_entry(win):
    from PyQt5.QtGui import QKeySequence

    act = win._panel_act
    assert act.isCheckable() and act.isChecked()
    assert act.shortcut() == QKeySequence("Ctrl+B")
    view = next(a.menu() for a in win.menuBar().actions() if a.text() == "View")
    assert act in view.actions()


def test_menu_toggles_panel_and_restores_width(win, qapp):  # noqa: F811
    win._panel_act.trigger()
    settle(qapp)
    assert width(win) == 0 and not win._panel_act.isChecked()
    win._panel_act.trigger()
    settle(qapp)
    assert width(win) == win.start_width and win._panel_act.isChecked()


def test_dragging_updates_menu_and_keeps_width(win, qapp):  # noqa: F811
    drag_handle(qapp, win, 0)
    assert width(win) == 0 and not win._panel_act.isChecked()
    win._panel_act.trigger()
    settle(qapp)
    assert width(win) == win.start_width            # the width before the drag
    drag_handle(qapp, win, 0)
    drag_handle(qapp, win, win.start_width)
    assert width(win) > 0 and win._panel_act.isChecked()


def test_double_click_on_handle_toggles(win, qapp):  # noqa: F811
    double_click(qapp, win)
    assert width(win) == 0 and not win._panel_act.isChecked()
    double_click(qapp, win)
    assert width(win) == win.start_width and win._panel_act.isChecked()


def test_reopened_panel_is_not_below_minimum(win, qapp):  # noqa: F811
    panel = win._splitter.widget(0)
    win._splitter.setSizes([1, 2000])
    settle(qapp)
    narrow = width(win)
    win._panel_act.trigger()
    settle(qapp)
    add_series(win)                     # needs more room than the old width
    settle(qapp)
    assert width(win) == 0              # new content does not reopen it
    win._panel_act.trigger()
    settle(qapp)
    assert width(win) > narrow
    assert width(win) >= panel.minimumSizeHint().width()


def test_panel_is_visible_at_startup(win, make_window, tmp_path):  # noqa: F811
    win._panel_act.trigger()
    win.close()
    path = tmp_path / "preferences.json"
    prefs = json.loads(path.read_text())
    assert prefs["splitter_pos"] == win.start_width
    win2 = make_window()
    assert width(win2) == win.start_width and win2._panel_act.isChecked()
    win2.close()

    # saved by older versions with the panel collapsed
    prefs["splitter_pos"] = 0
    path.write_text(json.dumps(prefs))
    win3 = make_window()
    assert width(win3) > 0 and win3._panel_act.isChecked()
