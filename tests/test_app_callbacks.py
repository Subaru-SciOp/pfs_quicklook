import pickle
import re
import runpy
import threading
import time
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

pytest.importorskip("lsst.daf.butler")

import holoviews as hv
import panel as pn
from bokeh.document import Document
from panel.io.state import set_curdoc
from panel.theme.fast import FastDefaultTheme

import quicklook_core as qc
from bokeh.models import GlyphRenderer, HoverTool, LinearAxis
from fiber_marks import (
    MARK_OFFSET,
    MAX_LABELLED_FIBERS,
    MAX_MARKED_FIBERS,
    thin_traces,
)

APP = Path(__file__).resolve().parents[1] / "app.py"
BASE = "u/obsproc/s26b/20261029a"
DATE = "2026-11-19"

VISIT, OTHER_VISIT = 100001, 100002
CONFIG_FIBERS = [1, 2, 3, 4]
OB_CODES = {1: "eng", 2: "star", 3: "galaxy", 4: "galaxy"}
# Per fiber: filter names, and the AB magnitude of each slot (total, psf flux)
FILTERS = {
    1: [],
    2: ["g_ps1", "r_ps1"],
    3: ["g_gaia", "bp_gaia", "rp_gaia"],
    4: ["i_ps1"],
}
TOTAL_MAGS = {1: [], 2: [20.0, 21.0], 3: [np.nan] * 3, 4: [np.nan]}
PSF_MAGS = {1: [], 2: [np.nan, np.nan], 3: [18.0, 19.0, 17.0], 4: [np.nan]}
TABLE_MAGS = {
    1: [np.nan, np.nan, np.nan],
    2: [20.0, 21.0, np.nan],
    3: [19.0, 18.0, 17.0],
    4: [np.nan, np.nan, np.nan],
}
MERGED_FIBERS = [2, 3, 4]
N_PIXELS = 20
PLOT_BUTTONS = ("btn_plot_2d", "btn_plot_1d", "btn_plot_1d_image")


def mag_to_flux(mags):
    """Flux in nJy of AB magnitudes, NaN for NaN"""
    return [10 ** ((31.4 - m) / 2.5) for m in mags]


class FakePfsConfig:
    pfsDesignId = 0x1234
    raBoresight = 150.0
    decBoresight = 2.0
    posAng = 0.0
    arms = "brn"
    designName = "test design"

    def __init__(self, fiber_ids=CONFIG_FIBERS):
        n = len(fiber_ids)
        self.fiberId = np.array(fiber_ids, dtype=np.int32)
        self.objId = np.array([1000 + f for f in fiber_ids], dtype=np.int64)
        self.obCode = np.array([OB_CODES[f] for f in fiber_ids])
        self.ra = np.full(n, 150.0)
        self.dec = np.full(n, 2.0)
        self.catId = np.ones(n, dtype=np.int32)
        self.targetType = np.ones(n, dtype=np.int32)
        self.fiberStatus = np.ones(n, dtype=np.int32)
        self.proposalId = np.array(["S26B-000"] * n)
        self.filterNames = [FILTERS[f] for f in fiber_ids]
        self.totalFlux = [mag_to_flux(TOTAL_MAGS[f]) for f in fiber_ids]
        self.psfFlux = [mag_to_flux(PSF_MAGS[f]) for f in fiber_ids]
        self.fiberFlux = [[np.nan] * len(FILTERS[f]) for f in fiber_ids]

    def select(self, fiberId):
        return FakePfsConfig([f for f in self.fiberId if f == fiberId])


class FakePfsMerged:
    flags = SimpleNamespace(get=lambda *names: 0)

    def __init__(self, fiber_ids=MERGED_FIBERS):
        n = len(fiber_ids)
        self.fiberId = np.array(fiber_ids, dtype=np.int32)
        self.wavelength = np.tile(np.linspace(400.0, 401.9, N_PIXELS), (n, 1))
        self.flux = np.arange(n * N_PIXELS, dtype=np.float32).reshape(n, N_PIXELS)
        self.variance = np.ones((n, N_PIXELS), dtype=np.float32)
        self.mask = np.zeros((n, N_PIXELS), dtype=np.int32)

    def select(self, pfsConfig, fiberId):
        return FakePfsMerged([f for f in self.fiberId if f == fiberId])


class RecordedToasts:
    def __init__(self):
        self.shown = []

    def __getattr__(self, kind):
        return lambda message, **kwargs: self.shown.append((kind, message))


@pytest.fixture
def butlers(registry):
    registry.datasets.update(pfsConfig=FakePfsConfig, pfsMerged=FakePfsMerged)
    return registry


@pytest.fixture
def app(monkeypatch, butlers):
    # MagicMock invents every attribute, so the one app.py tests for must be absent
    session_context = MagicMock()
    del session_context.app_state
    doc = Document()
    doc._session_context = weakref.ref(session_context)

    toasts = RecordedToasts()
    with set_curdoc(doc):
        ns = runpy.run_path(str(APP))
        monkeypatch.setattr(
            type(pn.state), "notifications", property(lambda self: toasts)
        )
        ns["visit_mc"].options = [VISIT, OTHER_VISIT]
        yield SimpleNamespace(ns=ns, doc=doc, toasts=toasts.shown, registry=butlers)


def load(app, visit):
    app.ns["visit_mc"].value = [visit]
    app.ns["load_data_callback"]()


def plot_buttons_disabled(app):
    return [app.ns[name].disabled for name in PLOT_BUTTONS]


def select_fibers(app, fiber_ids):
    app.ns["fibers_mc"].value = fiber_ids


def test_load_visit_shows_the_table_and_enables_the_plot_buttons(app):
    load(app, VISIT)

    assert app.toasts[-1] == ("success", f"Visit {VISIT} loaded successfully")
    assert plot_buttons_disabled(app) == [False, False, False]
    assert len(app.ns["pane_pfsconfig"].objects) == 2


def test_a_failed_load_leaves_no_visit_loaded(app, butlers):
    load(app, VISIT)
    butlers.unreadable[OTHER_VISIT] = LookupError("cannot be read")

    load(app, OTHER_VISIT)

    assert app.toasts[-1][0] == "error"
    assert plot_buttons_disabled(app) == [True, True, True]
    assert app.ns["pane_pfsconfig"].objects == []
    assert app.ns["obcode_mc"].options == []

    app.ns["plot_1d_image_callback"]()
    assert app.toasts[-1] == ("warning", "Load data first.")


def test_load_visit_leaves_no_butler_open(app, butlers):
    # A live Butler holds a registry connection (#116, #142).
    load(app, VISIT)

    assert butlers.open_butlers == 0


def test_a_failed_load_leaves_no_butler_open(app, butlers):
    butlers.unreadable[VISIT] = LookupError("cannot be read")

    load(app, VISIT)

    assert butlers.open_butlers == 0


@pytest.mark.parametrize("callback", ["plot_1d_callback", "plot_1d_image_callback"])
def test_a_1d_plot_leaves_no_butler_open(app, butlers, callback):
    load(app, VISIT)
    select_fibers(app, [2])

    app.ns[callback]()

    assert butlers.open_butlers == 0


def test_load_visit_offers_the_fibers_of_the_visit(app):
    load(app, VISIT)

    assert app.ns["fibers_mc"].options == CONFIG_FIBERS


def test_target_table_shows_the_magnitudes_and_hides_the_empty_bands(app):
    load(app, VISIT)

    table = app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0]

    shown = table.value.set_index("fiberId")
    for fiber, mags in TABLE_MAGS.items():
        assert shown.loc[fiber, ["mag_g", "mag_r", "mag_i"]].to_numpy(
            dtype=float
        ) == pytest.approx(mags, nan_ok=True)
    assert shown[["mag_z", "mag_y"]].isna().all().all()
    assert table.titles["mag_g"] == "g"
    assert table.groups == {"AB mag": [f"mag_{b}" for b in "grizy"]}
    assert sorted(table.hidden_columns) == ["mag_y", "mag_z"]


def test_target_table_prints_the_fiber_id_without_a_thousands_separator(app):
    load(app, VISIT)

    table = app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0]

    assert table.formatters["fiberId"].format == "0"


def test_magnitude_columns_filter_by_limit_and_keep_empty_cells_last(app):
    load(app, VISIT)

    table = app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0]
    sent = table.get_root()  # the model that goes to the browser

    assert sent.configuration["columnDefaults"]["sorterParams"] == {
        "alignEmptyValues": "bottom"
    }
    group = next(c for c in sent.configuration["columns"] if c.get("title") == "AB mag")
    assert [c["field"] for c in group["columns"]] == [f"mag_{b}" for b in "grizy"]
    for column in group["columns"]:
        assert column["headerFilter"] == "number"
        assert column["headerFilterFunc"] == "<="
    assert all(table.formatters[f"mag_{b}"].nan_format == "" for b in "grizy")


def test_names_with_no_band_are_logged_once_per_frame():
    from loguru import logger

    config = FakePfsConfig()
    config.filterNames = [["u_sdss", "none"], ["u_sdss"], ["nan"], []]
    messages = []
    sink = logger.add(messages.append, level="WARNING")
    try:
        frame = qc.create_pfsconfig_dataframe(config)
    finally:
        logger.remove(sink)

    assert len(messages) == 1 and "u_sdss" in messages[0]
    assert frame[[f"mag_{b}" for b in "grizy"]].isna().all().all()


def selection(app):
    """The selected OB codes, fibers, and fibers of the checked table rows."""
    table = app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0]
    return (
        app.ns["obcode_mc"].value,
        app.ns["fibers_mc"].value,
        table.value.iloc[table.selection]["fiberId"].tolist(),
    )


def check_table_rows(app, rows):
    app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0].selection = rows


def test_choosing_an_ob_code_selects_its_fibers_and_table_rows(app):
    load(app, VISIT)

    app.ns["obcode_mc"].value = ["galaxy"]

    assert selection(app) == (["galaxy"], [3, 4], [3, 4])


def test_choosing_fibers_selects_their_ob_codes_and_table_rows(app):
    load(app, VISIT)

    select_fibers(app, [2, 3])

    assert selection(app) == (["galaxy", "star"], [2, 3], [2, 3])


def test_checking_table_rows_selects_their_fibers_and_ob_codes(app):
    load(app, VISIT)

    check_table_rows(app, [0, 3])

    assert selection(app) == (["eng", "galaxy"], [1, 4], [1, 4])


def test_unchecking_every_table_row_clears_the_selection(app):
    load(app, VISIT)
    check_table_rows(app, [1])

    check_table_rows(app, [])

    assert selection(app) == ([], [], [])


def test_clear_selection_clears_ob_codes_fibers_and_table_rows(app):
    load(app, VISIT)
    select_fibers(app, [2, 3])

    app.ns["clear_selection_callback"]()

    assert selection(app) == ([], [], [])
    assert app.toasts[-1] == ("info", "Selection cleared")


def test_a_newly_loaded_visit_has_no_selection(app):
    load(app, VISIT)
    select_fibers(app, [2, 3])

    load(app, OTHER_VISIT)

    assert selection(app) == ([], [], [])


def test_reset_forgets_the_visit_and_offers_every_fiber_again(app):
    load(app, VISIT)
    select_fibers(app, [2, 3])

    app.ns["reset_app"]()

    assert app.ns["pane_pfsconfig"].objects == []
    assert app.ns["obcode_mc"].value == []
    assert app.ns["obcode_mc"].options == []
    assert app.ns["fibers_mc"].value == []
    assert app.ns["fibers_mc"].options == list(range(1, 2605))
    assert plot_buttons_disabled(app) == [True, True, True]


def test_the_selection_sync_survives_an_update_that_raises(app):
    load(app, VISIT)

    with pytest.raises(RuntimeError):
        with app.ns["syncing_selection"]():
            raise RuntimeError("a widget update failed")
    select_fibers(app, [2])

    assert selection(app) == (["star"], [2], [2])


def test_a_chosen_fiber_does_not_pull_in_the_other_fibers_of_its_ob_code(app):
    load(app, VISIT)

    select_fibers(app, [3])

    assert selection(app) == (["galaxy"], [3], [3])


def test_a_selection_from_another_thread_syncs_during_an_app_update(app):
    load(app, VISIT)

    def choose_a_fiber():
        with set_curdoc(app.doc):
            select_fibers(app, [2])

    with app.ns["syncing_selection"]():
        thread = threading.Thread(target=choose_a_fiber)
        thread.start()
        thread.join()

    assert selection(app) == (["star"], [2], [2])


def test_the_table_of_a_replaced_visit_no_longer_changes_the_selection(app):
    load(app, VISIT)
    replaced_table = app.ns["pane_pfsconfig"].select(pn.widgets.Tabulator)[0]
    load(app, OTHER_VISIT)

    replaced_table.selection = [0]

    assert selection(app) == ([], [], [])


def test_1d_spectra_plots_the_fibers_that_have_a_spectrum(app):
    load(app, VISIT)
    select_fibers(app, [1, 2])

    app.ns["plot_1d_callback"]()

    figure = app.ns["pane_1d"].objects[-1].object
    assert [item.label.value for item in figure.legend.items] == ["fid=2"]
    assert [kind for kind, _ in app.toasts[-2:]] == ["warning", "success"]
    assert app.toasts[-2] == (
        "warning",
        "No spectrum in pfsMerged, not plotted: fiber 1",
    )


def test_1d_spectra_hide_the_tooltip_while_dragging(app):
    load(app, VISIT)
    select_fibers(app, [2, 3])
    app.ns["plot_1d_callback"]()

    app.ns["bin_1d_sel"].value = 2

    figure = app.ns["pane_1d"].objects[-1].object
    assert hides_the_tooltip_while_dragging(figure)


def test_1d_spectra_reads_only_pfsmerged_from_the_butler(app, butlers):
    load(app, VISIT)
    select_fibers(app, [2])
    butlers.read.clear()

    app.ns["plot_1d_callback"]()

    assert butlers.read == ["pfsMerged"]


def test_1d_spectra_fails_when_no_selected_fiber_has_a_spectrum(butlers):
    with pytest.raises(ValueError):
        qc.build_1d_bokeh_figure_single_visit(
            "datastore", BASE, VISIT, FakePfsConfig(), [1]
        )


def hover_arrows(panel):
    """Return ``show_arrow`` of the hover tool of each plot in a panel."""
    return [
        tool.show_arrow
        for pane in panel.select(pn.pane.HoloViews)
        for tool in hv.render(pane.object).tools
        if isinstance(tool, HoverTool)
    ]


def test_the_1d_image_tooltip_has_no_arrow_on_the_pointer(app):
    load(app, VISIT)

    app.ns["plot_1d_image_callback"]()

    assert hover_arrows(app.ns["pane_1d_image"]) == [False]


def rerendered_figures(panel):
    """Render each HoloViews plot of a panel, zoom it, and return its figure."""
    figures = []
    for pane in panel.select(pn.pane.HoloViews):
        plot = hv.renderer("bokeh").get_plot(pane.object)
        (ranges,) = [s for s in plot.streams if isinstance(s, hv.streams.RangeXY)]
        ranges.event(x_range=(1, 5), y_range=(1, 5))
        figures.append(plot.state)
    return figures


def hides_the_tooltip_while_dragging(figure):
    """Tell whether the page hides the hover tooltip during a drag on a figure.

    The figure must have one callback at the start and one at the end of a
    drag, both naming one class of <body>, and the page CSS must hide the
    hover tooltip under that class.
    """
    starts = figure.js_event_callbacks.get("panstart", [])
    ends = figure.js_event_callbacks.get("panend", [])
    if len(starts) != 1 or len(ends) != 1:
        return False
    found = [
        re.findall(r'document\.body\.classList\.\w+\("([\w-]+)"', cb.code)
        for cb in starts + ends
    ]
    if not all(found) or len({name for names in found for name in names}) != 1:
        return False
    rule = (
        rf"body\.{found[0][0]} \.bk-Tooltip\.bk-non-interactive"
        r" \{\s*visibility: hidden;"
    )
    return any(re.search(rule, css) for css in pn.config.raw_css)


def test_the_1d_image_hides_its_tooltip_while_dragging(app):
    load(app, VISIT)

    app.ns["plot_1d_image_callback"]()

    figures = rerendered_figures(app.ns["pane_1d_image"])
    assert len(figures) == 1
    assert all(hides_the_tooltip_while_dragging(figure) for figure in figures)


def test_the_page_moves_the_arrowless_tooltips_away_from_the_pointer(app):
    (rule,) = [css for css in pn.config.raw_css if ".bk-Tooltip" in css]

    assert ":not(.bk-show-arrow)" in rule
    assert "--tooltip-arrow-width: 32px" in rule
    assert "--tooltip-arrow-height: 32px" in rule


def test_a_failed_1d_image_is_reported_as_an_error(app, butlers):
    load(app, VISIT)
    butlers.unreadable[VISIT] = LookupError("cannot be read")

    app.ns["plot_1d_image_callback"]()

    assert app.toasts[-1][0] == "error"
    assert "Error" in app.ns["status_text"].object


def add_visits(app, datastore, *visits):
    for visit in visits:
        (datastore / BASE / str(visit)).mkdir(parents=True)
        app.registry.observe(visit, f"{DATE}T04:50:00")


def use_datastore(app, datastore):
    app.ns["get_session_state"]()["config"].update(
        datastore=str(datastore), base_collection=BASE, obsdate_utc=DATE
    )


def discover(app, datastore):
    use_datastore(app, datastore)
    app.ns["start_visit_discovery"]()
    deadline = time.monotonic() + 10
    while not app.doc.session_callbacks:
        assert time.monotonic() < deadline, "the discovery handed nothing over"
        time.sleep(0.01)
    for scheduled in app.doc.session_callbacks:
        scheduled.callback()


def test_the_first_discovery_fills_the_visit_list(app, tmp_path):
    app.ns["visit_mc"].options = []
    add_visits(app, tmp_path, VISIT, OTHER_VISIT)

    discover(app, tmp_path)

    assert app.ns["visit_mc"].options == [OTHER_VISIT, VISIT]
    assert app.ns["visit_mc"].placeholder == "Select a visit..."
    assert not app.ns["visit_mc"].disabled
    assert app.toasts == [("success", "Found 2 visits")]


def test_a_refresh_announces_new_visits_and_keeps_the_selection(app, tmp_path):
    app.ns["visit_mc"].value = [VISIT]
    add_visits(app, tmp_path, VISIT, OTHER_VISIT, 100003)

    discover(app, tmp_path)

    assert app.ns["visit_mc"].options == [100003, OTHER_VISIT, VISIT]
    assert app.ns["visit_mc"].value == [VISIT]
    assert app.toasts == [("success", "Found 1 new visit(s) (total: 3)")]


def test_a_refresh_without_new_visits_shows_no_toast(app, tmp_path):
    add_visits(app, tmp_path, VISIT, OTHER_VISIT)

    discover(app, tmp_path)

    assert app.ns["visit_mc"].options == [OTHER_VISIT, VISIT]
    assert app.toasts == []


def test_a_refresh_clears_a_selection_that_is_no_longer_listed(app, tmp_path):
    app.ns["visit_mc"].value = [VISIT]
    add_visits(app, tmp_path, OTHER_VISIT)

    discover(app, tmp_path)

    assert app.ns["visit_mc"].options == [OTHER_VISIT]
    assert app.ns["visit_mc"].value == []


def test_a_date_without_visits_empties_the_list(app, tmp_path):
    app.ns["visit_mc"].value = [VISIT]
    (tmp_path / BASE).mkdir(parents=True)

    discover(app, tmp_path)

    assert app.ns["visit_mc"].options == []
    assert app.ns["visit_mc"].value == []
    assert app.ns["visit_mc"].placeholder == "No visits found"
    assert app.toasts == [("warning", "No visits found for the specified date")]


def test_a_failed_visit_refresh_keeps_the_list_and_the_selection(app, tmp_path):
    base = tmp_path / BASE
    base.parent.mkdir(parents=True)
    base.write_text("a file where the base collection directory should be")
    app.ns["visit_mc"].value = [VISIT]

    discover(app, tmp_path)

    assert app.toasts[-1][0] == "error"
    assert app.ns["visit_mc"].options == [VISIT, OTHER_VISIT]
    assert app.ns["visit_mc"].value == [VISIT]
    assert app.ns["visit_mc"].placeholder == "Error loading visits"


def test_a_registry_outage_keeps_the_list_and_the_selection(app, tmp_path):
    add_visits(app, tmp_path, VISIT, OTHER_VISIT, 100003)
    app.registry.reachable = False
    app.ns["visit_mc"].value = [VISIT]

    discover(app, tmp_path)

    assert app.toasts[-1][0] == "error"
    assert app.ns["visit_mc"].options == [VISIT, OTHER_VISIT]
    assert app.ns["visit_mc"].value == [VISIT]


def test_a_refresh_does_not_start_while_a_discovery_runs(app, tmp_path, monkeypatch):
    started, release, calls = threading.Event(), threading.Event(), []

    def slow_discover_visits(*args, **kwargs):
        calls.append(args)
        started.set()
        release.wait(timeout=10)
        return []

    app_globals = app.ns["trigger_visit_refresh"].__globals__
    monkeypatch.setitem(app_globals, "discover_visits", slow_discover_visits)
    use_datastore(app, tmp_path)

    app.ns["trigger_visit_refresh"]()
    assert started.wait(timeout=10)
    app.ns["trigger_visit_refresh"]()
    release.set()

    assert len(calls) == 1
    assert app.toasts == [("info", "Updating visit list...")]


def test_a_discovery_that_outlives_its_session_hands_nothing_over(app):
    def session(event):
        pass

    ended = Document()
    ended.on_change(session)
    ended.destroy(session)
    delivered = []

    app.ns["discover_visits_in_thread"](
        ended,
        lambda *config: [VISIT],
        lambda visits, error: delivered.append((visits, error)),
        "datastore",
        BASE,
        DATE,
    )

    assert delivered == []


MISSING = "missing"
NO_RED_NIR_MEDIUM_RED = "_Note: Red, NIR, Medium-Red arm(s) not available for this visit_"


def arm_result(spectrograph, arm, problem=None):
    if problem == MISSING:
        return qc.MissingArm(spectrograph, arm)
    if problem is not None:
        return qc.FailedArm(spectrograph, arm, problem)
    array = np.arange(64, dtype=np.float32).reshape(8, 8)
    return qc.ArmImage(
        spectrograph,
        arm,
        array,
        qc.compute_display_stats(array),
        traces=arm_traces(spectrograph),
    )


def arm_traces(spectrograph):
    """Traces of fibers 1 to 150 of a spectrograph, 6 pixels apart in x.

    The fibers of spectrograph ``s`` are numbered from ``(s - 1) * 1000 + 1``.
    """
    first = (spectrograph - 1) * 1000 + 1
    fiber_ids = np.arange(first, first + 150)
    x_centers = np.tile(6.0 * np.arange(150)[:, None], (1, 8))
    return thin_traces(fiber_ids, x_centers)


def show_2d(app, monkeypatch, arms_by_spectrograph, fibers=()):
    """Run Show 2D Images with canned arm results.

    ``arms_by_spectrograph`` maps a spectrograph to ``{arm: problem}``. The
    problem is None for an arm with an image, MISSING for an arm without
    data, or an error message. ``fibers`` are selected after the visit is
    loaded and before the images are shown.
    """
    results = [
        arm_result(spectrograph, arm, problem)
        for spectrograph, arms in arms_by_spectrograph.items()
        for arm, problem in arms.items()
    ]
    requested = {}

    def fake_build(**kwargs):
        requested.update(kwargs)
        app.ns["tabs"].active = 0
        return results

    monkeypatch.setitem(
        app.ns["plot_2d_callback"].__globals__,
        "build_2d_arrays_multi_spectrograph",
        fake_build,
    )
    load(app, VISIT)
    if fibers:
        select_fibers(app, list(fibers))
    app.toasts.clear()
    app.ns["spectro_cbg"].value = list(arms_by_spectrograph)
    app.ns["plot_2d_callback"]()
    return requested


def shown_2d(app):
    """Map each spectrograph tab to (image titles in order, note texts)."""
    spectrograph_tabs = app.ns["pane_2d"].select(pn.Tabs)[0]
    return {
        name: (
            [hv.render(pane.object).title.text for pane in tab.select(pn.pane.HoloViews)],
            [note.object for note in tab.select(pn.pane.Markdown)],
        )
        for name, tab in zip(spectrograph_tabs._names, spectrograph_tabs.objects)
    }


def test_2d_images_show_the_arms_of_a_red_visit_and_name_the_missing_arm(
    app, monkeypatch
):
    requested = show_2d(
        app, monkeypatch, {1: {"b": None, "r": None, "n": None, "m": MISSING}}
    )

    assert shown_2d(app) == {
        "SM1": (
            ["Blue (b1)", "Red (r1)", "NIR (n1)"],
            ["_Note: Medium-Red arm(s) not available for this visit_"],
        )
    }
    assert app.toasts == [("success", "2D plot created for 1 spectrograph(s)")]
    assert requested["spectrographs"] == [1]
    assert requested["arms"] == ["b", "r", "n", "m"]
    assert sorted(app.ns["get_session_state"]()["color_mappers"]["2d"]) == [
        "b1",
        "n1",
        "r1",
    ]


def test_2d_images_put_the_medium_red_arm_between_blue_and_nir(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None, "r": MISSING, "n": None, "m": None}})

    assert shown_2d(app) == {
        "SM1": (
            ["Blue (b1)", "Medium-Red (m1)", "NIR (n1)"],
            ["_Note: Red arm(s) not available for this visit_"],
        )
    }


def test_2d_images_put_the_medium_red_arm_last_next_to_a_red_arm(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None, "r": None, "n": None, "m": None}})

    assert shown_2d(app) == {
        "SM1": (["Blue (b1)", "Red (r1)", "NIR (n1)", "Medium-Red (m1)"], [])
    }


def test_2d_images_report_an_arm_that_failed_below_the_other_arms(app, monkeypatch):
    show_2d(
        app,
        monkeypatch,
        {1: {"b": None, "r": None, "n": "disk on fire", "m": MISSING}},
    )

    assert shown_2d(app) == {
        "SM1": (
            ["Blue (b1)", "Red (r1)"],
            [
                "_Note: Medium-Red arm(s) not available for this visit_\n\n"
                "_Error loading NIR: disk on fire_"
            ],
        )
    }


def test_2d_images_show_the_errors_of_a_spectrograph_without_any_image(
    app, monkeypatch
):
    requested = show_2d(
        app,
        monkeypatch,
        {
            1: {"b": None, "r": MISSING, "n": MISSING, "m": MISSING},
            2: {"b": MISSING, "r": MISSING, "n": MISSING, "m": MISSING},
            3: {"b": "disk on fire", "r": MISSING, "n": MISSING, "m": MISSING},
        },
    )

    assert shown_2d(app) == {
        "SM1": (["Blue (b1)"], [NO_RED_NIR_MEDIUM_RED]),
        "SM3": ([], [f"{NO_RED_NIR_MEDIUM_RED}\n\n_Error loading Blue: disk on fire_"]),
    }
    assert app.toasts == [
        (
            "warning",
            "2D plot created for 1 spectrograph(s). Failed: SM3 (see the tabs)",
        )
    ]
    assert app.ns["status_text"].object == (
        f"**2D plot created for visit {VISIT}. Failed: SM3**"
    )
    assert requested["spectrographs"] == [1, 2, 3]


def test_2d_images_show_the_errors_when_every_spectrograph_failed(app, monkeypatch):
    show_2d(
        app,
        monkeypatch,
        {
            1: {"b": "disk on fire", "r": MISSING, "n": MISSING, "m": MISSING},
            2: {"b": MISSING, "r": MISSING, "n": MISSING, "m": MISSING},
            3: {"b": "timeout", "r": "timeout", "n": MISSING, "m": MISSING},
        },
    )

    assert shown_2d(app) == {
        "SM1": ([], [f"{NO_RED_NIR_MEDIUM_RED}\n\n_Error loading Blue: disk on fire_"]),
        "SM3": (
            [],
            [
                "_Note: NIR, Medium-Red arm(s) not available for this visit_\n\n"
                "_Error loading Blue: timeout_\n\n_Error loading Red: timeout_"
            ],
        ),
    }
    assert app.ns["pane_2d"].select(pn.widgets.RadioButtonGroup) == []
    assert app.toasts == [
        ("error", "Failed to show 2D image: SM1, SM3 (see the tabs)")
    ]
    assert app.ns["status_text"].object == "**Error creating 2D plot. Failed: SM1, SM3**"
    assert app.ns["tabs"].active == 1


def test_2d_images_without_any_image_are_an_error(app, monkeypatch):
    show_2d(
        app,
        monkeypatch,
        {1: {"b": MISSING, "r": MISSING, "n": MISSING, "m": MISSING}},
    )

    assert [kind for kind, _ in app.toasts] == ["error"]
    assert app.ns["pane_2d"].objects[0].object.startswith(
        "**Error:** No 2D plots were successfully created."
    )
    assert app.ns["status_text"].object == "**Error creating 2D plot**"


def test_2d_images_need_a_spectrograph(app, monkeypatch):
    show_2d(app, monkeypatch, {})

    assert app.toasts == [("warning", "Select at least one spectrograph.")]
    assert not app.ns["btn_plot_2d"].disabled


def test_2d_images_end_on_the_2d_tab_with_the_buttons_enabled(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None, "r": None, "n": None, "m": MISSING}})

    assert app.ns["tabs"].active == 1
    assert app.ns["status_text"].object == f"**2D plot created for visit {VISIT}**"
    assert plot_buttons_disabled(app) == [False, False, False]
    assert not app.ns["btn_load_data"].disabled


def test_2d_image_tooltips_have_no_arrow_on_the_pointer(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None, "r": None, "n": MISSING, "m": MISSING}})

    assert hover_arrows(app.ns["pane_2d"]) == [False, False]


def test_2d_images_hide_their_tooltips_while_dragging(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None, "r": None, "n": MISSING, "m": MISSING}})

    figures = rerendered_figures(app.ns["pane_2d"])
    assert len(figures) == 2
    assert all(hides_the_tooltip_while_dragging(figure) for figure in figures)


def test_2d_images_order_the_tabs_by_spectrograph_number(app, monkeypatch):
    requested = show_2d(
        app,
        monkeypatch,
        {
            3: {"b": None, "r": MISSING, "n": MISSING, "m": MISSING},
            1: {"b": None, "r": MISSING, "n": MISSING, "m": MISSING},
        },
    )

    assert list(shown_2d(app)) == ["SM1", "SM3"]
    assert requested["spectrographs"] == [1, 3]
    assert "- spectrographs: SM1, SM3\n" in app.ns["log_md"].object


def test_an_arm_without_a_dataset_is_missing(butlers):
    butlers.unreadable[VISIT] = qc.DatasetNotFoundError(
        "Dataset calexp could not be found"
    )

    result = qc._build_single_2d_array("datastore", BASE, VISIT, 1, "m")

    assert result == qc.MissingArm(1, "m")


def test_an_arm_that_cannot_be_built_has_failed(butlers):
    butlers.unreadable[VISIT] = RuntimeError("disk on fire")

    result = qc._build_single_2d_array("datastore", BASE, VISIT, 1, "b")

    assert result == qc.FailedArm(1, "b", "disk on fire")
    assert butlers.open_butlers == 0


class FakeDetectorMap:
    """Three fibers, stored out of fiber ID order, on a 200-row detector"""

    fiber_ids = np.array([30, 10, 20])
    x_centers = np.array([[300.0], [100.0], [200.0]]) + np.arange(200) / 100

    def getFiberId(self):
        return self.fiber_ids

    def getXCenter(self):
        return self.x_centers

    def getWavelength(self):
        return 600.0 + self.x_centers / 1000


class FakeSpectrumSet:
    @classmethod
    def fromPfsArm(cls, pfs_arm):
        return cls()

    def makeImage(self, dimensions, traces):
        return SimpleNamespace(array=np.ones((200, 400), dtype=np.float32))


class FakeExposureImage:
    def __init__(self):
        self.array = np.full((200, 400), 5.0, dtype=np.float32)

    def __isub__(self, other):
        self.array = self.array - other.array
        return self


@pytest.fixture
def arm_datasets(butlers, monkeypatch):
    """Datasets and pipeline steps that let the worker build one arm image"""
    monkeypatch.setattr(qc, "subtractSky1d", lambda pfs_arm, pfs_config, sky1d: None)
    monkeypatch.setattr(qc, "SpectrumSet", FakeSpectrumSet)
    butlers.datasets.update(
        calexp=lambda: SimpleNamespace(
            image=FakeExposureImage(), getDimensions=lambda: (400, 200)
        ),
        detectorMap=FakeDetectorMap,
        pfsArm=lambda: SimpleNamespace(flux=None, sky=None),
        sky1d=lambda: None,
        fiberProfiles=lambda: SimpleNamespace(
            makeFiberTracesFromDetectorMap=lambda det_map: None
        ),
    )
    return butlers


@pytest.mark.parametrize("overlay", [False, True])
def test_a_built_arm_carries_the_trace_centres_of_its_fibers(arm_datasets, overlay):
    result = qc._build_single_2d_array("datastore", BASE, VISIT, 1, "b", overlay)

    assert np.all(result.array == 4.0)
    assert (result.fiber_id_map is not None) == overlay
    traces = result.traces
    assert traces.fiber_ids.tolist() == [30, 10, 20]
    assert traces.rows.tolist() == [0, 64, 128, 192, 199]
    assert traces.x_centers[:, 0].tolist() == [300.0, 100.0, 200.0]
    assert traces.x_centers[1].tolist() == pytest.approx([100.0, 100.64, 101.28, 101.92, 101.99])
    assert arm_datasets.open_butlers == 0


def render_2d(app):
    """Render the 2D images and return their Bokeh figures by image title.

    Rendering runs the plot hooks, as showing the images in a browser does.
    """
    figures = {}
    for pane in app.ns["pane_2d"].select(pn.pane.HoloViews):
        figure = hv.render(pane.object)
        figures[figure.title.text] = figure
    return figures


def run_next_ticks(app):
    """Run the callbacks that the app scheduled for the document's next tick."""
    for scheduled in list(app.doc.session_callbacks):
        app.doc.remove_next_tick_callback(scheduled)
        scheduled.callback()


def marked(figure, spectrograph):
    """The fibers that the lines of a figure mark, two lines for each fiber."""
    renderer = figure.select_one({"name": "fiber_marks"})
    if renderer is None:
        return []
    xs = renderer.data_source.data["xs"]
    first = (spectrograph - 1) * 1000 + 1
    # The left line of fiber ``first + i`` starts at 6 i + 0.5 - MARK_OFFSET
    return [first + round((line[0] + MARK_OFFSET - 0.5) / 6.0) for line in xs[::2]]


def marks_by_arm(figures):
    return {
        title: marked(figure, int(title[-2]))
        for title, figure in figures.items()
    }


def show_marked_2d(app, monkeypatch, spectrographs=(1, 2), fibers=()):
    arms = {"b": None, "r": None}
    show_2d(app, monkeypatch, {s: dict(arms) for s in spectrographs}, fibers)
    return render_2d(app)


def test_fibers_chosen_after_the_images_are_shown_are_marked_in_their_spectrograph(
    app, monkeypatch
):
    figures = show_marked_2d(app, monkeypatch)

    select_fibers(app, [2, 1003])
    run_next_ticks(app)

    assert marks_by_arm(figures) == {
        "Blue (b1)": [2],
        "Red (r1)": [2],
        "Blue (b2)": [1003],
        "Red (r2)": [1003],
    }


def test_the_marks_are_two_lines_beside_each_trace(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    select_fibers(app, [3])
    run_next_ticks(app)

    data = figures["Blue (b1)"].select_one({"name": "fiber_marks"}).data_source.data
    # Fiber 3 has its trace at column 12, and a pixel spans [i, i + 1]
    assert [line.tolist() for line in data["xs"]] == [
        [12.5 - MARK_OFFSET, 12.5 - MARK_OFFSET],
        [12.5 + MARK_OFFSET, 12.5 + MARK_OFFSET],
    ]
    assert [line.tolist() for line in data["ys"]] == [[0.5, 7.5], [0.5, 7.5]]


def test_fibers_chosen_before_the_images_are_shown_are_marked_at_the_first_render(
    app, monkeypatch
):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,), fibers=[4])

    assert marks_by_arm(figures) == {"Blue (b1)": [4], "Red (r1)": [4]}


def test_clear_selection_removes_the_marks(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch)
    select_fibers(app, [2, 3])
    run_next_ticks(app)

    app.ns["clear_selection_callback"]()
    run_next_ticks(app)

    assert marks_by_arm(figures) == {title: [] for title in figures}


def test_choosing_an_ob_code_marks_its_fibers(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    app.ns["obcode_mc"].value = ["galaxy"]
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [3, 4], "Red (r1)": [3, 4]}


def test_checking_table_rows_marks_their_fibers(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    check_table_rows(app, [0, 3])
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [1, 4], "Red (r1)": [1, 4]}


def test_only_the_last_of_several_selection_changes_is_drawn(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    select_fibers(app, [1])
    select_fibers(app, [2])
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [2], "Red (r1)": [2]}


def test_a_selection_change_leaves_the_drawing_to_the_next_tick(app, monkeypatch):
    # Writing the sources of 12 images from the watcher fails under
    # --num-threads, see "Sessions and threads" in CLAUDE.md.
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    select_fibers(app, [2])

    assert marks_by_arm(figures) == {"Blue (b1)": [], "Red (r1)": []}
    run_next_ticks(app)
    assert marks_by_arm(figures) == {"Blue (b1)": [2], "Red (r1)": [2]}


def test_a_selection_change_in_an_ended_session_raises_nothing(app, monkeypatch):
    show_marked_2d(app, monkeypatch, spectrographs=(1,))

    def ended_session(callback):
        raise AttributeError("_session_callbacks")

    monkeypatch.setattr(app.doc, "add_next_tick_callback", ended_session)

    select_fibers(app, [2])

    assert app.ns["fibers_mc"].value == [2]


def marks_note(app):
    return app.ns["marks_note"].object


def test_too_many_fibers_switch_the_marks_off_and_say_so(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))
    select_fibers(app, [2])
    run_next_ticks(app)

    select_fibers(app, list(range(1, MAX_MARKED_FIBERS + 2)))
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [], "Red (r1)": []}
    assert marks_note(app) == (
        f"Fiber marks are off: {MAX_MARKED_FIBERS + 1} fibers selected "
        f"(limit {MAX_MARKED_FIBERS})."
    )


def test_the_marks_and_the_note_follow_a_selection_back_under_the_limit(
    app, monkeypatch
):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))
    select_fibers(app, list(range(1, MAX_MARKED_FIBERS + 2)))
    run_next_ticks(app)

    select_fibers(app, list(range(1, MAX_MARKED_FIBERS + 1)))
    run_next_ticks(app)

    assert marks_by_arm(figures)["Blue (b1)"] == list(range(1, MAX_MARKED_FIBERS + 1))
    assert marks_note(app) == ""


def test_a_selection_over_the_limit_before_the_images_are_shown_gets_no_marks(
    app, monkeypatch
):
    figures = show_marked_2d(
        app,
        monkeypatch,
        spectrographs=(1,),
        fibers=range(1, MAX_MARKED_FIBERS + 2),
    )

    assert marks_by_arm(figures) == {"Blue (b1)": [], "Red (r1)": []}
    assert "Fiber marks are off" in marks_note(app)
    header = app.ns["pane_2d"].objects[0]
    assert app.ns["marks_note"] in header.objects


def test_the_marks_do_not_change_the_hover_or_the_image():
    image = arm_result(1, "b")
    plain = hv.render(qc.create_arm_view(image))
    with_marks = hv.render(
        qc.create_arm_view(image, on_marks=lambda key, draw: draw([2]))
    )

    def hover_and_image(figure):
        hover = figure.select_one({"type": HoverTool})
        data = figure.select_one({"type": GlyphRenderer, "name": None}).data_source.data
        return hover, data["image"][0]

    plain_hover, plain_image = hover_and_image(plain)
    hover, shown = hover_and_image(with_marks)

    assert with_marks.select_one({"name": "fiber_marks"}) is not None
    assert hover.tooltips == plain_hover.tooltips
    assert [r.name for r in hover.renderers] == [r.name for r in plain_hover.renderers]
    assert with_marks.select_one({"name": "fiber_marks"}) not in hover.renderers
    np.testing.assert_array_equal(shown, plain_image)


def test_a_second_render_of_a_figure_keeps_the_data_of_its_marks(app, monkeypatch):
    show_2d(app, monkeypatch, {1: {"b": None}})
    plot = hv.renderer("bokeh").get_plot(app.ns["pane_2d"].select(pn.pane.HoloViews)[0].object)
    select_fibers(app, [2])
    run_next_ticks(app)

    plot.refresh()

    figure = plot.state
    assert len(figure.select({"name": "fiber_marks"})) == 1
    assert marked(figure, 1) == [2]


def test_showing_the_images_again_leaves_no_stale_marks_in_the_registry(
    app, monkeypatch
):
    show_marked_2d(app, monkeypatch, spectrographs=(1, 2))
    registry = app.ns["get_session_state"]()["fiber_marks"]["2d"]
    assert sorted(registry) == ["b1", "b2", "r1", "r2"]

    app.ns["spectro_cbg"].value = [1]
    app.ns["plot_2d_callback"]()
    render_2d(app)

    assert sorted(registry) == ["b1", "r1"]


def test_clearing_the_marks_of_one_group_keeps_the_other_group(app):
    state = app.ns["get_session_state"]()["fiber_marks"]
    state["2d"]["b1"] = state["1d_image"]["1d_image"] = lambda fiber_ids: None

    app.ns["clear_fiber_marks"]("2d")

    assert state == {"2d": {}, "1d_image": {"1d_image": state["1d_image"]["1d_image"]}}

    app.ns["clear_fiber_marks"]()

    assert state == {"2d": {}, "1d_image": {}}


def test_loading_a_visit_leaves_no_stale_marks_in_the_registry(app, monkeypatch):
    show_marked_2d(app, monkeypatch)

    load(app, OTHER_VISIT)

    assert app.ns["get_session_state"]()["fiber_marks"] == {"2d": {}, "1d_image": {}}


def test_reset_leaves_no_stale_marks_in_the_registry(app, monkeypatch):
    show_marked_2d(app, monkeypatch)

    app.ns["reset_app"]()

    assert app.ns["get_session_state"]()["fiber_marks"] == {"2d": {}, "1d_image": {}}


def test_marks_follow_a_selection_made_from_another_thread(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    def choose_a_fiber():
        with set_curdoc(app.doc):
            select_fibers(app, [2])

    thread = threading.Thread(target=choose_a_fiber)
    thread.start()
    thread.join()
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [2], "Red (r1)": [2]}


# --- Fiber marks on the 1D Image ---


def render_1d_image(app):
    """Render the 1D Image and return its Bokeh figure."""
    (pane,) = app.ns["pane_1d_image"].select(pn.pane.HoloViews)
    return hv.render(pane.object)


def ticks_1d_image(figure):
    """Map each tick of the fiber marks axis to its label, as the browser draws."""
    axis = figure.select_one({"name": "fiber_marks"})
    if axis is None:
        return {}
    labels = axis.major_label_overrides
    return {row: labels[row] for row in axis.ticker.ticks}


def show_marked_1d_image(app, fibers=()):
    load(app, VISIT)
    if fibers:
        select_fibers(app, list(fibers))
    app.ns["plot_1d_image_callback"]()
    return render_1d_image(app)


def test_the_1d_image_marks_the_fibers_selected_before_it_is_built(app):
    # pfsMerged holds fibers 2, 3 and 4 in rows 0, 1 and 2
    figure = show_marked_1d_image(app, fibers=[4, 2])

    assert ticks_1d_image(figure) == {0: "2", 2: "4"}


def test_the_marks_sit_at_the_right_edge_in_the_mark_color(app):
    figure = show_marked_1d_image(app, fibers=[3])

    axis = figure.select_one({"name": "fiber_marks"})
    assert isinstance(axis, LinearAxis)
    assert axis in figure.right
    assert axis.major_tick_line_color == qc.MARK_COLOR
    assert axis.major_label_text_color == qc.MARK_COLOR
    # The ticks point away from the image, and no axis line runs along it
    assert axis.major_tick_out > 0
    assert axis.major_tick_in == 0
    assert axis.axis_line_color is None


def test_the_page_theme_cannot_fade_the_ticks_of_the_marks(app):
    # The theme of the app's template draws axis ticks at half opacity
    figure = show_marked_1d_image(app, fibers=[3])
    page = Document()
    page.theme = FastDefaultTheme().bokeh_theme

    page.add_root(figure)

    axis = figure.select_one({"name": "fiber_marks"})
    faded = figure.yaxis[0].major_tick_line_alpha
    assert faded < 1
    assert axis.major_tick_line_alpha == qc.MARK_ALPHA > faded


def test_a_fiber_that_the_1d_image_does_not_hold_gets_no_mark(app):
    # Fiber 1 is in the design but has no spectrum in pfsMerged
    figure = show_marked_1d_image(app, fibers=[1, 3])

    assert ticks_1d_image(figure) == {1: "3"}


def test_the_1d_image_marks_follow_a_selection_change_on_the_next_tick(app):
    figure = show_marked_1d_image(app, fibers=[2])

    select_fibers(app, [3, 4])

    assert ticks_1d_image(figure) == {0: "2"}
    run_next_ticks(app)
    assert ticks_1d_image(figure) == {1: "3", 2: "4"}


def test_clear_selection_removes_the_1d_image_marks(app):
    figure = show_marked_1d_image(app, fibers=[2, 3])

    app.ns["clear_selection_callback"]()
    run_next_ticks(app)

    assert ticks_1d_image(figure) == {}


def test_the_1d_image_marks_survive_a_second_render_of_the_figure(app):
    show_marked_1d_image(app, fibers=[2])
    (pane,) = app.ns["pane_1d_image"].select(pn.pane.HoloViews)
    plot = hv.renderer("bokeh").get_plot(pane.object)
    select_fibers(app, [3])
    run_next_ticks(app)

    plot.refresh()

    assert len(plot.state.select({"name": "fiber_marks"})) == 1
    assert ticks_1d_image(plot.state) == {1: "3"}


def test_the_1d_image_keeps_room_for_the_labels_after_an_update(app):
    # HoloViews resets the border of the figure on every update
    show_marked_1d_image(app)
    (pane,) = app.ns["pane_1d_image"].select(pn.pane.HoloViews)
    plot = hv.renderer("bokeh").get_plot(pane.object)

    plot.refresh()
    select_fibers(app, [2, 3, 4])
    run_next_ticks(app)

    assert plot.state.min_border_right == qc.ROW_MARKS_BORDER


def test_more_than_the_limit_of_selected_fibers_give_no_ticks_and_a_note_in_both_tabs(
    app, monkeypatch
):
    show_marked_2d(app, monkeypatch, spectrographs=(1,))
    figure = show_marked_1d_image(app)
    select_fibers(app, [2])
    run_next_ticks(app)

    select_fibers(app, list(range(1, MAX_MARKED_FIBERS + 2)))
    run_next_ticks(app)

    note = (
        f"Fiber marks are off: {MAX_MARKED_FIBERS + 1} fibers selected "
        f"(limit {MAX_MARKED_FIBERS})."
    )
    assert ticks_1d_image(figure) == {}
    assert app.ns["marks_note"].object == note
    assert app.ns["marks_note_1d_image"].object == note
    header = app.ns["pane_1d_image"].objects[0]
    assert app.ns["marks_note_1d_image"] in header.objects


def test_the_1d_image_note_is_set_when_it_is_built_over_the_limit(app):
    show_marked_1d_image(app, fibers=range(1, MAX_MARKED_FIBERS + 2))

    assert "Fiber marks are off" in app.ns["marks_note_1d_image"].object


def test_the_1d_image_ticks_are_unlabelled_above_the_label_limit(app, monkeypatch):
    fibers = list(range(1, 2 * MAX_LABELLED_FIBERS))
    monkeypatch.setattr(
        FakePfsMerged.__init__, "__defaults__", (fibers,)
    )
    figure = show_marked_1d_image(app, fibers=fibers)

    ticks = ticks_1d_image(figure)
    assert len(ticks) == len(fibers)
    assert set(ticks.values()) == {""}


def test_the_1d_image_ticks_are_labelled_at_the_label_limit(app, monkeypatch):
    fibers = list(range(1, MAX_LABELLED_FIBERS + 1))
    monkeypatch.setattr(FakePfsMerged.__init__, "__defaults__", (fibers,))
    figure = show_marked_1d_image(app, fibers=fibers)

    assert ticks_1d_image(figure) == {i: str(i + 1) for i in range(len(fibers))}


def test_showing_the_2d_images_keeps_the_marks_of_the_1d_image(app, monkeypatch):
    show_marked_2d(app, monkeypatch, spectrographs=(1,))
    app.ns["plot_1d_image_callback"]()
    figure = render_1d_image(app)

    app.ns["plot_2d_callback"]()
    select_fibers(app, [3])
    run_next_ticks(app)

    assert ticks_1d_image(figure) == {1: "3"}


def test_showing_the_1d_image_keeps_the_marks_of_the_2d_images(app, monkeypatch):
    figures = show_marked_2d(app, monkeypatch, spectrographs=(1,))

    app.ns["plot_1d_image_callback"]()
    select_fibers(app, [2])
    run_next_ticks(app)

    assert marks_by_arm(figures) == {"Blue (b1)": [2], "Red (r1)": [2]}


def test_showing_the_1d_image_again_leaves_one_registered_image(app):
    show_marked_1d_image(app)
    registry = app.ns["get_session_state"]()["fiber_marks"]["1d_image"]
    first = dict(registry)

    app.ns["plot_1d_image_callback"]()
    new_figure = render_1d_image(app)
    select_fibers(app, [2])
    run_next_ticks(app)

    assert list(registry) == ["1d_image"]
    assert registry["1d_image"] is not first["1d_image"]
    assert ticks_1d_image(new_figure) == {0: "2"}


def test_a_1d_image_that_a_failed_rebuild_replaced_stops_following_the_selection(app):
    old_figure = show_marked_1d_image(app, fibers=[2])
    app.registry.unreadable[VISIT] = RuntimeError("disk on fire")

    app.ns["plot_1d_image_callback"]()
    select_fibers(app, [3])
    run_next_ticks(app)

    assert ticks_1d_image(old_figure) == {0: "2"}


def test_loading_a_visit_clears_the_1d_image_marks_registry(app):
    show_marked_1d_image(app)

    load(app, OTHER_VISIT)

    assert app.ns["get_session_state"]()["fiber_marks"]["1d_image"] == {}


def test_reset_clears_the_1d_image_marks_registry(app):
    show_marked_1d_image(app)

    app.ns["reset_app"]()

    assert app.ns["get_session_state"]()["fiber_marks"]["1d_image"] == {}


def test_the_1d_image_marks_do_not_change_its_hover_or_image(app):
    def build(**kwargs):
        view = qc.build_1d_spectra_as_image("datastore", BASE, VISIT, **kwargs)
        figure = hv.render(view)
        hover = figure.select_one({"type": HoverTool})
        image = figure.select_one({"type": GlyphRenderer, "name": None})
        return figure, hover, image.data_source.data["image"][0]

    plain_figure, plain_hover, plain_image = build()
    figure, hover, shown = build(on_marks=lambda key, draw: draw([2]))

    assert plain_figure.select_one({"name": "fiber_marks"}) is None
    assert ticks_1d_image(figure) == {0: "2"}
    assert hover.tooltips == plain_hover.tooltips
    np.testing.assert_array_equal(shown, plain_image)


def test_an_arm_image_with_traces_survives_the_trip_between_processes():
    image = arm_result(2, "b")

    copy = pickle.loads(pickle.dumps(image))

    assert copy.traces.fiber_ids.tolist() == image.traces.fiber_ids.tolist()
    np.testing.assert_array_equal(copy.traces.x_centers, image.traces.x_centers)
