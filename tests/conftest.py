"""Safety net shared by all tests."""

import pytest


@pytest.fixture(autouse=True)
def isolated_preferences(tmp_path):
    """
    Keep the user's real preferences.json out of the tests.

    Uses its own MonkeyPatch, so a test calling ``monkeypatch.undo()``
    cannot bring the real path back.
    """
    from pygra import preferences

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(preferences, "PREFS_PATH", tmp_path / "preferences.json")
        yield


@pytest.fixture(autouse=True)
def no_real_dialogs():
    """
    Fail a test that opens a real modal dialog or message box.

    They block the run, and showing a QMessageBox crashes on Windows with
    the offscreen platform.  The failure is raised at teardown because an
    exception inside a Qt callback would abort the process.
    """
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    opened = []

    def blocker(name, result):
        def blocked(*args, **kwargs):
            opened.append(name)
            return result
        return blocked

    box = QtWidgets.QMessageBox
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(QtWidgets.QDialog, "exec_", blocker("QDialog.exec_", 0))
        for name in ("exec_", "show", "information", "question", "warning",
                     "critical"):
            mp.setattr(box, name, blocker(f"QMessageBox.{name}", box.Cancel))
        yield
    assert not opened, f"the test opened real dialogs: {opened}"
