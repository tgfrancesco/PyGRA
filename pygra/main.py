"""
main.py — CLI entry point for PyGRA.
Handles --help before importing PyQt5 so it works without a display.
"""

import sys

HELP_TEXT = """
PyGRA — interactive scientific data plotter

Usage:
  pygra [file ...] [options]
  pygra --file FILE [--x COL] [--y COL] [--dx COL] [--dy COL]
        [--dy_low COL] [--dy_high COL] [--file FILE ...] [options]

Positional arguments:
  file                  One or more data files. The shell expands glob
                        patterns, e.g.:  pygra *wham_TI.dat

Options:
  -f, --file FILE       Load a data file (repeatable, alternative to positional)
  --x COL               x column index (0-based) for the preceding --file.
                        If given after all files, applies to all. Default: 0
  --y COL               y column index (0-based) for the preceding --file.
                        If given after all files, applies to all. Default: 1
  --dx COL              x error bar column index (0-based) for the preceding
                        --file. If given after all files, applies to all.
                        Default: 0 (no x error bars)
  --dy COL              y error bar column index (0-based) for the preceding
                        --file. If given after all files, applies to all.
                        Default: 0 (no y error bars)
  --dy_low COL          asymmetric y error bar (lower) column index (0-based)
                        for the preceding --file. If given after all files,
                        applies to all. Default: 0 (no asymmetric error bars)
  --dy_high COL         asymmetric y error bar (upper) column index (0-based)
                        for the preceding --file. If given after all files,
                        applies to all. Default: 0 (no asymmetric error bars)
  -s, --downsampling N  Load every N-th row from each file (default: 1, no downsampling)
  -l, --load FILE       Load a previously saved session (.json)
  -h, --help            Show this help message and exit

Examples:
  # open GUI with no files
  pygra

  # positional — shell expands the glob
  pygra *file*.dat

  # same columns for all files
  pygra file1.dat file2.dat --x 0 --y 3

  # per-file column specification
  pygra --file file1.dat --x 0 --y 3 --file file2.dat --x 0 --y 5

  # specify error bars
  pygra --file data.dat --x 0 --y 1 --dy 2

  # asymmetric y error bars (lower in column 2, upper in column 3)
  pygra --file data.dat --x 0 --y 1 --dy_low 2 --dy_high 3

  # load every 100th row (useful for large files)
  pygra idx_*.csv --x 3 --y 4 --downsampling 100

  # load a saved session
  pygra --load session.json
"""


def _parse_interleaved(argv: list) -> dict:
    """
    Parse the command-line argument list into a structured dict.

    Supports interleaved ``--file``/``--x``/``--y``/``--dx``/``--dy``/``--dy_low``/
    ``--dy_high`` groups so that each
    ``--file`` can carry its own column specification, and also handles
    positional file arguments and trailing column options that apply
    to all files.  Prints :data:`HELP_TEXT` and exits if ``-h`` or
    ``--help`` is present.

    Parameters
    ----------
    argv : list of str
        Argument strings, typically ``sys.argv[1:]``.

    Returns
    -------
    dict
        ``{"files": list[dict], "load": str | None, "downsampling": int}``
        where each file dict has keys ``"path"`` (str), ``"xcol"`` (int),
        ``"ycol"`` (int), ``"dxcol"`` (int), ``"dycol"`` (int),
        ``"dy_low_col"`` (int), and ``"dy_high_col"`` (int).
    """
    if any(tok in ("-h", "--help") for tok in argv):
        print(HELP_TEXT)
        sys.exit(0)

    files = []
    load = None
    downsampling = 1
    col_options = {
        "--x": "xcol",
        "--y": "ycol",
        "--dx": "dxcol",
        "--dy": "dycol",
        "--dy_low": "dy_low_col",
        "--dy_high": "dy_high_col",
    }
    defaults = {"xcol": 0, "ycol": 1, "dxcol": 0, "dycol": 0,
                "dy_low_col": 0, "dy_high_col": 0}
    global_cols = {key: None for key in defaults}

    def _new_file(path: str) -> dict:
        return {"path": path, **{key: None for key in defaults}}

    def _has_subsequent_file(start: int) -> bool:
        """Return True if argv[start:] contains another file argument."""
        j = start
        while j < len(argv):
            nxt = argv[j]
            if nxt in ("--file", "-f"):
                return True
            if nxt in ("--load", "-l", "--downsampling", "-s") or nxt in col_options:
                j += 2
                continue
            if not nxt.startswith("-"):
                return True
            j += 1
        return False

    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in ("--load", "-l"):
            # the session path is consumed here and never added to files
            if i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                i += 1
                load = argv[i]
        elif tok.startswith(("--load=", "-l=")):
            load = tok.split("=", 1)[1] or None
        elif tok in ("--downsampling", "-s"):
            i += 1
            try:
                downsampling = max(1, int(argv[i]))
            except (ValueError, IndexError):
                pass
        elif tok in ("--file", "-f"):
            i += 1
            if i < len(argv):
                files.append(_new_file(argv[i]))
        elif tok in col_options and files:
            i += 1
            try:
                value = int(argv[i])
            except (ValueError, IndexError):
                value = None
            if value is not None:
                key = col_options[tok]
                if _has_subsequent_file(i + 1):
                    files[-1][key] = value
                else:
                    global_cols[key] = value
        elif not tok.startswith("-"):
            files.append(_new_file(tok))
        i += 1

    if load is not None:
        files = [f for f in files if f["path"] != load]

    for f in files:
        for key, default in defaults.items():
            if f[key] is None:
                f[key] = global_cols[key] if global_cols[key] is not None else default

    return {"files": files, "load": load, "downsampling": downsampling}


def _gui_excepthook(exc_type, exc_value, exc_tb):
    """
    Report uncaught exceptions in a dialog instead of letting PyQt5 abort.

    The traceback is also written to stderr.  KeyboardInterrupt is passed
    to the default hook.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    import traceback
    tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    sys.stderr.write(tb)
    windows = []
    try:
        from PyQt5.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is None:
            return
        # no question about unsaved changes if the app is closed from here
        windows = [w for w in QApplication.topLevelWidgets()
                   if getattr(w, "confirm_close", False)]
        for w in windows:
            w.confirm_close = False
        box = QMessageBox(QMessageBox.Critical, "Unexpected error",
                          f"{exc_type.__name__}: {exc_value}")
        box.setDetailedText(tb)
        box.exec_()
    except Exception:
        # never let the hook itself raise
        pass
    finally:
        # the app keeps running after the error
        for w in windows:
            w.confirm_close = True


def _selftest_export(folder: str) -> int:
    """
    Save a small figure in every export format; used to check the bundles.

    Internal option ``--selftest-export FOLDER``, run by the release
    workflow on the packaged app, where a Matplotlib backend may be
    missing.  Opens no window.  The report is printed and also written to
    ``selftest.log`` in *folder*, because a windowed Windows executable has
    no standard output.

    Returns
    -------
    int
        Exit code: 0 if all files were written, 1 otherwise.
    """
    import os
    import traceback

    lines = []
    failed = False
    try:
        os.makedirs(folder, exist_ok=True)
        from matplotlib.figure import Figure
        from .export import EXPORT_FORMATS, export_figure

        fig = Figure(figsize=(3, 2))
        ax = fig.add_subplot()
        ax.plot([0, 1, 2], [0, 1, 4], label=r"$x^2$")
        ax.legend()
        for fmt in EXPORT_FORMATS:
            path = os.path.join(folder, f"selftest.{fmt}")
            try:
                if os.path.exists(path):
                    os.remove(path)
                export_figure(fig, path, fmt, dpi=100)
                size = os.path.getsize(path)
                if size == 0:
                    raise OSError("empty file")
                lines.append(f"ok      {fmt}  {size} bytes")
            except Exception as e:
                failed = True
                lines.append(f"FAILED  {fmt}  {type(e).__name__}: {e}")
    except Exception:
        failed = True
        lines.append("FAILED  " + traceback.format_exc())
    report = "\n".join(lines)
    print(report)
    try:
        with open(os.path.join(folder, "selftest.log"), "w", encoding="utf-8") as f:
            f.write(report + "\n")
    except OSError as e:
        failed = True
        print(f"FAILED  could not write the report: {e}")
    return 1 if failed else 0


def main():
    """
    Entry point for the ``pygra`` command-line interface.

    Parses ``sys.argv``, creates the Qt application and
    :class:`~pygra.mainwindow.MainWindow`, optionally restores a saved
    session or pre-loads data files, then starts the Qt event loop.
    """
    if sys.argv[1:2] == ["--selftest-export"]:      # internal, not in --help
        if len(sys.argv) != 3:
            print("--selftest-export needs a folder")
            sys.exit(1)
        sys.exit(_selftest_export(sys.argv[2]))

    args = _parse_interleaved(sys.argv[1:])

    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtGui import QIcon
    from .mainwindow import MainWindow
    import os

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    sys.excepthook = _gui_excepthook

    # search for icon in logo/ subfolder first, then package root
    pkg_root = os.path.dirname(os.path.dirname(__file__))
    logo = None
    for candidate in [
        os.path.join(pkg_root, "logo", "pygra_dock_icon.png"),
        os.path.join(pkg_root, "logo", "pygra_logo.png"),
        os.path.join(pkg_root, "pygra_logo.png"),
    ]:
        if os.path.exists(candidate):
            logo = candidate
            break
    if logo:
        icon = QIcon(logo)
        app.setWindowIcon(icon)
        # on Linux, also set the taskbar/dock icon via the window icon
        # (requires a .desktop file for full dock integration — see README)

    win = MainWindow()

    if args["load"]:
        try:
            win._load_state_from_path(args["load"])
        except Exception as e:
            print(f"Warning: could not load session: {e}", file=sys.stderr)

    for f in args["files"]:
        win._load_file(
            f["path"],
            xcol=f["xcol"],
            ycol=f["ycol"],
            dxcol=f["dxcol"],
            dycol=f["dycol"],
            dy_low_col=f["dy_low_col"],
            dy_high_col=f["dy_high_col"],
            step=args["downsampling"],
        )

    win.show()
    sys.exit(app.exec_())
