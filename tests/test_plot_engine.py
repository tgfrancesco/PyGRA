"""Tests for pygra.plot_engine: asymmetric error bars and confidence bands."""

from types import SimpleNamespace

import matplotlib
import matplotlib.style
matplotlib.use("Agg")

import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, LogLocator, MultipleLocator

from pygra.dataset import DataSet
from pygra.constants import DEFAULT_STYLE_SETTINGS
from pygra.plot_engine import check_mathtext, render_plot


def make_dataset(arr: np.ndarray) -> DataSet:
    ds = DataSet.__new__(DataSet)
    ds.path = "<test>"
    ds.name = "<test>"
    ds.raw = arr.tolist()
    ds.arr = arr.copy().astype(float)
    ds.skipped_rows = []
    return ds


class FakeDatasetWidget:
    """Minimal stand-in for DatasetWidget: exposes .dataset and .get_config()."""

    def __init__(self, dataset, cfg):
        self.dataset = dataset
        self._cfg = cfg

    def get_config(self):
        return dict(self._cfg)


def base_cfg(**overrides):
    cfg = {
        "label": "series",
        "visible": True,
        "hist_mode": False,
        "hist2d_mode": False,
        "xcol": 0,
        "ycol": 1,
        "dxcol": -1,
        "dycol": -1,
        "dy_low_col": 0,
        "dy_high_col": 0,
        "hcol": 0,
        "linestyle": "-",
        "linewidth": 1.8,
        "marker": "o",
        "markersize": 5.0,
        "color": "#1f77b4",
        "face_color": "#1f77b4",
        "error_style": "Bars",
        "band_alpha": 0.25,
    }
    cfg.update(overrides)
    return cfg


@pytest.fixture
def ds():
    # cols: 0=x, 1=y, 2=dy_low, 3=dy_high, 4=dy (symmetric)
    arr = np.array([
        [1.0, 10.0, 0.5, 1.5, 1.0],
        [2.0, 20.0, 0.4, 1.2, 0.8],
        [3.0, 30.0, 0.6, 1.0, 0.9],
    ])
    return make_dataset(arr)


def render(dw):
    fig = Figure()
    ax = fig.add_subplot(111)
    render_plot(
        fig, ax, [dw], fit_layers=[], annotations=[],
        style_settings=dict(DEFAULT_STYLE_SETTINGS),
        axis_settings={}, legend_pos=None, pct_label_positions=[],
    )
    return fig, ax


class TestAsymmetricErrorColumnRetrieval:

    def test_has_asym_true_uses_two_columns(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=3, error_style="Bars")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        containers = ax.containers
        assert len(containers) == 1
        err = containers[0]
        # asymmetric yerr: lower/upper differ
        lower = err.lines[2][0].get_segments()
        # sanity: at least one errorbar segment drawn per point
        assert len(lower) == ds.nrows

    def test_has_asym_false_when_col_is_zero(self, ds):
        cfg = base_cfg(dy_low_col=0, dy_high_col=0, dycol=4, error_style="Bars")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        assert len(ax.containers) == 1

    def test_has_asym_false_when_col_out_of_range(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=99, error_style="Bars")
        dw = FakeDatasetWidget(ds, cfg)
        # dy_high_col=99 is out of range -> falls back to symmetric (dycol=-1 -> no error)
        fig, ax = render(dw)
        assert len(ax.containers) == 0

    def test_missing_keys_default_to_not_used(self, ds):
        cfg = base_cfg()
        del cfg["dy_low_col"]
        del cfg["dy_high_col"]
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        # no error columns at all -> plain line, no errorbar container
        assert len(ax.containers) == 0


class TestErrorStyleRendering:

    def test_bars_style_draws_errorbar_no_fill(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=3, error_style="Bars")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        assert len(ax.containers) == 1
        # errorbar caps/lines use LineCollections; no fill_between polygon added
        assert all(c.__class__.__name__ != "PolyCollection" for c in ax.collections)

    def test_band_style_draws_fill_between_no_errorbar(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=3, error_style="Band (fill_between)")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        assert len(ax.containers) == 0
        assert len(ax.lines) == 1  # plain line plot
        assert len(ax.collections) >= 1  # fill_between polygon

    def test_band_style_symmetric_dycol(self, ds):
        cfg = base_cfg(dycol=4, error_style="Band (fill_between)")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        assert len(ax.containers) == 0
        assert len(ax.collections) >= 1

    def test_both_style_draws_errorbar_and_fill(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=3, error_style="Both")
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        assert len(ax.containers) == 1
        assert len(ax.collections) >= 1

    def test_band_alpha_applied(self, ds):
        cfg = base_cfg(dy_low_col=2, dy_high_col=3, error_style="Band (fill_between)",
                        band_alpha=0.6)
        dw = FakeDatasetWidget(ds, cfg)
        fig, ax = render(dw)
        poly = ax.collections[0]
        assert poly.get_alpha() == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# check_mathtext
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    (r"$\Delta F$", True),
    (r"$\DELTA F$", False),
    ("plain text", True),
    ("k_B T", True),
    ("$x^2", True),          # odd number of $ -> plain text
])
def test_check_mathtext(text, expected):
    assert check_mathtext(text) is expected


# ---------------------------------------------------------------------------
# legend order
# ---------------------------------------------------------------------------

def legend_texts(widgets, fit_layers=(), right_yaxis=True):
    fig = Figure()
    result = render_plot(
        fig=fig, ax=fig.add_subplot(111), dataset_widgets=widgets,
        fit_layers=list(fit_layers), annotations=[],
        style_settings=dict(DEFAULT_STYLE_SETTINGS),
        axis_settings={"right_yaxis": right_yaxis},
        legend_pos=None, pct_label_positions=[],
    )
    return [t.get_text() for t in result["legend"].get_texts()]


class TestLegendOrder:
    def test_right_axis_series_first_in_order(self, ds):
        right = FakeDatasetWidget(ds, base_cfg(label="right", use_right_yaxis=True))
        left = FakeDatasetWidget(ds, base_cfg(label="left"))
        assert legend_texts([right, left]) == ["right", "left"]
        assert legend_texts([left, right]) == ["left", "right"]

    def test_errorbars_keep_order_without_duplicates(self, ds):
        widgets = [
            FakeDatasetWidget(ds, base_cfg(label="a", dycol=4, use_right_yaxis=True)),
            FakeDatasetWidget(ds, base_cfg(label="b", dycol=4, error_style="Both")),
            FakeDatasetWidget(ds, base_cfg(label="c", use_right_yaxis=True)),
        ]
        assert legend_texts(widgets) == ["a", "b", "c"]

    @pytest.mark.parametrize("norm", ["count", "probability"])
    def test_histogram_keeps_its_place(self, ds, norm):
        hist = FakeDatasetWidget(ds, base_cfg(
            label="hist", hist_mode=True, hcol=1, hist_bins="auto",
            hist_nbins=5, hist_norm=norm))
        line = FakeDatasetWidget(ds, base_cfg(label="line"))
        assert legend_texts([hist, line], right_yaxis=False) == ["hist", "line"]

    def test_fit_layers_after_series(self, ds):
        right = FakeDatasetWidget(ds, base_cfg(label="right", use_right_yaxis=True))
        left = FakeDatasetWidget(ds, base_cfg(label="left"))
        fit = SimpleNamespace(visible=True, x=[0, 1], y=[0, 1], linestyle="--",
                              linewidth=1.0, color="#000000", label="fit")
        assert legend_texts([left, right], [fit]) == ["left", "right", "fit"]


# ---------------------------------------------------------------------------
# axis colors
# ---------------------------------------------------------------------------

def render_axes(widgets, style=None, **axis_settings):
    fig = Figure()
    ax = fig.add_subplot(111)
    result = render_plot(
        fig=fig, ax=ax, dataset_widgets=widgets, fit_layers=[], annotations=[],
        style_settings={**DEFAULT_STYLE_SETTINGS, "minor_y": 2, **(style or {})},
        axis_settings={"right_yaxis": True, "yl": "L", "right_ylabel": "R",
                       **axis_settings},
        legend_pos=None, pct_label_positions=[],
    )
    fig.canvas.draw()
    return ax, result["ax2"]


def axis_colors(axes, side):
    """Set of colors used by the label, ticks, tick labels and spine."""
    ticks = axes.yaxis.get_major_ticks() + axes.yaxis.get_minor_ticks()
    line = "tick2line" if side == "right" else "tick1line"
    label = "label2" if side == "right" else "label1"
    artists = [getattr(t, line) for t in ticks] + [getattr(t, label) for t in ticks]
    colors = {matplotlib.colors.to_hex(a.get_color()) for a in artists}
    colors.add(matplotlib.colors.to_hex(axes.yaxis.label.get_color()))
    colors.add(matplotlib.colors.to_hex(axes.spines[side].get_edgecolor()))
    return colors


class TestAxisColors:
    @pytest.fixture
    def widgets(self, ds):
        return [
            FakeDatasetWidget(ds, base_cfg(color="#111111")),
            FakeDatasetWidget(ds, base_cfg(color="#ff0000", use_right_yaxis=True)),
            FakeDatasetWidget(ds, base_cfg(color="#00ff00", use_right_yaxis=True)),
        ]

    def test_default_is_unchanged(self, widgets):
        ax, ax2 = render_axes(widgets)
        assert axis_colors(ax, "left") == {"#000000"}
        assert axis_colors(ax2, "right") == {"#000000"}

    def test_right_axis_follows_first_series(self, widgets):
        ax, ax2 = render_axes(widgets, right_axis_auto_color=True)
        assert axis_colors(ax2, "right") == {"#ff0000"}
        assert axis_colors(ax, "left") == {"#000000"}
        # ax is drawn above ax2, so its right spine is the visible one
        assert matplotlib.colors.to_hex(ax.spines["right"].get_edgecolor()) == "#ff0000"

        _, ax2 = render_axes(widgets[::-1], right_axis_auto_color=True)
        assert axis_colors(ax2, "right") == {"#00ff00"}

    def test_hidden_series_is_ignored(self, widgets):
        widgets[1]._cfg["visible"] = False
        _, ax2 = render_axes(widgets, right_axis_auto_color=True)
        assert axis_colors(ax2, "right") == {"#00ff00"}

    def test_left_axis_follows_series(self, widgets):
        ax, ax2 = render_axes(widgets, left_axis_auto_color=True)
        assert axis_colors(ax, "left") == {"#111111"}
        assert axis_colors(ax2, "right") == {"#000000"}

    def test_manual_color_wins(self, widgets):
        _, ax2 = render_axes(widgets, right_axis_auto_color=True,
                             right_axis_color="#0000ff")
        assert axis_colors(ax2, "right") == {"#0000ff"}

    def test_auto_without_series_keeps_default(self, widgets):
        _, ax2 = render_axes(widgets[:1], right_axis_auto_color=True)
        assert axis_colors(ax2, "right") == {"#000000"}


# ---------------------------------------------------------------------------
# right y-axis ticks
# ---------------------------------------------------------------------------

class TestRightAxisTicks:
    STYLE = {"major_y_right": 5.0, "minor_y_right": 4}

    @pytest.fixture
    def widgets(self, ds):
        return [
            FakeDatasetWidget(ds, base_cfg(color="#111111")),
            FakeDatasetWidget(ds, base_cfg(color="#ff0000", use_right_yaxis=True)),
        ]

    def test_spacing_applied_to_right_axis_only(self, widgets):
        ax, ax2 = render_axes(widgets, self.STYLE)
        assert isinstance(ax2.yaxis.get_major_locator(), MultipleLocator)
        assert np.diff(ax2.get_yticks()) == pytest.approx(5.0)
        assert isinstance(ax2.yaxis.get_minor_locator(), AutoMinorLocator)
        minor = ax2.get_yticks(minor=True)
        assert np.diff(minor).min() == pytest.approx(5.0 / 4)
        assert not isinstance(ax.yaxis.get_major_locator(), MultipleLocator)

    def test_default_keeps_automatic_ticks(self, widgets):
        _, ax2 = render_axes(widgets, {"major_y": 5.0})
        assert not isinstance(ax2.yaxis.get_major_locator(), MultipleLocator)
        assert len(ax2.get_yticks(minor=True)) == 0

    def test_log_scale_ignores_spacing(self, widgets):
        _, ax2 = render_axes(widgets, self.STYLE, logy_right=True)
        assert isinstance(ax2.yaxis.get_major_locator(), LogLocator)
        assert isinstance(ax2.yaxis.get_minor_locator(), LogLocator)

    def test_minor_ticks_keep_axis_color(self, widgets):
        _, ax2 = render_axes(widgets, self.STYLE, right_axis_auto_color=True)
        assert len(ax2.yaxis.get_minor_ticks()) > 0
        assert axis_colors(ax2, "right") == {"#ff0000"}

    @pytest.mark.parametrize("theme", ["default", "ggplot", "bmh",
                                       "seaborn-v0_8-darkgrid",
                                       "seaborn-v0_8-whitegrid"])
    def test_theme_grid_only_on_left_axis(self, widgets, theme):
        with matplotlib.style.context(theme, after_reset=True):
            ax, ax2 = render_axes(widgets, self.STYLE)
        right = ax2.yaxis.get_major_ticks() + ax2.yaxis.get_minor_ticks()
        assert not any(t.gridline.get_visible() for t in right)
        assert all(t.gridline.get_visible() for t in ax.yaxis.get_major_ticks())

    def test_no_grid_on_right_axis(self, widgets):
        _, ax2 = render_axes(widgets, {**self.STYLE, "grid_minor": True})
        ticks = ax2.yaxis.get_major_ticks() + ax2.yaxis.get_minor_ticks()
        assert not any(t.gridline.get_visible() for t in ticks)
