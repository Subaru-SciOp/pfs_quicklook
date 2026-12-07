import gc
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

import quicklook_core as qc

APP = Path(__file__).resolve().parents[1] / "app.py"
BASE = "u/obsproc/s26b/20261029a"
DATE = "2026-11-19"

VISIT, OTHER_VISIT = 100001, 100002
CONFIG_FIBERS = [1, 2, 3, 4]
OB_CODES = {1: "eng", 2: "star", 3: "galaxy", 4: "galaxy"}
MERGED_FIBERS = [2, 3, 4]
N_PIXELS = 20
PLOT_BUTTONS = ("btn_plot_2d", "btn_plot_1d", "btn_plot_1d_image")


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


class FakeButler:
    def __init__(self, visit, unreadable, read):
        self.visit = visit
        self.unreadable = unreadable
        self.read = read

    def get(self, name, *args, **kwargs):
        self.read.append(name)
        if self.visit in self.unreadable:
            raise LookupError(f"{name} of visit {self.visit} cannot be read")
        return {"pfsConfig": FakePfsConfig, "pfsMerged": FakePfsMerged}[name]()

    def exists(self, name, data_id):
        return True


class RecordedToasts:
    def __init__(self):
        self.shown = []

    def __getattr__(self, kind):
        return lambda message, **kwargs: self.shown.append((kind, message))


@pytest.fixture
def butlers(monkeypatch):
    fake = SimpleNamespace(built=[], unreadable=set(), read=[])

    def fake_get_butler(datastore, base_collection, visit):
        butler = FakeButler(visit, fake.unreadable, fake.read)
        fake.built.append(weakref.ref(butler))
        return butler

    monkeypatch.setattr(qc, "get_butler", fake_get_butler)
    return fake


@pytest.fixture
def app(monkeypatch, butlers, registry):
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
        yield SimpleNamespace(ns=ns, doc=doc, toasts=toasts.shown, registry=registry)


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
    butlers.unreadable.add(OTHER_VISIT)

    load(app, OTHER_VISIT)

    assert app.toasts[-1][0] == "error"
    assert plot_buttons_disabled(app) == [True, True, True]
    assert app.ns["pane_pfsconfig"].objects == []
    assert app.ns["obcode_mc"].options == []

    app.ns["plot_1d_image_callback"]()
    assert app.toasts[-1] == ("warning", "Load data first.")


def test_load_visit_keeps_no_butler(app, butlers):
    """A Butler holds one registry connection for as long as it lives."""
    load(app, VISIT)
    gc.collect()

    assert [ref() for ref in butlers.built if ref() is not None] == []


def test_load_visit_offers_the_fibers_of_the_visit(app):
    load(app, VISIT)

    assert app.ns["fibers_mc"].options == CONFIG_FIBERS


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


def test_a_failed_1d_image_is_reported_as_an_error(app, butlers):
    load(app, VISIT)
    butlers.unreadable.add(VISIT)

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
    return qc.ArmImage(spectrograph, arm, array, qc.compute_display_stats(array))


def show_2d(app, monkeypatch, arms_by_spectrograph):
    """Run Show 2D Images with canned arm results.

    ``arms_by_spectrograph`` maps a spectrograph to ``{arm: problem}``. The
    problem is None for an arm with an image, MISSING for an arm without
    data, or an error message.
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


class ButlerThatRaises:
    def __init__(self, error):
        self.error = error

    def get(self, name, *args, **kwargs):
        raise self.error


def test_an_arm_without_a_dataset_is_missing(monkeypatch):
    error = qc.DatasetNotFoundError("Dataset calexp could not be found")
    monkeypatch.setattr(qc, "get_butler", lambda *args: ButlerThatRaises(error))

    result = qc._build_single_2d_array("datastore", BASE, VISIT, 1, "m")

    assert result == qc.MissingArm(1, "m")


def test_an_arm_that_cannot_be_built_has_failed(monkeypatch):
    error = RuntimeError("disk on fire")
    monkeypatch.setattr(qc, "get_butler", lambda *args: ButlerThatRaises(error))

    result = qc._build_single_2d_array("datastore", BASE, VISIT, 1, "b")

    assert result == qc.FailedArm(1, "b", "disk on fire")
