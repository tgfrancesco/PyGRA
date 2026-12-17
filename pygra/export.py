"""
export.py — render the figure to a file or a preview at a chosen size

No Qt code lives here.  Every function leaves the figure as it found it
(size, dpi, subplot layout and canvas), and draws on a temporary canvas so
that the one shown in the main window is never touched.
"""

from contextlib import contextmanager
from io import BytesIO

import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.transforms import Bbox

CM_PER_INCH = 2.54
PREVIEW_DPI = 100

#: file extension -> description, in menu order
EXPORT_FORMATS = {
    "png":  "PNG",
    "pdf":  "PDF",
    "svg":  "SVG",
    "eps":  "EPS",
    "jpg":  "JPEG",
    "tif":  "TIFF",
    "webp": "WebP",
}
VECTOR_FORMATS = ("pdf", "svg", "eps")


@contextmanager
def _preserved(fig):
    """Draw *fig* on a temporary canvas, then put everything back."""
    canvas = fig.canvas
    dpi = fig.dpi
    size = fig.get_size_inches().copy()
    sp = fig.subplotpars
    layout = {k: getattr(sp, k)
              for k in ("left", "right", "bottom", "top", "wspace", "hspace")}
    engine = fig.get_layout_engine()
    FigureCanvasAgg(fig)        # becomes fig.canvas
    try:
        yield
    finally:
        fig.set_layout_engine(engine)
        fig.dpi = dpi
        fig.set_size_inches(size)
        fig.subplots_adjust(**layout)   # changed by the tight layout
        fig.set_canvas(canvas)


def _saved_bbox(fig, dpi: float) -> Bbox:
    """Area (inches) that ``savefig(bbox_inches="tight", dpi=dpi)`` covers."""
    fig.dpi = dpi
    fig.draw_without_rendering()
    return fig.get_tightbbox().padded(matplotlib.rcParams["savefig.pad_inches"])


def _fit_to_size(fig, size, dpi: float) -> Bbox:
    """
    Resize *fig* so that its tight bounding box measures *size* inches.

    A tight bounding box trims the margins, or grows around a legend or an
    annotation dragged outside the axes, so the saved area differs from the
    figure size.  The figure size is corrected until the two agree; the
    returned area then has exactly the requested size and cuts nothing.
    The layout is then frozen, because the tight layout may move things again
    at every draw.
    """
    target = np.asarray(size, dtype=float)
    fig_size = target
    for _ in range(10):
        fig.set_size_inches(fig_size)
        box = _saved_bbox(fig, dpi)
        error = np.abs(box.size - target).max()
        if error < 0.01:
            break
        fig_size = np.clip(fig_size * target / box.size, target / 10, target * 10)
    fig.set_layout_engine("none")
    if error > 0.1:
        return box      # cannot fit (far too small): better larger than cut
    center = (box.p0 + box.p1) / 2
    return Bbox([center - target / 2, center + target / 2])


def _whole_pixels(size, dpi: float) -> tuple:
    """Round *size* (inches) to whole pixels; matplotlib truncates them."""
    return tuple((round(v * dpi) + 0.5) / dpi for v in size)


def export_figure(fig, target, fmt: str, dpi: float, size=None):
    """
    Save *fig* to *target*.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        The figure to save; it is left unchanged.
    target : str or file-like
        Destination.
    fmt : str
        File format, one of :data:`EXPORT_FORMATS`.
    dpi : float
        Resolution in dots per inch.
    size : tuple of float, optional
        ``(width, height)`` of the saved image in inches.  ``None`` keeps
        the size the figure has in the window.
    """
    with _preserved(fig):
        if size is None:
            bbox = "tight"
        else:
            if fmt not in VECTOR_FORMATS:
                size = _whole_pixels(size, dpi)
            bbox = _fit_to_size(fig, size, dpi)
        fig.savefig(target, format=fmt, dpi=dpi, bbox_inches=bbox)


def render_preview(fig, dpi: float, size=None,
                   preview_dpi: float = PREVIEW_DPI) -> tuple:
    """
    Render in memory what :func:`export_figure` would save.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        The figure to render; it is left unchanged.
    dpi : float
        Resolution of the final file, used for the returned pixel size.
    size : tuple of float, optional
        As in :func:`export_figure`.
    preview_dpi : float, optional
        Resolution of the preview image.

    Returns
    -------
    tuple
        ``(png, (width_px, height_px))``: the preview as PNG bytes and the
        size in pixels of the final file at *dpi*.
    """
    buf = BytesIO()
    if size is None:
        with _preserved(fig):
            box = _saved_bbox(fig, dpi)
    with _preserved(fig):
        bbox = "tight"
        if size is not None:
            bbox = box = _fit_to_size(fig, _whole_pixels(size, dpi), dpi)
        fig.savefig(buf, format="png", dpi=preview_dpi, bbox_inches=bbox)
    return buf.getvalue(), (int(box.width * dpi), int(box.height * dpi))
