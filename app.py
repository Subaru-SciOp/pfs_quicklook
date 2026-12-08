#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

import panel as pn
from bokeh.models.widgets.tables import NumberFormatter
from loguru import logger
from panel.io.notifications import NotificationArea

from display_range import DEFAULT_DISPLAY_RANGE, DISPLAY_RANGE_MODES, display_limits
from fiber_marks import MAX_MARKED_FIBERS
from quicklook_core import (
    ARM_NAMES,
    BASE_COLLECTION,
    DATASTORE,
    HOVER_TOOLTIP_CSS,
    OBSDATE_UTC,
    VISIT_REFRESH_INTERVAL,
    FailedArm,
    MissingArm,
    build_1d_bokeh_figure_single_visit,
    build_1d_spectra_as_image,
    build_2d_arrays_multi_spectrograph,
    check_pfsmerged_exists,
    create_arm_view,
    create_pfsconfig_dataframe,
    discover_visits,
    load_visit_data,
    reload_config,
)
from target_magnitudes import BANDS
from version import __version__

MAGNITUDE_TOOLTIPS = {
    f"mag_{band}": (
        f"AB magnitude from the pfsConfig flux: {band} band"
        + {"g": ", or Gaia BP", "r": ", or Gaia G", "i": ", or Gaia RP"}.get(band, "")
    )
    for band in BANDS
}

pn.extension("tabulator", notifications=True, raw_css=[HOVER_TOOLTIP_CSS])

# Panel (1.5.5 to at least 1.11.2) does not declare the loop variable of its
# notification script, so the timer of an older toast dismisses the newest one.
NotificationArea._scripts = {
    name: script.replace("for (notification of", "for (const notification of")
    for name, script in NotificationArea._scripts.items()
}

# Log application version on module load
logger.info(f"PFS QuickLook version: {__version__}")


# --- Session State Management ---
@dataclass
class LoadedVisit:
    """The visit that a session has loaded, with the table that shows it"""

    visit: int
    pfsConfig: object
    obcode_to_fibers: dict
    fiber_to_obcode: dict
    pfsmerged_exists: bool
    table: pn.widgets.Tabulator


def get_session_state():
    """Get session-specific state object

    Uses pn.state.curdoc.session_context.app_state (public attribute)
    to ensure each browser session has independent state.

    Returns
    -------
    dict
        Session-specific state dictionary. ``loaded_visit`` is a
        ``LoadedVisit``, or None while no visit is loaded.
    """
    ctx = pn.state.curdoc.session_context

    if not hasattr(ctx, "app_state"):
        ctx.app_state = {
            "loaded_visit": None,
            "selection_sync": threading.local(),
            "plot_1d": None,
            # {group: {image_key: (LinearColorMapper, DisplayStats)}}
            "color_mappers": {"2d": {}, "1d_image": {}},
            # {group: {image_key: function that draws the marks of given fibers}}
            "fiber_marks": {"2d": {}, "1d_image": {}},
            "visit_discovery_thread": None,
            "config": {  # Session-specific configuration
                "datastore": None,
                "base_collection": None,
                "obsdate_utc": None,
                "refresh_interval": None,
            },
        }

    return ctx.app_state


def should_skip_update(state):
    """Check if a selection watcher should ignore a change

    Parameters
    ----------
    state : dict
        Session state dictionary

    Returns
    -------
    bool
        True if the app itself is making the change on this thread
        (``syncing_selection``), or if no visit is loaded
    """
    syncing = getattr(state["selection_sync"], "active", False)
    return syncing or state["loaded_visit"] is None


@contextmanager
def syncing_selection():
    """Mark the widget changes in the block as made by the app

    The selection watchers ignore changes while the mark is set, so a
    change does not echo back from the widgets it updates. A watcher runs
    on the thread that sets the widget value, so the mark is per thread.
    With ``--num-threads`` two callbacks of one session can overlap, and a
    mark shared between them could stay set.
    """
    sync = get_session_state()["selection_sync"]
    previous = getattr(sync, "active", False)
    sync.active = True
    try:
        yield
    finally:
        sync.active = previous


def get_config():
    """Get session-specific configuration

    Returns configuration from session state. If not initialized,
    returns default global values.

    Returns
    -------
    tuple
        (datastore, base_collection, obsdate_utc, refresh_interval)
    """
    state = get_session_state()
    config = state["config"]

    # If config is not initialized, use global defaults
    if config["datastore"] is None:
        return DATASTORE, BASE_COLLECTION, OBSDATE_UTC, VISIT_REFRESH_INTERVAL

    return (
        config["datastore"],
        config["base_collection"],
        config["obsdate_utc"],
        config["refresh_interval"],
    )


# --- Widgets ---
spectro_cbg = pn.widgets.CheckButtonGroup(
    label="Spectrograph",
    options={f"SM{i}": i for i in range(1, 5)},
    value=[1, 2, 3, 4],
    color="primary",
    variant="outline",
    sizing_mode="stretch_width",
    stylesheets=[
        """
        .bk-btn.bk-btn-primary.bk-active {
            color: white !important;
        }
        """
    ],
)

visit_mc = pn.widgets.MultiChoice(
    # name="Visit",
    options=[],
    placeholder="Loading visits...",  # Initial state shows loading
    sizing_mode="stretch_width",
)

# Only one visit can be loaded at a time, so a new pick replaces the old one.
def keep_last_visit(event):
    if len(event.new) > 1:
        visit_mc.value = event.new[-1:]


visit_mc.param.watch(keep_last_visit, "value")

obcode_mc = pn.widgets.MultiChoice(
    label="OB Code",
    options=[],
    option_limit=20,
    search_option_limit=10,
    sizing_mode="stretch_width",
)

ALL_FIBER_IDS = list(range(1, 2605))

fibers_mc = pn.widgets.MultiChoice(
    label="Fiber ID",
    options=ALL_FIBER_IDS,
    option_limit=20,
    search_option_limit=10,
    sizing_mode="stretch_width",
)

btn_clear_selection = pn.widgets.Button(
    label="Clear Selection",
    color="default",
    sizing_mode="stretch_width",
)

detmap_overlay_switch = pn.widgets.Switch(
    label="Detector Map Overlay",
    value=True,
    sizing_mode="stretch_width",
    align=("start", "center"),  # Horizontal: left, Vertical: center
)

btn_load_data = pn.widgets.Button(label="Load Visit", color="primary")
btn_plot_2d = pn.widgets.Button(
    label="Show 2D Images (Optional, Slow)",
    color="primary",
    disabled=True,
    sizing_mode="stretch_width",
)
btn_plot_1d_image = pn.widgets.Button(
    label="Show 1D Spectra Image",
    color="primary",
    disabled=True,
    sizing_mode="stretch_width",
)
btn_plot_1d = pn.widgets.Button(
    label="Show 1D Spectra",
    color="primary",
    disabled=True,
    sizing_mode="stretch_width",
)
btn_reset = pn.widgets.Button(label="Reset", sizing_mode="stretch_width")

# Help/Documentation buttons
btn_github = pn.widgets.Button(
    label="GitHub Repository",
    color="primary",
    icon="brand-github",
    sizing_mode="stretch_width",
)
btn_user_guide = pn.widgets.Button(
    label="User Guide on GitHub",
    color="primary",
    icon="book-2",
    sizing_mode="stretch_width",
)

# JavaScript callbacks to open links in new tabs
btn_github.js_on_click(
    code="""
window.open('https://github.com/Subaru-SciOp/pfs_quicklook', '_blank');
"""
)
btn_user_guide.js_on_click(
    code="""
window.open('https://github.com/Subaru-SciOp/pfs_quicklook/blob/main/docs/user-guide/index.md', '_blank');
"""
)

status_text = pn.pane.Markdown("**Ready**", sizing_mode="stretch_width", height=60)

# Configuration info text (will be populated when session starts)
config_info_text = pn.pane.Markdown(
    "_Configuration will be displayed when session starts._",
    sizing_mode="stretch_width",
)

# --- Output panes ---
pane_pfsconfig = pn.Column(sizing_mode="scale_width")
pane_2d = pn.Column(sizing_mode="scale_width")
pane_1d = pn.Column(min_height=550, sizing_mode="scale_width")
bin_1d_sel = pn.widgets.RadioButtonGroup(
    label="Binning (pixels)",
    options={"1 (none)": 1, "3": 3, "5": 5, "10": 10},
    value=1,
    color="primary",
    variant="outline",
    align="center",
)
range_2d_sel = pn.widgets.RadioButtonGroup(
    label="Display range",
    options=DISPLAY_RANGE_MODES,
    value=DEFAULT_DISPLAY_RANGE,
    color="primary",
    variant="outline",
    align="center",
)
MARKS_NOTE_STYLE = {"color": "#666", "font-size": "0.9em"}
marks_note = pn.pane.HTML("", align="center", styles=MARKS_NOTE_STYLE)
marks_note_1d_image = pn.pane.HTML("", align="center", styles=MARKS_NOTE_STYLE)
range_1d_image_sel = pn.widgets.RadioButtonGroup(
    label="Display range",
    options=DISPLAY_RANGE_MODES,
    value=DEFAULT_DISPLAY_RANGE,
    color="primary",
    variant="outline",
    align="center",
)
pane_1d_image = pn.Column(sizing_mode="scale_width")
RANGE_SELECTORS = {"2d": range_2d_sel, "1d_image": range_1d_image_sel}
log_md = pn.pane.Markdown("**Ready.**")


# --- Loading spinner helpers ---
def create_loading_overlay(message):
    """Build a fresh loading spinner overlay for a target pane."""

    return pn.Column(
        pn.Spacer(height=100),
        pn.indicators.LoadingSpinner(value=True, size=100),
        pn.pane.Markdown(
            f"**{message}**",
            styles={"font-size": "1.2em", "text-align": "center"},
        ),
        align="center",
        sizing_mode="scale_width",
    )


tabs = pn.Tabs(
    ("Target Info", pane_pfsconfig),
    ("2D Images", pane_2d),
    ("1D Image", pane_1d_image),
    ("1D Spectra", pane_1d),
    ("Log", log_md),
)


def toggle_buttons(disabled=True, include_load=False):
    """Enable or disable all action buttons

    Parameters
    ----------
    disabled : bool, optional
        If True, disable buttons. If False, enable buttons. Default is True.
    include_load : bool, optional
        If True, also toggle the Load Data button. Default is False.
    """
    if include_load:
        btn_load_data.disabled = disabled
    btn_plot_2d.disabled = disabled
    btn_plot_1d.disabled = disabled
    btn_plot_1d_image.disabled = disabled
    btn_reset.disabled = disabled


def show_loading_spinner(message, tab_index=None):
    """Show loading spinner in main panel

    Parameters
    ----------
    message : str
        Message to display below the spinner
    tab_index : int, optional
        Tab index to show spinner in (0=pfsConfig, 1=2D Images, 2=1D Image, 3=1D Spectra, 4=Log).
        If None, shows in currently active tab.
    """
    overlay = create_loading_overlay(message)

    # Determine which tab to show spinner in
    if tab_index is None:
        tab_index = tabs.active

    # Clear the appropriate pane and show spinner
    if tab_index == 0:
        pane_pfsconfig.objects = [overlay]
    elif tab_index == 1:
        pane_2d.objects = [overlay]
    elif tab_index == 2:
        pane_1d_image.objects = [overlay]
    elif tab_index == 3:
        pane_1d.objects = [overlay]


# --- Callbacks ---
def clear_color_mappers(group=None):
    """Forget registered color mappers of ``group`` (all groups if None)."""
    registries = get_session_state()["color_mappers"]
    for name in [group] if group else list(registries):
        registries[name].clear()


def clear_fiber_marks(group=None):
    """Forget the registered fiber marks of ``group`` (all groups if None)."""
    registries = get_session_state()["fiber_marks"]
    for name in [group] if group else list(registries):
        registries[name].clear()


def make_mapper_registrar(group):
    """Return an ``on_mapper`` callback that stores mappers in ``group``'s registry.

    The registry is replaced in place so a re-render overwrites its entry
    instead of appending a new one. The callback runs on every render, and a
    re-render (zoom, pan) resets the mapper to the limits the plot was created
    with, so it also applies the range selector's current mode.
    """
    registry = get_session_state()["color_mappers"][group]
    selector = RANGE_SELECTORS[group]

    def on_mapper(key, mapper, stats):
        registry[key] = (mapper, stats)
        low, high = display_limits(stats, selector.value)
        mapper.update(low=low, high=high)

    return on_mapper


def marked_fibers():
    """Return the fibers that the 2D images and the 1D Image mark

    Returns
    -------
    list of int
        The selected fibers, or none if more than ``MAX_MARKED_FIBERS`` are
        selected. Then the marks would cover the images.
    """
    fibers = fibers_mc.value
    return list(fibers) if len(fibers) <= MAX_MARKED_FIBERS else []


def update_marks_note():
    """Say in the header of the 2D and 1D Image tabs that the marks are off, if so."""
    n_selected = len(fibers_mc.value)
    note = (
        f"Fiber marks are off: {n_selected} fibers selected "
        f"(limit {MAX_MARKED_FIBERS})."
        if n_selected > MAX_MARKED_FIBERS
        else ""
    )
    marks_note.object = note
    marks_note_1d_image.object = note


def make_marks_registrar(group):
    """Return an ``on_marks`` callback that registers the fiber marks of an image

    The callback runs when an image is first rendered. It stores the draw
    function of the image under ``group`` and draws the marks of the fibers
    selected at that moment.

    Parameters
    ----------
    group : str
        ``"2d"`` or ``"1d_image"``
    """
    registry = get_session_state()["fiber_marks"][group]

    def on_marks(key, draw):
        registry[key] = draw
        draw(marked_fibers())

    return on_marks


def schedule_fiber_marks_update(event=None):
    """Redraw the fiber marks on the next tick of the session's document

    Watcher of the Fiber ID widget. Under ``--num-threads`` another callback
    of the session can end the document hold while a loop writes the data of
    the 12 images, and Bokeh then raises ``RuntimeError``. A write from a
    next-tick callback holds the document for the whole loop. The write reads
    the selection when it runs, so several changes in a row are harmless.
    """
    registries = get_session_state()["fiber_marks"]

    def redraw():
        fibers = marked_fibers()
        update_marks_note()
        # Copies: Show 2D Images, Show 1D Spectra Image, Load Visit and Reset
        # clear the registries from another thread, without the document lock.
        for registry in list(registries.values()):
            for draw in list(registry.values()):
                draw(fibers)

    try:
        pn.state.curdoc.add_next_tick_callback(redraw)
    except AttributeError:
        # Document.destroy deletes the callback lists, so scheduling on an
        # ended session raises AttributeError.
        pass


def apply_display_range(group, event):
    """Apply the selected display range to every registered image of ``group``.

    Only the color mapper limits change (about 600 bytes), so the image data
    is not resent.
    """
    registry = get_session_state()["color_mappers"][group]
    # Watchers run in a worker thread under --num-threads: model writes need
    # unlocked().
    with pn.io.unlocked():
        for mapper, stats in registry.values():
            low, high = display_limits(stats, event.new)
            mapper.update(low=low, high=high)


def clear_loaded_visit():
    """Forget the loaded visit

    Resets the visit state and empties the Target Info tab and the OB Code
    and Fiber ID selections. Plots and buttons are left to the caller.
    """
    with syncing_selection():
        get_session_state()["loaded_visit"] = None
        pane_pfsconfig.objects = []
        obcode_mc.value = []
        obcode_mc.options = []
        fibers_mc.value = []
        fibers_mc.options = ALL_FIBER_IDS


def load_data_callback(event=None):
    """Load visit data and update OB Code options

    Loads pfsConfig for the selected visit, creates bidirectional
    mappings between OB codes and fiber IDs, and populates the
    OB Code widget options.

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)

    Notes
    -----
    Updates session state with loaded data and enables plot buttons.
    Shows notifications on success or failure.
    Clears existing plots from tabs when loading a new visit.
    """
    start_time = time.time()

    if not visit_mc.value:
        pn.state.notifications.warning("Select at least one visit.", duration=3000)
        logger.warning("No visit selected.")
        return

    visit = visit_mc.value[0]

    # Disable all buttons during loading
    toggle_buttons(disabled=True, include_load=True)

    # Clear existing plots when loading a new visit
    pane_2d.objects = []
    pane_1d.objects = []
    pane_1d_image.objects = []
    get_session_state()["plot_1d"] = None
    clear_color_mappers()
    clear_fiber_marks()

    try:
        status_text.object = f"**Loading visit {visit}...**"
        datastore, base_collection, _, _ = get_config()

        # Check if pfsMerged exists before loading visit data
        pfsmerged_exists = check_pfsmerged_exists(datastore, base_collection, visit)

        if not pfsmerged_exists:
            pn.state.notifications.warning(
                f"Visit {visit} found, but data reduction may still be in progress.",
                duration=6000,
            )
            logger.warning(
                f"Visit {visit}: Data reduction appears incomplete (pfsMerged not found)"
            )

        pfsConfig, obcode_to_fibers, fiber_to_obcode = load_visit_data(
            datastore, base_collection, visit
        )

        # Create pfsConfig DataFrame and display in Tabulator
        df_pfsconfig = create_pfsconfig_dataframe(pfsConfig)
        logger.info(f"Created pfsConfig DataFrame with shape: {df_pfsconfig.shape}")

        # Style function to highlight different fiber types
        def style_science_bad_fibers(row):
            """Apply styling based on targetType and fiberStatus

            - SCIENCE + GOOD: Bold + black (important science targets)
            - SCIENCE + not GOOD: Bold + gray (problematic science targets)
            - SKY: Medium gray
            - FLUXSTD: Medium gray
            - Others: Light gray
            """
            if row["targetType"] == "SCIENCE" and row["fiberStatus"] == "GOOD":
                return ["font-weight: bold"] * len(row)
            elif row["targetType"] == "SCIENCE" and row["fiberStatus"] != "GOOD":
                return ["font-weight: bold; color: #999999"] * len(row)
            elif row["targetType"] == "SKY":
                return ["color: #999999"] * len(row)
            elif row["targetType"] == "FLUXSTD":
                return ["color: #999999"] * len(row)
            else:
                return ["color: #CCCCCC"] * len(row)

        # Configure column-specific settings
        # Note: Explicitly list all columns to ensure fiberId is visible with selectable="checkbox"
        logger.info(
            f"DataFrame columns before Tabulator: {df_pfsconfig.columns.tolist()}"
        )

        tabulator = pn.widgets.Tabulator(
            df_pfsconfig,
            pagination="local",
            page_size=250,
            sizing_mode="stretch_width",
            height=700,
            show_index=False,
            disabled=True,  # Read-only table
            selectable="checkbox",
            layout="fit_columns",  # Changed from fit_data_table to fit_columns
            frozen_columns=["fiberId"],  # Freeze fiberId column to ensure visibility
            # Every column but OB Code has a width, so OB Code takes the rest.
            # A column without a width shrinks to 40 px on a narrow table
            # (measured with Panel 1.11.2).
            widths={
                "fiberId": 90,
                "spectrograph": 50,
                "objId": 172,
                "ra": 90,
                "dec": 85,
                **{f"mag_{band}": 62 for band in BANDS},
                "catId": 60,
                "targetType": 85,
                "fiberStatus": 95,
                "proposalId": 95,
            },
            groups={"AB mag": [f"mag_{band}" for band in BANDS]},
            text_align={
                "fiberId": "center",
                "spectrograph": "center",
                "catId": "right",
            },
            formatters={
                # Bokeh's default integer format is "0,0", which prints 1,368
                "fiberId": NumberFormatter(format="0"),
                "catId": NumberFormatter(format="0"),
                **{
                    f"mag_{band}": NumberFormatter(format="0.00", nan_format="")
                    for band in BANDS
                },
            },
            hidden_columns=[
                f"mag_{band}"
                for band in BANDS
                if df_pfsconfig[f"mag_{band}"].isna().all()
            ],
            header_tooltips=MAGNITUDE_TOOLTIPS,
            configuration={
                "columnDefaults": {"sorterParams": {"alignEmptyValues": "bottom"}}
            },
            titles={
                "fiberId": "Fiber ID",
                "spectrograph": "Sp",
                "objId": "Object ID",
                "obCode": "OB Code",
                "ra": "RA",
                "dec": "Dec",
                **{f"mag_{band}": band for band in BANDS},
                "catId": "Catalog ID",
                "targetType": "Target Type",
                "fiberStatus": "Fiber Status",
                "proposalId": "Proposal ID",
            },
            header_filters={
                "fiberId": {"type": "input", "func": "like", "placeholder": "Filter"},
                "spectrograph": {
                    "type": "input",
                    "func": "like",
                    "placeholder": "Filter",
                },
                "objId": {"type": "input", "func": "like", "placeholder": "Filter"},
                "obCode": {"type": "input", "func": "like", "placeholder": "Filter"},
                **{
                    f"mag_{band}": {
                        "type": "number",
                        "func": "<=",
                        "placeholder": "<=",
                    }
                    for band in BANDS
                },
                "catId": {"type": "input", "func": "like", "placeholder": "Filter"},
                "targetType": {
                    "type": "input",
                    "func": "like",
                    "placeholder": "Filter",
                },
                "fiberStatus": {
                    "type": "input",
                    "func": "like",
                    "placeholder": "Filter",
                },
                "proposalId": {
                    "type": "input",
                    "func": "like",
                    "placeholder": "Filter",
                },
            },
            stylesheets=[
                """
                .tabulator-cell {
                    font-family: 'Geist Mono', 'Courier New', monospace !important;
                    /* Enables slashed zero */
                    font-feature-settings: "zero" !important;
                }
                """
            ],
        )

        # Apply styling
        tabulator.style.apply(style_science_bad_fibers, axis=1)

        tabulator.param.watch(on_table_selection_change, "selection")

        # Create header information from pfsConfig
        header_info = f"""
### Visit {visit} - Pointing Information

- **pfsDesign ID**: {pfsConfig.pfsDesignId} (0x{pfsConfig.pfsDesignId:016x})
- **RA**: {pfsConfig.raBoresight:.6f} deg
- **Dec**: {pfsConfig.decBoresight:.6f} deg
- **PA**: {pfsConfig.posAng:.2f} deg
- **Arms**: {pfsConfig.arms}
- **Design Name**: {pfsConfig.designName if hasattr(pfsConfig, 'designName') else 'N/A'}
"""
        header_pane = pn.pane.Markdown(header_info, sizing_mode="stretch_width")

        with syncing_selection():
            get_session_state()["loaded_visit"] = LoadedVisit(
                visit=visit,
                pfsConfig=pfsConfig,
                obcode_to_fibers=obcode_to_fibers,
                fiber_to_obcode=fiber_to_obcode,
                pfsmerged_exists=pfsmerged_exists,
                table=tabulator,
            )
            pane_pfsconfig.objects = [header_pane, tabulator]
            obcode_mc.options = sorted(obcode_to_fibers.keys())
            obcode_mc.value = []
            fibers_mc.value = []
            fibers_mc.options = sorted(fiber_to_obcode)

        num_fibers = len(pfsConfig.fiberId)
        num_obcodes = len(obcode_to_fibers)
        status_text.object = (
            f"**Loaded visit {visit}**: {num_fibers} fibers, {num_obcodes} OB codes"
        )

        # Switch to Target Info tab to show loaded data
        tabs.active = 0

        pn.state.notifications.success(
            f"Visit {visit} loaded successfully", duration=2000
        )

        # Log execution time
        elapsed_time = time.time() - start_time
        logger.info(f"Load Visit completed in {elapsed_time:.2f} seconds")

        log_md.object = f"""**Data loaded**
- visit: {visit}
- total fibers: {num_fibers}
- OB codes: {num_obcodes}
"""

    except Exception as e:
        elapsed_time = time.time() - start_time
        pn.state.notifications.error(f"Failed to load visit data: {e}", duration=5000)
        logger.exception(f"Load Visit failed after {elapsed_time:.2f} seconds: {e}")
        status_text.object = "**Error loading data**"
        clear_loaded_visit()
    finally:
        btn_load_data.disabled = False
        btn_reset.disabled = False
        loaded_visit = get_session_state()["loaded_visit"]
        plots_available = loaded_visit is not None and loaded_visit.pfsmerged_exists
        for button in (btn_plot_2d, btn_plot_1d, btn_plot_1d_image):
            button.disabled = not plots_available


def obcodes_of_fibers(loaded_visit, fiber_ids):
    """Sorted OB codes of the given fibers of a loaded visit"""
    obcodes = {loaded_visit.fiber_to_obcode.get(fiber_id) for fiber_id in fiber_ids}
    return sorted(obcode for obcode in obcodes if obcode)


def check_table_rows(loaded_visit, fiber_ids):
    """Check the rows of the Target Info table that belong to the given fibers"""
    rows = loaded_visit.table.value
    loaded_visit.table.selection = rows.index[rows["fiberId"].isin(fiber_ids)].tolist()


def on_table_selection_change(event):
    """Update Fiber ID and OB Code widgets when rows of the table are checked

    Parameters
    ----------
    event : param.parameterized.Event
        Change of the table's ``selection``, the positions of the checked rows
    """
    state = get_session_state()
    if should_skip_update(state):
        return

    loaded_visit = state["loaded_visit"]
    if event.obj is not loaded_visit.table:
        return

    fiber_ids = loaded_visit.table.value.iloc[event.new]["fiberId"].tolist()
    with syncing_selection():
        fibers_mc.value = fiber_ids
        obcode_mc.value = obcodes_of_fibers(loaded_visit, fiber_ids)
    logger.info(f"Table selection changed: {len(fiber_ids)} fibers selected")


def on_obcode_change(event):
    """Update Fiber ID selection and the table based on OB Code selection

    Selects all fiber IDs associated with the selected OB codes and checks
    their rows in the table.

    Parameters
    ----------
    event : param.parameterized.Event
        Change of the OB Code widget's value
    """
    state = get_session_state()
    if should_skip_update(state):
        return

    loaded_visit = state["loaded_visit"]
    fiber_ids = sorted(
        {
            fiber_id
            for obcode in obcode_mc.value
            for fiber_id in loaded_visit.obcode_to_fibers.get(obcode, [])
        }
    )
    with syncing_selection():
        fibers_mc.value = fiber_ids
        check_table_rows(loaded_visit, fiber_ids)
    logger.info(
        f"Selected {len(fiber_ids)} fibers from {len(obcode_mc.value)} OB codes"
    )


def on_fiber_change(event):
    """Update OB Code selection and the table based on Fiber ID selection

    Selects all OB codes associated with the selected fiber IDs and checks
    the fibers' rows in the table.

    Parameters
    ----------
    event : param.parameterized.Event
        Change of the Fiber ID widget's value
    """
    state = get_session_state()
    if should_skip_update(state):
        return

    loaded_visit = state["loaded_visit"]
    fiber_ids = fibers_mc.value
    obcodes = obcodes_of_fibers(loaded_visit, fiber_ids)
    with syncing_selection():
        obcode_mc.value = obcodes
        check_table_rows(loaded_visit, fiber_ids)
    logger.info(f"Selected {len(obcodes)} OB codes from {len(fiber_ids)} fibers")


def clear_selection_callback(event=None):
    """Clear OB Code, Fiber ID, and table selections

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)
    """
    loaded_visit = get_session_state()["loaded_visit"]
    with syncing_selection():
        obcode_mc.value = []
        fibers_mc.value = []
        if loaded_visit is not None:
            loaded_visit.table.selection = []

    logger.info("Cleared OB Code, Fiber ID, and table selections")
    pn.state.notifications.info("Selection cleared", duration=2000)


def build_spectrograph_panel(results, range_mode, on_mapper, on_marks):
    """Lay out the 2D images of one spectrograph

    Parameters
    ----------
    results : list of ArmImage, MissingArm or FailedArm
        Results of the arms of one spectrograph
    range_mode : str
        Display range mode of the images
    on_mapper : callable
        Receives the color mapper of each image when it is rendered
    on_marks : callable
        Receives the draw function of the marks of each image when it is first
        rendered

    Returns
    -------
    panel : panel.Column or None
        The arm images in a row, blue first, and a note below the row that
        names the arms that are missing or failed. None if every arm is
        missing.
    has_image : bool
        Whether any arm has an image
    """
    panes, missing, errors = {}, [], []
    for result in results:
        arm_name = ARM_NAMES.get(result.arm, result.arm)
        if isinstance(result, MissingArm):
            missing.append(arm_name)
        elif isinstance(result, FailedArm):
            errors.append((arm_name, result.error))
        else:
            try:
                view = create_arm_view(result, range_mode, on_mapper, on_marks)
            except Exception as e:
                logger.error(
                    f"Failed to create the image of {result.arm}{result.spectrograph}: {e}"
                )
                errors.append((arm_name, str(e)))
            else:
                # No sizing_mode, to keep the aspect ratio set in HoloViews
                panes[result.arm] = pn.pane.HoloViews(view, backend="bokeh")

    if not panes and not errors:
        return None, False

    parts = []
    if panes:
        display_order = "brnm" if "r" in panes else "bmn"
        parts.append(
            pn.Row(
                *(panes[arm] for arm in display_order if arm in panes),
                sizing_mode="stretch_width",
            )
        )

    notes = []
    if missing:
        notes.append(f"_Note: {', '.join(missing)} arm(s) not available for this visit_")
    notes.extend(f"_Error loading {arm_name}: {error}_" for arm_name, error in errors)
    if notes:
        parts.append(
            pn.pane.Markdown(
                "\n\n".join(notes),
                sizing_mode="stretch_width",
                styles={"font-size": "0.9em", "color": "#666"},
            )
        )
    return pn.Column(*parts, sizing_mode="stretch_width"), bool(panes)


def plot_2d_callback(event=None):
    """Create 2D plot with support for multiple arms and spectrographs

    Creates interactive HoloViews 2D spectral images for all selected
    spectrographs and arms. Automatically attempts to load all 4 arms
    (b, r, n, m) and displays them in appropriate layout.

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)

    Notes
    -----
    Uses parallel processing for multiple spectrographs/arms.
    Shows informational notes for missing arms and errors. A spectrograph
    whose arms all failed gets a tab with only the notes, and the toast and
    the status name it as failed. Switches to the 2D tab when at least one
    spectrograph has a tab.
    """
    start_time = time.time()

    state = get_session_state()

    loaded_visit = state["loaded_visit"]
    if loaded_visit is None:
        pn.state.notifications.warning("Load data first.", duration=3000)
        return

    spectros = sorted(spectro_cbg.value)
    if not spectros:
        pn.state.notifications.warning(
            "Select at least one spectrograph.", duration=3000
        )
        return

    toggle_buttons(disabled=True, include_load=True)

    visit = loaded_visit.visit
    datastore, base_collection, _, _ = get_config()
    all_arms = ["b", "r", "n", "m"]
    enable_detmap_overlay = detmap_overlay_switch.value
    range_mode = range_2d_sel.value

    try:
        show_loading_spinner("Processing 2D images (may take a while)...", tab_index=1)
        tabs.active = 1

        status_text.object = (
            "**Checking data availability and creating 2D plots (may take a while)...**"
        )
        clear_color_mappers("2d")
        clear_fiber_marks("2d")
        on_mapper = make_mapper_registrar("2d")
        on_marks = make_marks_registrar("2d")

        results = build_2d_arrays_multi_spectrograph(
            datastore=datastore,
            base_collection=base_collection,
            visit=visit,
            spectrographs=spectros,
            arms=all_arms,
            enable_detmap_overlay=enable_detmap_overlay,
            n_jobs=16,
            pfsConfig_preloaded=loaded_visit.pfsConfig,
        )

        spectrograph_panels, failed = {}, []
        for spectro in spectros:
            panel, has_image = build_spectrograph_panel(
                [result for result in results if result.spectrograph == spectro],
                range_mode,
                on_mapper,
                on_marks,
            )
            if panel is None:
                continue
            spectrograph_panels[spectro] = panel
            if not has_image:
                failed.append(f"SM{spectro}")

        if not spectrograph_panels:
            raise RuntimeError(
                "No 2D plots were successfully created. "
                "Check that the selected arm/spectrograph combinations have data available."
            )

        n_with_image = len(spectrograph_panels) - len(failed)
        failed_names = ", ".join(failed)
        spectrograph_tabs = pn.Tabs(
            *((f"SM{spectro}", panel) for spectro, panel in spectrograph_panels.items())
        )
        tabs.active = 1
        if not n_with_image:
            pane_2d.objects = [spectrograph_tabs]
            status_text.object = f"**Error creating 2D plot. Failed: {failed_names}**"
            pn.state.notifications.error(
                f"Failed to show 2D image: {failed_names} (see the tabs)", duration=5000
            )
            logger.error(f"Failed to show 2D image: no arm of {failed_names} has an image")
            return

        update_marks_note()
        pane_2d.objects = [
            pn.Row(
                pn.pane.HTML("Display range:", align="center"),
                range_2d_sel,
                marks_note,
            ),
            spectrograph_tabs,
        ]
        if failed:
            status_text.object = (
                f"**2D plot created for visit {visit}. Failed: {failed_names}**"
            )
            pn.state.notifications.warning(
                f"2D plot created for {n_with_image} spectrograph(s). "
                f"Failed: {failed_names} (see the tabs)",
                duration=5000,
            )
        else:
            status_text.object = f"**2D plot created for visit {visit}**"
            pn.state.notifications.success(
                f"2D plot created for {n_with_image} spectrograph(s)",
                duration=2000,
            )

        log_md.object = f"""**2D plot created**
- visit: {visit}
- spectrographs: {', '.join([f'SM{s}' for s in spectros])}
- detmap_overlay: {enable_detmap_overlay}, display range: {range_mode}
"""
    except Exception as e:
        error_pane = pn.pane.Markdown(f"**Error:** {e}")
        pane_2d.objects = [error_pane]
        pn.state.notifications.error(f"Failed to show 2D image: {e}", duration=5000)
        logger.exception(f"Failed to show 2D image: {e}")
        status_text.object = "**Error creating 2D plot**"
    finally:
        toggle_buttons(disabled=False, include_load=True)
        logger.info(f"Show 2D Images completed in {time.time() - start_time:.2f} seconds")


def describe_fibers(fiber_ids, limit=10):
    """Name fibers for a message: ``fiber 1`` or ``3 fibers (1, 45, 92)``

    Parameters
    ----------
    fiber_ids : list of int
        Fiber IDs to name
    limit : int, optional
        Number of IDs listed before the list is cut with ``...``

    Returns
    -------
    str
        The single fiber, or the count followed by the first ``limit`` IDs
    """
    if len(fiber_ids) == 1:
        return f"fiber {fiber_ids[0]}"
    shown = ", ".join(str(fid) for fid in fiber_ids[:limit])
    more = ", ..." if len(fiber_ids) > limit else ""
    return f"{len(fiber_ids)} fibers ({shown}{more})"


def plot_1d_callback(event=None):
    """Create 1D plot using Bokeh

    Creates interactive Bokeh plot showing 1D spectra for selected fibers.
    Displays multiple fibers with error bands, interactive legend, and
    hover tooltips.

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)

    Notes
    -----
    Requires fiber selection (shows warning if none selected).
    Automatically switches to 1D tab after successful plot creation.
    """
    start_time = time.time()

    state = get_session_state()

    loaded_visit = state["loaded_visit"]
    if loaded_visit is None:
        pn.state.notifications.warning("Load data first.", duration=3000)
        return

    if not fibers_mc.value:
        pn.state.notifications.warning("Select at least one fiber ID.", duration=3000)
        logger.warning("No fiber ID selected.")
        return

    # Disable all buttons during processing
    toggle_buttons(disabled=True, include_load=True)

    visit = loaded_visit.visit
    fibers = fibers_mc.value
    bin_size = bin_1d_sel.value
    state["plot_1d"] = None

    try:
        # Show loading spinner in 1D Spectra tab
        show_loading_spinner("Creating 1D spectra plot...", tab_index=3)
        tabs.active = 3  # Switch to 1D Spectra tab to show spinner

        status_text.object = "**Creating 1D plot...**"

        # Get session configuration
        datastore, base_collection, _, _ = get_config()

        # Use Bokeh for rendering
        plot_1d = build_1d_bokeh_figure_single_visit(
            datastore=datastore,
            base_collection=base_collection,
            visit=visit,
            pfsConfig=loaded_visit.pfsConfig,
            fiber_ids=fibers,
            bin_size=bin_size,
        )
        state["plot_1d"] = plot_1d

        bokeh_pane = pn.pane.Bokeh(plot_1d.figure, sizing_mode="scale_width")
        pane_1d.objects = [
            pn.Row(pn.pane.HTML("Binning (pixels):", align="center"), bin_1d_sel),
            bokeh_pane,
        ]
        status_text.object = f"**1D plot created for visit {visit}**"
        skipped = plot_1d.skipped_fiber_ids
        if skipped:
            pn.state.notifications.warning(
                f"No spectrum in pfsMerged, not plotted: {describe_fibers(skipped)}",
                duration=6000,
            )
            logger.warning(f"Visit {visit}: no pfsMerged spectrum for fibers {skipped}")
        pn.state.notifications.success("1D plot created", duration=2000)

        plotted = [t.fiber_id for t in plot_1d.traces]
        log_md.object = f"""**1D plot created**
- visit: {visit}
- fibers plotted: {describe_fibers(plotted)}
- fibers without a spectrum (not plotted): {describe_fibers(skipped) if skipped else 'none'}
- bin size: {bin_size} px
"""
    except Exception as e:
        state["plot_1d"] = None
        error_pane = pn.pane.Markdown(f"**Error:** {e}")
        pane_1d.objects = [error_pane]
        pn.state.notifications.error(f"Failed to show 1D spectra: {e}", duration=5000)
        logger.exception(f"Failed to show 1D spectra: {e}")
        status_text.object = "**Error creating 1D plot**"
    finally:
        toggle_buttons(disabled=False, include_load=True)

        # Log execution time
        elapsed_time = time.time() - start_time
        logger.info(f"Show 1D Spectra completed in {elapsed_time:.2f} seconds")


def on_bin_1d_change(event):
    """Rebin the current 1D spectra plot when the bin size changes

    Parameters
    ----------
    event : param.parameterized.Event
        Widget value change event; ``event.new`` is the bin size in pixels
    """
    plot_1d = get_session_state()["plot_1d"]
    if plot_1d is None:
        return

    # With --num-threads this watcher runs in a worker thread without the
    # Bokeh document lock, so model writes must go through unlocked().
    with pn.io.unlocked():
        plot_1d.apply_binning(event.new)
    log_md.object = f"""**1D plot rebinned**
- visit: {plot_1d.visit}
- bin size: {event.new} px
"""


def plot_1d_image_callback(event=None):
    """Create 2D representation of all 1D spectra

    Creates a 2D image where each row represents one fiber's 1D spectrum.
    Uses HoloViews for interactive visualization with zoom and pan.

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)

    Notes
    -----
    Always displays all fibers. The selected fibers are marked at the right
    edge of the image.
    Automatically switches to 1D Image tab after successful creation.
    """
    start_time = time.time()

    state = get_session_state()

    loaded_visit = state["loaded_visit"]
    if loaded_visit is None:
        pn.state.notifications.warning("Load data first.", duration=3000)
        return

    # Disable all buttons during processing
    toggle_buttons(disabled=True, include_load=True)

    visit = loaded_visit.visit
    range_mode = range_1d_image_sel.value

    try:
        # Show loading spinner in 1D Image tab
        show_loading_spinner("Creating 1D spectra image...", tab_index=2)
        tabs.active = 2  # Switch to 1D Image tab to show spinner

        status_text.object = "**Creating 1D spectra image...**"

        # Get session configuration
        datastore, base_collection, _, _ = get_config()

        # Build 1D spectra as 2D image
        clear_color_mappers("1d_image")
        clear_fiber_marks("1d_image")
        hv_img = build_1d_spectra_as_image(
            datastore=datastore,
            base_collection=base_collection,
            visit=visit,
            range_mode=range_mode,
            on_mapper=make_mapper_registrar("1d_image"),
            on_marks=make_marks_registrar("1d_image"),
        )
        update_marks_note()

        # Replace spinner with image in one atomic operation
        hv_pane = pn.pane.HoloViews(hv_img, backend="bokeh")
        pane_1d_image.objects = [
            pn.Row(
                pn.pane.HTML("Display range:", align="center"),
                range_1d_image_sel,
                marks_note_1d_image,
            ),
            hv_pane,
        ]
        status_text.object = f"**1D spectra image created for visit {visit}**"
        pn.state.notifications.success("1D spectra image created", duration=2000)

        log_md.object = f"""**1D spectra image created**
- visit: {visit}
- fibers: all fibers
- display range: {range_mode}
"""
    except Exception as e:
        error_pane = pn.pane.Markdown(f"**Error:** {e}")
        pane_1d_image.objects = [error_pane]
        pn.state.notifications.error(
            f"Failed to create 1D spectra image: {e}", duration=5000
        )
        logger.exception(f"Failed to create 1D spectra image: {e}")
        status_text.object = "**Error creating 1D spectra image**"
    finally:
        toggle_buttons(disabled=False, include_load=True)

        # Log execution time
        elapsed_time = time.time() - start_time
        logger.info(f"Show 1D Spectra Image completed in {elapsed_time:.2f} seconds")


def reset_app(event=None):
    """Reset application state

    Clears all plots, session state, and widget selections.
    Returns application to initial ready state.

    Parameters
    ----------
    event : panel.io.state.Event, optional
        Panel button click event (unused)

    Notes
    -----
    Disables plot buttons and re-enables Load Data button.
    Clears OB Code options and all selections.
    """
    pane_2d.objects = []
    pane_1d.objects = []
    pane_1d_image.objects = []
    get_session_state()["plot_1d"] = None
    clear_color_mappers()
    clear_fiber_marks()
    log_md.object = "**Reset.**"
    status_text.object = "**Ready**"

    clear_loaded_visit()

    # Disable plot buttons, enable Load Data and Reset
    btn_plot_2d.disabled = True
    btn_plot_1d.disabled = True
    btn_plot_1d_image.disabled = True
    btn_load_data.disabled = False
    btn_reset.disabled = False

    visit_mc.value = []


# --- Asynchronous visit discovery ---
def discover_visits_in_thread(
    doc, discover, deliver, datastore, base_collection, obsdate_utc
):
    """Discover the visits and hand the outcome to the session's document

    Target of the background thread. Bokeh clears the globals of this module
    when the session ends, and the thread can still be running then, so every
    name this function uses is an argument.

    Parameters
    ----------
    doc : bokeh.document.Document
        Document of the session that asked for the visits
    discover : callable
        Called as ``discover(datastore, base_collection, obsdate_utc)``. The
        app passes ``discover_visits``.
    deliver : callable
        Run on the document's next tick as ``deliver(visits, error)``, unless
        the session has ended. ``visits`` is the list of visits, or None if
        the discovery raised ``error``.
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    obsdate_utc : str
        Observation date in UTC (YYYY-MM-DD format)
    """
    try:
        visits, error = discover(datastore, base_collection, obsdate_utc), None
    except Exception as exc:
        visits, error = None, exc
    try:
        doc.add_next_tick_callback(lambda: deliver(visits, error))
    except AttributeError:
        # Document.destroy deletes the callback lists, so scheduling on an
        # ended session raises AttributeError.
        pass


def show_discovered_visits(visits, error):
    """Show the outcome of a visit discovery in the visit selector

    Parameters
    ----------
    visits : list of int or None
        Discovered visits, newest first. None if the discovery failed.
    error : Exception or None
        What the discovery raised, if it failed
    """
    if error is not None:
        logger.error(f"Visit discovery failed: {error}")
        visit_mc.placeholder = "Error loading visits"
        visit_mc.disabled = False
        pn.state.notifications.error(
            f"Failed to discover visits: {error}", duration=5000
        )
        return

    if not visits:
        logger.warning("No visits discovered. Visit list will be empty.")
        visit_mc.options = []
        visit_mc.value = []
        visit_mc.placeholder = "No visits found"
        visit_mc.disabled = False
        pn.state.notifications.warning(
            "No visits found for the specified date", duration=3000
        )
        return

    old_count = len(visit_mc.options)
    new_count = len(visits)

    visit_mc.options = visits
    visit_mc.placeholder = "Select a visit..."
    visit_mc.disabled = False
    if not all(visit in visits for visit in visit_mc.value):
        visit_mc.value = []

    if old_count == 0:
        pn.state.notifications.success(f"Found {new_count} visits", duration=2000)
        logger.info(f"Initial visit discovery: {new_count} visits")
    elif new_count > old_count:
        pn.state.notifications.success(
            f"Found {new_count - old_count} new visit(s) (total: {new_count})",
            duration=2000,
        )
        logger.info(
            f"Visit list updated: +{new_count - old_count} visits (total: {new_count})"
        )
    else:
        logger.info(f"Visit list refreshed: {new_count} visits (no changes)")


def start_visit_discovery():
    """Discover the visits of the session's observation date in a background thread

    The thread hands its outcome to ``show_discovered_visits``.
    """
    datastore, base_collection, obsdate_utc, _ = get_config()
    thread = threading.Thread(
        target=discover_visits_in_thread,
        args=(
            pn.state.curdoc,
            discover_visits,
            show_discovered_visits,
            datastore,
            base_collection,
            obsdate_utc,
        ),
        daemon=True,
    )
    get_session_state()["visit_discovery_thread"] = thread
    thread.start()


def trigger_visit_refresh():
    """Refresh the visit list unless a discovery is still running

    Called periodically if auto-refresh is enabled.
    """
    thread = get_session_state()["visit_discovery_thread"]
    if thread is not None and thread.is_alive():
        return

    logger.info("Auto-refreshing visit list...")
    pn.state.notifications.info("Updating visit list...", duration=3000)
    start_visit_discovery()


# --- Session initialization ---
def on_session_created():
    """Called when a new browser session starts (page load/reload)

    Reloads configuration from .env file, initializes session state,
    and starts background visit discovery. Sets up auto-refresh if enabled.
    """
    datastore, base_collection, obsdate_utc, refresh_interval = reload_config()
    logger.info(
        f"Session started with DATASTORE={datastore}, BASE_COLLECTION={base_collection}, "
        f"OBSDATE_UTC={obsdate_utc}, VISIT_REFRESH_INTERVAL={refresh_interval}s"
    )

    session_state = get_session_state()
    session_state["config"] = {
        "datastore": datastore,
        "base_collection": base_collection,
        "obsdate_utc": obsdate_utc,
        "refresh_interval": refresh_interval,
    }

    config_info_text.object = (
        f"**Datastore:** {datastore}<br>"
        f"**Base collection:** {base_collection}<br>"
        f"**Observation Date (UTC):** {obsdate_utc}"
    )

    pn.state.notifications.info("Configuration reloaded from .env file", duration=3000)

    visit_mc.placeholder = "Loading visits..."
    visit_mc.disabled = True
    visit_mc.options = []
    visit_mc.value = []

    logger.info("Starting initial visit discovery for this session...")
    start_visit_discovery()

    if refresh_interval > 0:
        pn.state.add_periodic_callback(
            trigger_visit_refresh, period=refresh_interval * 1000
        )
        logger.info(
            f"Auto-refresh enabled for this session: visit list every {refresh_interval} seconds"
        )


pn.state.onload(on_session_created)


# Connect callbacks
btn_load_data.on_click(load_data_callback)
btn_plot_2d.on_click(plot_2d_callback)
btn_plot_1d.on_click(plot_1d_callback)
btn_plot_1d_image.on_click(plot_1d_image_callback)
btn_reset.on_click(reset_app)
btn_clear_selection.on_click(clear_selection_callback)
obcode_mc.param.watch(on_obcode_change, "value")
fibers_mc.param.watch(on_fiber_change, "value")
# Not through on_fiber_change: that returns early while the app syncs widgets
fibers_mc.param.watch(schedule_fiber_marks_update, "value")
bin_1d_sel.param.watch(on_bin_1d_change, "value")
range_2d_sel.param.watch(lambda event: apply_display_range("2d", event), "value")
range_1d_image_sel.param.watch(
    lambda event: apply_display_range("1d_image", event), "value"
)


# --- Layout ---
sidebar = pn.Column(
    visit_mc,
    btn_load_data,
    pn.layout.Divider(),
    detmap_overlay_switch,
    spectro_cbg,
    pn.Column(btn_plot_2d),
    pn.layout.Divider(),
    pn.Column(btn_plot_1d_image),
    pn.layout.Divider(),
    # btn_clear_selection,
    obcode_mc,
    fibers_mc,
    pn.Column(
        pn.Row(btn_plot_1d, btn_clear_selection, sizing_mode="stretch_width"),
        sizing_mode="stretch_width",
    ),
    pn.layout.Divider(),
    pn.Column(btn_reset),
    pn.layout.Divider(),
    status_text,
    config_info_text,
    pn.layout.Divider(),
    btn_user_guide,
    btn_github,
    min_width=280,
    max_width=400,
    sizing_mode="stretch_width",
)

main = pn.Column(tabs, sizing_mode="stretch_both")

pn.template.FastListTemplate(
    title="PFS Quick Look",
    sidebar=[sidebar],
    main=[main],
    sidebar_width=320,
    raw_css=[
        """
        /* Local Variable Fonts */
        @font-face {
            font-family: 'Geist';
            src: url('assets/fonts/Geist-Variable.woff2') format('woff2');
            font-weight: 100 900;
            font-style: normal;
            font-display: swap;
        }

        @font-face {
            font-family: 'Geist Mono';
            src: url('assets/fonts/GeistMono-Variable.woff2') format('woff2');
            font-weight: 100 900;
            font-style: normal;
            font-display: swap;
        }

        /* Global Reset & Override */
        :root, body, .bk, .bk-root, :host {
            font-family: 'Geist', sans-serif !important;
            --body-font: 'Geist', sans-serif !important;
            --bk-font-family: 'Geist', sans-serif !important;

            /* monospace numbers and better visibility (tnum, cv05) */
            /* font-feature-settings: "tnum", "cv05" !important; */
        }

        /* Ensure MultiChoice widgets respect container width across all browsers */
        .bk-input.bk-input-group {
            box-sizing: border-box !important;
            max-width: 100% !important;
            width: 100% !important;
        }

        /* Ensure MultiChoice input fields don't overflow */
        .bk-input.bk-input-group input {
            box-sizing: border-box !important;
            max-width: 100% !important;
        }
        """
    ],
).servable()
