"""
plot_engine.py — stateless plot rendering function

All matplotlib drawing logic lives here so that MainWindow._plot() is a
thin wrapper responsible only for reading UI state and updating instance
variables from the returned dict.
"""

import sys

import numpy as np
from matplotlib.mathtext import MathTextParser
from matplotlib.ticker import AutoMinorLocator, MultipleLocator

_MATHTEXT_PARSER = MathTextParser("agg")


def check_mathtext(text: str) -> bool:
    """
    Return True if *text* can be rendered by matplotlib, False otherwise.

    Strings without an even, non-zero number of unescaped ``$`` signs are
    plain text (matplotlib does not parse them as math) and return True.
    """
    if not text:
        return True
    n_dollars = text.count("$") - text.count(r"\$")
    if n_dollars == 0 or n_dollars % 2:
        return True
    try:
        _MATHTEXT_PARSER.parse(text, dpi=72)
    except ValueError:
        return False
    return True


def render_plot(fig, ax, dataset_widgets, fit_layers, annotations,
                style_settings, axis_settings, legend_pos,
                pct_label_positions, ax2=None):
    """
    Render all series, fits, axes, legend, and text annotations onto *ax*.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
        The figure that owns *ax* (needed for colorbar and layout).
    ax : matplotlib.axes.Axes
        The axes to draw on.  The caller is responsible for creating it
        (typically via ``fig.add_subplot(111)``).
    dataset_widgets : list of DatasetWidget
        Active series panels in display order.
    fit_layers : list
        Fit-layer objects with attributes ``visible``, ``x``, ``y``,
        ``linestyle``, ``linewidth``, ``color``, ``label``.
    annotations : list of dict
        Text annotation dicts with keys ``"x"``, ``"y"``, ``"text"``,
        ``"fontsize"``, ``"color"``, ``"bold"``, ``"rotation"``.
        Coordinates are in axes-fraction space (0–1).
    style_settings : dict
        Global style settings (font sizes, grid, bold flags, legend
        options, etc.).  See :data:`constants.DEFAULT_STYLE_SETTINGS`.
    axis_settings : dict
        Keys: ``"xl"`` (x-label str), ``"yl"`` (y-label str),
        ``"title"`` (str), ``"logx"`` (bool), ``"logy"`` (bool),
        ``"xmin"``, ``"xmax"``, ``"ymin"``, ``"ymax"`` (str, may be "").
        Optional ``"right_yaxis"`` (bool), ``"right_ylabel"`` (str),
        ``"logy_right"`` (bool), ``"ymin_right"``, ``"ymax_right"`` (str),
        and the axis colors in :data:`constants.DEFAULT_AXIS_COLORS`.
    legend_pos : tuple or None
        ``(x, y)`` in axes-fraction coordinates for a dragged legend, or
        ``None`` to use the matplotlib ``loc`` setting.
    pct_label_positions : list
        Mutable list of ``(x, y)`` tuples (or ``None``) for dragged
        percentage labels.  The list is extended in-place as new labels
        are created.
    ax2 : matplotlib.axes.Axes or None
        Secondary (right) y-axis sharing *ax*'s x-axis.  If ``None`` and
        ``axis_settings["right_yaxis"]`` is true, one is created with
        ``ax.twinx()``.  Series whose config has ``"use_right_yaxis"``
        set are drawn on it.

    Returns
    -------
    dict
        ``"legend"``         — the :class:`~matplotlib.legend.Legend` or ``None``
        ``"pct_texts"``      — list of :class:`~matplotlib.text.Text` artists
        ``"annot_artists"``  — list of :class:`~matplotlib.text.Text` artists
        ``"ax2"``            — the right y-axis, or ``None``
        ``"mathtext_errors"`` — list of user strings whose mathtext could not
        be parsed; these are drawn literally (``parse_math=False``)
    """
    ss = style_settings
    pct_texts     = []
    annot_artists = []
    legend        = None
    mathtext_errors = []

    def _math_ok(text):
        """Check *text*; record it if its mathtext is invalid."""
        if check_mathtext(text):
            return True
        if text not in mathtext_errors:
            mathtext_errors.append(text)
        return False

    if ax2 is None and axis_settings.get("right_yaxis", False):
        ax2 = ax.twinx()
    if ax2 is not None:
        # draw ax above ax2 so the combined legend (and mouse events) stay
        # on the primary axes; ax2 takes over the background patch
        ax2.patch.set_visible(True)
        ax2.patch.set_facecolor(ax.patch.get_facecolor())
        ax.patch.set_visible(False)
        ax.set_zorder(ax2.get_zorder() + 1)

    series_colors = {}      # side -> color of the first series drawn there

    legend_entries = []     # (order, handle, label) from both axes

    def _record_legend(order, axes):
        """Record the legend entries added to *axes* since the last call."""
        seen = {id(handle) for _, handle, _ in legend_entries}
        for handle, label in zip(*axes.get_legend_handles_labels()):
            if id(handle) not in seen:
                legend_entries.append((order, handle, label))

    # ---- series ----
    for order, dw in enumerate(dataset_widgets):
        cfg = dw.get_config()
        if not cfg["visible"]:
            continue
        ds = dw.dataset
        use_right = cfg.get("use_right_yaxis", False)
        target_ax = ax2 if (ax2 is not None and use_right) else ax
        side = "right" if target_ax is ax2 else "left"

        # histogram (1D)
        if cfg["hist_mode"]:
            data = ds.col(cfg["hcol"])
            if data is None:
                continue
            bins = (cfg["hist_nbins"] if cfg["hist_bins"] == "manual"
                    else cfg["hist_bins"])
            norm       = cfg["hist_norm"]
            horizontal = cfg.get("hist_horizontal", False)
            show_pct   = cfg.get("hist_show_pct", False)
            plot_kw = dict(label=cfg["label"], facecolor=cfg["color"],
                           edgecolor=cfg["face_color"], alpha=0.75)
            if norm == "probability":
                counts, edges = np.histogram(data, bins=bins)
                counts = counts / counts.sum()
                widths = np.diff(edges)
                if horizontal:
                    bars = target_ax.barh(edges[:-1], counts, height=widths,
                                          align="edge", **plot_kw)
                else:
                    bars = target_ax.bar(edges[:-1], counts, width=widths,
                                         align="edge", **plot_kw)
                patches   = list(bars)
                bar_vals  = [p.get_width() if horizontal else p.get_height()
                             for p in patches]
            else:
                n, _, patches = target_ax.hist(
                    data, bins=bins, density=(norm == "density"),
                    orientation="horizontal" if horizontal else "vertical",
                    **plot_kw)
                bar_vals = list(n)

            color_by_value = cfg.get("hist_color_by_value", False)
            if color_by_value and bar_vals:
                from matplotlib.cm import get_cmap
                from matplotlib.colors import Normalize
                cmap   = get_cmap(cfg.get("hist_colormap", "viridis"))
                norm_c = Normalize(vmin=min(bar_vals), vmax=max(bar_vals) or 1.0)
                for patch, val in zip(patches, bar_vals):
                    patch.set_facecolor(cmap(norm_c(val)))

            if show_pct:
                pct_fs = cfg.get("pct_fontsize", 9.0)
                total  = sum(bar_vals) or 1.0
                for patch, val in zip(patches, bar_vals):
                    pct = val / total * 100
                    idx = len(pct_texts)
                    if horizontal:
                        default_x = val
                        default_y = patch.get_y() + patch.get_height() / 2
                        ha, va = "left", "center"
                    else:
                        default_x = patch.get_x() + patch.get_width() / 2
                        default_y = val
                        ha, va = "center", "bottom"
                    if idx < len(pct_label_positions) and pct_label_positions[idx] is not None:
                        tx, ty = pct_label_positions[idx]
                    else:
                        tx, ty = default_x, default_y
                        if idx >= len(pct_label_positions):
                            pct_label_positions.append(None)
                    _pct_fw = "bold" if ss.get("pct_bold", False) else "normal"
                    txt = target_ax.text(tx, ty, f"{pct:.1f}%",
                                         ha=ha, va=va, fontsize=pct_fs,
                                         fontweight=_pct_fw, clip_on=False)
                    pct_texts.append(txt)
            _record_legend(order, target_ax)
            if not color_by_value:
                series_colors.setdefault(side, cfg["color"])
            continue

        # 2D histogram
        if cfg.get("hist2d_mode", False):
            x_data = ds.col(cfg["xcol"])
            y_data = ds.col(cfg["ycol"])
            if x_data is None or y_data is None:
                continue
            bx = (np.histogram_bin_edges(x_data, bins="auto")
                  if not cfg.get("bins_x") else cfg["bins_x"])
            by = (np.histogram_bin_edges(y_data, bins="auto")
                  if not cfg.get("bins_y") else cfg["bins_y"])
            norm_val = None
            if cfg.get("log_scale", False):
                from matplotlib.colors import LogNorm
                norm_val = LogNorm()
            h = target_ax.hist2d(x_data, y_data, bins=(bx, by),
                                 cmap=cfg.get("colormap", "viridis"),
                                 norm=norm_val,
                                 density=(cfg.get("norm", "count") == "density"))
            if cfg.get("colorbar", True):
                fig.colorbar(h[3], ax=target_ax)
            continue

        # xy plot
        x = ds.col(cfg["xcol"])
        y = ds.col(cfg["ycol"])
        if x is None or y is None:
            continue
        dx = ds.col(cfg["dxcol"]) if cfg["dxcol"] >= 0 else None
        dy = ds.col(cfg["dycol"]) if cfg["dycol"] >= 0 else None

        dy_low_col  = cfg.get("dy_low_col", 0)
        dy_high_col = cfg.get("dy_high_col", 0)
        has_asym = (dy_low_col > 0 and dy_high_col > 0
                    and dy_low_col < ds.ncols and dy_high_col < ds.ncols)
        dy_low = dy_high = None
        if has_asym:
            dy_low  = ds.col(dy_low_col)
            dy_high = ds.col(dy_high_col)
            yerr = [dy_low, dy_high]
        else:
            yerr = dy

        error_style = cfg.get("error_style", "Bars")
        band_alpha  = cfg.get("band_alpha", 0.25)

        ls = cfg["linestyle"] if cfg["linestyle"] != "none" else "None"
        mk = cfg["marker"]    if cfg["marker"]    != "none" else "None"

        plot_kw = dict(
            linestyle=ls, linewidth=cfg["linewidth"],
            marker=mk, markersize=cfg["markersize"],
            color=cfg["color"],
            markerfacecolor=cfg["face_color"],
            markeredgecolor=cfg["color"],
            label=cfg["label"],
            zorder=cfg.get("zorder", 2),
        )

        has_err = has_asym or dy is not None or dx is not None
        show_bars = error_style in ("Bars", "Both")
        show_band = error_style in ("Band (fill_between)", "Both")

        if has_err and show_bars:
            err = target_ax.errorbar(x, y, xerr=dx, yerr=yerr, capsize=3, **plot_kw)
            # Matplotlib labels the ErrorbarContainer, but hit-testing uses
            # the inner Line2D from ax.get_lines().
            if err.lines and err.lines[0] is not None:
                err.lines[0].set_label(cfg["label"])
                err.set_label("_nolegend_")
        else:
            target_ax.plot(x, y, **plot_kw)

        if show_band:
            if has_asym:
                target_ax.fill_between(x, y - dy_low, y + dy_high,
                                       alpha=band_alpha, color=cfg["color"])
            elif dy is not None:
                target_ax.fill_between(x, y - dy, y + dy,
                                       alpha=band_alpha, color=cfg["color"])
        _record_legend(order, target_ax)
        series_colors.setdefault(side, cfg["color"])

    # ---- fit layers ----
    for layer in fit_layers:
        if layer.visible:
            ax.plot(layer.x, layer.y,
                    linestyle=layer.linestyle,
                    linewidth=layer.linewidth,
                    color=layer.color,
                    label=layer.label)
    _record_legend(len(dataset_widgets), ax)    # fits follow all the series

    # ---- axis configuration ----
    if axis_settings.get("logx"): ax.set_xscale("log")
    if axis_settings.get("logy"): ax.set_yscale("log")

    _lbl_fw   = "bold" if ss.get("label_bold",  False) else "normal"
    _title_fw = "bold" if ss.get("title_bold",  False) else "normal"
    _tick_fw  = "bold" if ss.get("tick_bold",   False) else "normal"

    def _text_kw(text):
        return {} if _math_ok(text) else {"parse_math": False}

    if axis_settings.get("xl"):
        xl = axis_settings["xl"]
        ax.set_xlabel(xl, fontsize=ss["label_fs"], fontweight=_lbl_fw, **_text_kw(xl))
    if axis_settings.get("yl"):
        yl = axis_settings["yl"]
        ax.set_ylabel(yl, fontsize=ss["label_fs"], fontweight=_lbl_fw, **_text_kw(yl))
    if axis_settings.get("title"):
        title = axis_settings["title"]
        ax.set_title(title, fontsize=ss["title_fs"], fontweight=_title_fw, **_text_kw(title))
    if ax2 is not None and axis_settings.get("right_ylabel"):
        ryl = axis_settings["right_ylabel"]
        ax2.set_ylabel(ryl, fontsize=ss["label_fs"], fontweight=_lbl_fw, **_text_kw(ryl))

    ax.tick_params(labelsize=ss["tick_fs"])
    for lbl in ax.get_xticklabels() + ax.get_yticklabels():
        lbl.set_fontweight(_tick_fw)
    if ax2 is not None:
        ax2.tick_params(labelsize=ss["tick_fs"])
        for lbl in ax2.get_yticklabels():
            lbl.set_fontweight(_tick_fw)

    def _parse(s):
        try:   return float(s)
        except (ValueError, TypeError): return None

    xmin = _parse(axis_settings.get("xmin"))
    xmax = _parse(axis_settings.get("xmax"))
    ymin = _parse(axis_settings.get("ymin"))
    ymax = _parse(axis_settings.get("ymax"))
    if xmin is not None or xmax is not None: ax.set_xlim(left=xmin, right=xmax)
    if ymin is not None or ymax is not None: ax.set_ylim(bottom=ymin, top=ymax)

    if ax2 is not None:
        if axis_settings.get("logy_right"): ax2.set_yscale("log")
        ymin_r = _parse(axis_settings.get("ymin_right"))
        ymax_r = _parse(axis_settings.get("ymax_right"))
        if ymin_r is not None or ymax_r is not None:
            ax2.set_ylim(bottom=ymin_r, top=ymax_r)

    if ss["major_x"] > 0: ax.xaxis.set_major_locator(MultipleLocator(ss["major_x"]))
    if ss["major_y"] > 0: ax.yaxis.set_major_locator(MultipleLocator(ss["major_y"]))
    if ss["minor_x"] > 0: ax.xaxis.set_minor_locator(AutoMinorLocator(ss["minor_x"]))
    if ss["minor_y"] > 0: ax.yaxis.set_minor_locator(AutoMinorLocator(ss["minor_y"]))
    # linear spacing makes no sense on a log axis: keep the log locators there
    if ax2 is not None and not axis_settings.get("logy_right"):
        major_yr = ss.get("major_y_right", 0)
        minor_yr = ss.get("minor_y_right", 0)
        if major_yr > 0: ax2.yaxis.set_major_locator(MultipleLocator(major_yr))
        if minor_yr > 0: ax2.yaxis.set_minor_locator(AutoMinorLocator(minor_yr))
    # some themes enable the grid on every axes: keep only the left-axis one
    if ax2 is not None:
        ax2.grid(False, which="both")
    if ss["grid_major"]: ax.grid(True, which="major", alpha=0.35)
    if ss["grid_minor"]: ax.grid(True, which="minor", alpha=0.15, linestyle=":")

    # ---- axis colors ----
    for side, side_ax in (("left", ax), ("right", ax2)):
        if side_ax is None:
            continue
        color = axis_settings.get(f"{side}_axis_color")
        if not color and axis_settings.get(f"{side}_axis_auto_color", False):
            color = series_colors.get(side)
        if not color:
            continue
        side_ax.yaxis.label.set_color(color)
        side_ax.tick_params(axis="y", which="both", colors=color)
        # twin axes both draw this spine, one on top of the other
        for a in (ax, ax2):
            if a is not None:
                a.spines[side].set_color(color)

    # ---- legend ----
    visible_cfgs = [dw.get_config() for dw in dataset_widgets
                    if dw.get_config()["visible"]]
    all_hist2d = bool(visible_cfgs) and all(c.get("hist2d_mode", False) for c in visible_cfgs)
    has_legend = (
        (any(dw.get_config()["label"] for dw in dataset_widgets) or fit_layers)
        and not all_hist2d
    )
    # dataset (tab) order, regardless of the axis each series is drawn on
    legend_entries.sort(key=lambda entry: entry[0])
    handles = [handle for _, handle, _ in legend_entries]
    labels  = [label for _, _, label in legend_entries]
    has_legend = has_legend and any(labels)
    if ss.get("legend_show", True) and has_legend:
        leg_kw = dict(
            fontsize=ss["legend_fs"],
            frameon=ss.get("legend_frameon", True),
            ncols=ss.get("legend_ncols", 1),
            handlelength=ss.get("legend_handlelength", 2.0),
        )
        if ss.get("legend_bold", False):
            from matplotlib.font_manager import FontProperties
            leg_kw["prop"] = FontProperties(weight="bold", size=ss["legend_fs"])
        alpha = ss.get("legend_alpha", 1.0)
        leg = ax.legend(handles, labels, loc=ss.get("legend_loc", "best"), **leg_kw)
        if leg:
            leg.get_frame().set_alpha(alpha)
            if legend_pos is not None:
                leg.set_bbox_to_anchor(legend_pos, transform=ax.transAxes)
                leg._loc = 6  # "center left" as anchor reference
            legend = leg
            # series / fit labels are user-supplied: show bad mathtext literally
            for t in leg.get_texts():
                if not _math_ok(t.get_text()):
                    t.set_parse_math(False)

    # ---- text annotations ----
    for ann in annotations:
        txt = ax.text(
            ann["x"], ann["y"], ann["text"],
            **_text_kw(ann["text"]),
            transform=ax.transAxes,
            fontsize=ann.get("fontsize", 12),
            color=ann.get("color", "#000000"),
            fontweight="bold" if ann.get("bold", False) else "normal",
            rotation=ann.get("rotation", 0.0),
            clip_on=False,
        )
        annot_artists.append(txt)

    return {
        "legend":        legend,
        "pct_texts":     pct_texts,
        "annot_artists": annot_artists,
        "ax2":           ax2,
        "mathtext_errors": mathtext_errors,
    }
