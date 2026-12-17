"""
state.py — save and load application state as JSON
"""

import hashlib
import json
import numpy as np

from .constants import DEFAULT_AXIS_COLORS, DEFAULT_EXPORT_SIZE, DEFAULT_STYLE_SETTINGS


def _session_dict(dataset_widgets, axis_settings, style_settings,
                  annotations, data_repr) -> dict:
    """Session content, with ``data_repr(dataset)`` as each series' data."""
    series = []
    for dw in dataset_widgets:
        cfg = dw.get_config()
        # get_config() only merges the active mode's style, and series and
        # histogram styles share keys (color, face_color), so each style
        # dict is also stored separately to survive a mode switch.
        series.append({
            "path":   dw.dataset.path,
            "name":   dw.dataset.name,
            "data":   data_repr(dw.dataset),
            "config": cfg,
            "series_style": dict(getattr(dw, "_series_style", {})),
            "hist_style":   dict(getattr(dw, "_hist_style", {})),
            "hist2d_style": dict(getattr(dw, "_hist2d_style", {})),
        })
    return {
        "version":        "0.11.0",
        "series":         series,
        "axis_settings":  axis_settings,
        "style_settings": style_settings,
        "annotations":    annotations or [],
    }


def _data_digest(ds) -> str:
    """
    Hash of the dataset values, cached until ``ds.arr`` is replaced.

    Like the undo history, this relies on transforms and edits assigning a
    new array to ``ds.arr`` instead of modifying it in place.
    """
    cached = getattr(ds, "_digest", None)
    if cached is None or cached[0] is not ds.arr:
        values = np.ascontiguousarray(ds.arr, dtype=float)
        digest = hashlib.blake2b(values.tobytes(), digest_size=16).hexdigest()
        cached = ds._digest = (ds.arr, f"{ds.arr.shape}:{digest}")
    return cached[1]


def state_fingerprint(dataset_widgets: list, axis_settings: dict,
                      style_settings: dict,
                      annotations: list | None = None) -> str:
    """
    Text that changes when the content of the session changes.

    Covers what :func:`save_state` writes, except the export size.  The
    data are represented by a cached hash, so repeated calls stay fast
    with large files.

    Returns
    -------
    str
        JSON with sorted keys; equal for equal sessions.
    """
    return json.dumps(
        _session_dict(dataset_widgets, axis_settings, style_settings,
                      annotations, _data_digest),
        sort_keys=True)


def save_state(path: str, dataset_widgets: list, axis_settings: dict,
               style_settings: dict, annotations: list | None = None,
               export_size: dict | None = None):
    """
    Serialise the full application state to a JSON file.

    Parameters
    ----------
    path : str
        Destination file path.  Created or overwritten.
    dataset_widgets : list of DatasetWidget
        All active series panels.  Each widget's dataset data and visual
        configuration are included in the output.
    axis_settings : dict
        Axis labels, title, log-scale flags, axis colors, and manual
        axis-limit strings
        as returned by ``MainWindow._get_axis_settings()``.
    style_settings : dict
        Global plot style settings (font sizes, grid, theme, DPI, legend).
    annotations : list of dict, optional
        Text annotations with keys ``"text"``, ``"x"``, ``"y"``,
        ``"fontsize"``, ``"color"``, ``"bold"``.
    export_size : dict, optional
        Size of the exported figure (see
        :data:`constants.DEFAULT_EXPORT_SIZE`).

    Raises
    ------
    OSError
        If *path* cannot be opened for writing.
    """
    state = _session_dict(dataset_widgets, axis_settings, style_settings,
                          annotations, lambda ds: ds.arr.tolist())
    state["export_size"] = {**DEFAULT_EXPORT_SIZE, **(export_size or {})}
    with open(path, "w") as f:
        json.dump(state, f, indent=2)


def load_state(path: str) -> dict:
    """
    Load application state from a JSON session file.

    Reads a file produced by :func:`save_state` and converts each
    series ``"data"`` field from a nested list back to a NumPy array.

    Parameters
    ----------
    path : str
        Path to a ``.json`` session file.

    Returns
    -------
    dict
        State dictionary with keys ``"version"``, ``"series"``,
        ``"axis_settings"``, ``"style_settings"``, ``"annotations"``, and
        ``"export_size"``.
        Each series entry has ``"config"`` and, for sessions saved by
        v0.11.0 or later, ``"series_style"``, ``"hist_style"``, and
        ``"hist2d_style"``.  The ``"data"``
        value inside each series entry is a 2-D ``numpy.ndarray``.
        Axis colors, style settings and export size missing from older
        files are set to :data:`constants.DEFAULT_AXIS_COLORS`,
        :data:`constants.DEFAULT_STYLE_SETTINGS` and
        :data:`constants.DEFAULT_EXPORT_SIZE`.

    Raises
    ------
    OSError
        If *path* does not exist or cannot be read.
    json.JSONDecodeError
        If the file is not valid JSON.
    KeyError
        If the file does not contain a ``"series"`` key.
    """
    with open(path) as f:
        state = json.load(f)
    for s in state["series"]:
        s["data"] = np.array(s["data"])
    state["axis_settings"] = {**DEFAULT_AXIS_COLORS,
                              **state.get("axis_settings", {})}
    state["style_settings"] = {**DEFAULT_STYLE_SETTINGS,
                               **state.get("style_settings", {})}
    state["export_size"] = {**DEFAULT_EXPORT_SIZE,
                            **state.get("export_size", {})}
    return state
