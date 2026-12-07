import gc
import runpy
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

pytest.importorskip("lsst.daf.butler")

import panel as pn
from bokeh.document import Document
from panel.io.state import set_curdoc

import quicklook_core as qc

APP = Path(__file__).resolve().parents[1] / "app.py"
BASE = "u/obsproc/s26b/20261029a"
DATE = "2026-11-19"

VISIT, OTHER_VISIT = 100001, 100002
CONFIG_FIBERS = [1, 2, 3, 4]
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
        self.obCode = np.array([f"ob{f}" for f in fiber_ids])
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
    def __init__(self, visit, unreadable):
        self.visit = visit
        self.unreadable = unreadable

    def get(self, name, *args, **kwargs):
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
    fake = SimpleNamespace(built=[], unreadable=set())

    def fake_get_butler(datastore, base_collection, visit):
        butler = FakeButler(visit, fake.unreadable)
        fake.built.append(weakref.ref(butler))
        return butler

    monkeypatch.setattr(qc, "get_butler", fake_get_butler)
    return fake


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
        yield SimpleNamespace(ns=ns, toasts=toasts.shown)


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


def test_1d_spectra_plots_the_fibers_that_have_a_spectrum(app):
    load(app, VISIT)
    select_fibers(app, [1, 2])

    app.ns["plot_1d_callback"]()

    figure = app.ns["pane_1d"].objects[-1].object
    assert [item.label.value for item in figure.legend.items] == ["fid=2"]
    assert [kind for kind, _ in app.toasts[-2:]] == ["warning", "success"]
    assert "1" in app.toasts[-2][1]


def test_1d_spectra_fails_when_no_selected_fiber_has_a_spectrum(butlers):
    with pytest.raises(ValueError):
        qc.build_1d_bokeh_figure_single_visit("datastore", BASE, VISIT, [1])


def test_a_failed_1d_image_is_reported_as_an_error(app, butlers):
    load(app, VISIT)
    butlers.unreadable.add(VISIT)

    app.ns["plot_1d_image_callback"]()

    assert app.toasts[-1][0] == "error"
    assert "Error" in app.ns["status_text"].object


def test_a_failed_visit_refresh_keeps_the_list_and_the_selection(app, tmp_path):
    base = tmp_path / BASE
    base.parent.mkdir(parents=True)
    base.write_text("a file where the base collection directory should be")
    app.ns["visit_mc"].value = [VISIT]
    discovery = app.ns["get_session_state"]()["visit_discovery"]

    app.ns["discover_visits_worker"](discovery, {}, str(tmp_path), BASE, DATE)
    app.ns["check_visit_discovery"]()

    assert app.toasts[-1][0] == "error"
    assert app.ns["visit_mc"].options == [VISIT, OTHER_VISIT]
    assert app.ns["visit_mc"].value == [VISIT]
