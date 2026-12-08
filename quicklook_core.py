#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from astropy.time import Time
import holoviews as hv
import numpy as np
import pandas as pd
from bokeh.models import (
    ColumnDataSource,
    CustomJS,
    FixedTicker,
    HoverTool,
    Legend,
    LegendItem,
    LinearAxis,
)
from bokeh.palettes import Category10_10
from bokeh.plotting import figure as bokeh_figure
from dotenv import load_dotenv
from joblib import Parallel, delayed
from display_range import (
    DEFAULT_DISPLAY_RANGE,
    DisplayStats,
    compute_display_stats,
    display_limits,
)
from fiber_marks import FiberTraces, mark_lines, row_marks, thin_traces
from loguru import logger
from screen_resolution import refresh_on_doubletap, screen_resolution
from spectrum_binning import bin_spectrum, error_band_patch, uniform_wavelength_columns
from target_magnitudes import BANDS, FLUX_FIELDS, build_magnitude_table

# Configure logger with INFO level
logger.remove()  # Remove default handler
# diagnose=False keeps the values of local variables out of tracebacks
logger.add(sys.stdout, level="INFO", diagnose=False)

# Enable Bokeh backend for HoloViews
hv.extension("bokeh")

# Disable WebGL for Firefox compatibility
# Root cause: Firefox WebGL raises "invalid width" error during image texture creation
# Error: (regl) invalid width in _set_image → texture → create2D (bokeh-gl.min.js)
# Chrome/Brave work fine, but we cannot control which browser users use
# Canvas renderer is more compatible across all browsers, especially with VPN
# TODO: Monitor Bokeh/HoloViews/Firefox updates for WebGL compatibility improvements
#       and consider re-enabling WebGL in the future for better performance
hv.renderer("bokeh").webgl = False
logger.info("HoloViews: WebGL disabled for cross-browser compatibility (Firefox/VPN)")

# --- LSST/PFS imports ---
try:
    from lsst.daf.butler import Butler, DatasetNotFoundError, Timespan
    from pfs.datamodel import FiberStatus, TargetType
    from pfs.drp.stella import SpectrumSet
    from pfs.drp.stella.subtractSky1d import subtractSky1d
    from pfs.utils.fiberids import FiberIds

    logger.info("LSST/PFS imports succeeded.")
except Exception as _import_err:
    logger.error(f"LSST/PFS imports failed: {_import_err}")
    raise _import_err


# --- Configuration helpers ---
def parse_obsdate_utc(env_value):
    """Parse PFS_OBSDATE_UTC value, handling 'TODAY' keyword.

    Parameters
    ----------
    env_value : str or None
        Value from PFS_OBSDATE_UTC environment variable.
        Special value 'TODAY' (case-insensitive) will be replaced with today's UTC date.

    Returns
    -------
    str
        Date string in YYYY-MM-DD format

    Notes
    -----
    - If env_value is None or empty, returns today's UTC date
    - If env_value equals 'TODAY' (case-insensitive), returns today's UTC date
    - Otherwise, returns env_value as-is (assumed to be YYYY-MM-DD format)

    Examples
    --------
    >>> parse_obsdate_utc("TODAY")  # Returns today's date
    '2025-11-15'
    >>> parse_obsdate_utc("2025-05-20")  # Returns as-is
    '2025-05-20'
    >>> parse_obsdate_utc(None)  # Returns today's date
    '2025-11-15'
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if env_value is None or env_value.strip() == "":
        return today

    if env_value.strip().upper() == "TODAY":
        logger.info(
            f"PFS_OBSDATE_UTC='TODAY' keyword detected, using today's date: {today}"
        )
        return today

    return env_value.strip()


# Load configuration file
load_dotenv(override=True, verbose=True)


def _config_from_environment():
    """Read the configuration from the environment, applying the defaults

    Returns
    -------
    tuple
        (datastore, base_collection, obsdate_utc, refresh_interval); the
        refresh interval is in seconds, 0 = disabled
    """
    return (
        os.environ.get("PFS_DATASTORE", "/work/datastore"),
        os.environ.get("PFS_BASE_COLLECTION", "u/obsproc/s25a/20250520b"),
        parse_obsdate_utc(os.environ.get("PFS_OBSDATE_UTC")),
        int(os.environ.get("PFS_VISIT_REFRESH_INTERVAL", "300")),
    )


DATASTORE, BASE_COLLECTION, OBSDATE_UTC, VISIT_REFRESH_INTERVAL = (
    _config_from_environment()
)

# Constants
MARK_COLOR = "#ff2d55"  # marks of the selected fibers on the 2D and 1D images
MARK_ALPHA = 0.9  # not 1: the page theme replaces a value that is Bokeh's default
ROW_MARKS_BORDER = 70  # px at the right of the 1D Image, so labels do not resize it
ARM_NAMES = {"b": "Blue", "r": "Red", "n": "NIR", "m": "Medium-Red"}


# --- Config reload function ---
def reload_config():
    """Reload .env file and return updated configuration

    Returns
    -------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    obsdate_utc : str
        Observation date in UTC (YYYY-MM-DD format)
    refresh_interval : int
        Auto-refresh interval in seconds

    Notes
    -----
    Called on each session start to allow runtime configuration changes
    without restarting the application. A key deleted from ``.env`` keeps its
    old value until the server restarts, because ``load_dotenv`` never removes
    a variable from the environment.
    """
    load_dotenv(override=True, verbose=True)
    datastore, base_collection, obsdate_utc, refresh_interval = (
        _config_from_environment()
    )
    logger.info(
        f"Config reloaded - DATASTORE: {datastore}, BASE_COLLECTION: {base_collection}, "
        f"OBSDATE_UTC: {obsdate_utc}, VISIT_REFRESH_INTERVAL: {refresh_interval}s"
    )
    return datastore, base_collection, obsdate_utc, refresh_interval


# --- Helpers ---
@contextmanager
def open_butler(datastore: str, base_collection: str, visit: int):
    """Open a Butler for the collection of a visit, and close it on exit

    A live Butler holds a registry connection until it is closed (#116, #142).
    Read the datasets inside the ``with`` block and work on them after it.

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    visit : int
        Visit number

    Yields
    ------
    Butler
        Butler instance for the specified visit collection
    """
    collection = os.path.join(base_collection, str(visit))
    with Butler(datastore, collections=[collection], writeable=False) as butler:
        yield butler


def discover_visits(datastore: str, base_collection: str, obsdate_utc: str):
    """
    List the visits of the base collection directory that were observed on a given date.

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name (e.g., "u/obsproc/s25a/20250520b")
    obsdate_utc : str
        UTC date in "YYYY-MM-DD" format on which the exposures started

    Raises
    ------
    ValueError
        If obsdate_utc is not a date

    Returns
    -------
    list of int
        Sorted list of available visit numbers in descending order (newest first)
    """
    logger.info(f"Discovering visits for date: {obsdate_utc}")

    # The visits of the base collection are its six-digit directories.
    # queryCollections finds the same visits, but it reads every collection of
    # the repository and starves the other threads while it does (#105).
    try:
        names = os.listdir(os.path.join(datastore, base_collection))
    except FileNotFoundError:
        logger.warning(f"No directory for base collection {base_collection}")
        return []
    all_visits = {int(name) for name in names if len(name) == 6 and name.isdigit()}
    if not all_visits:
        return []

    # A visit belongs to the UTC date on which its exposure started. OVERLAPS
    # also returns exposures that started the day before. visit.day_obs is the
    # TAI date of the start, one day late in the last 37 s of a UTC day.
    first = date.fromisoformat(obsdate_utc)
    day = Timespan(
        Time(first.isoformat(), scale="utc"),
        Time((first + timedelta(days=1)).isoformat(), scale="utc"),
    )
    # A live Butler holds a registry connection until it is closed (#116).
    with Butler(datastore, writeable=False) as butler:
        records = butler.registry.queryDimensionRecords(
            "visit",
            instrument="PFS",
            where="visit.timespan OVERLAPS day",
            bind={"day": day},
        )
        observed = {
            record.id for record in records if day.contains(record.timespan.begin)
        }

    visit_list = sorted(all_visits & observed, reverse=True)
    logger.info(
        f"Found {len(visit_list)} visits of {obsdate_utc} among {len(all_visits)}"
    )
    return visit_list


def load_visit_data(datastore: str, base_collection: str, visit: int):
    """Load visit data and create bidirectional mapping between OB Code and Fiber ID

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    visit : int
        Visit number

    Returns
    -------
    pfsConfig : PfsConfig
        PFS configuration object
    obcode_to_fibers_dict : dict
        Mapping from OB codes to lists of fiber IDs
    fiber_to_obcode_dict : dict
        Mapping from fiber IDs to OB codes
    """
    with open_butler(datastore, base_collection, visit) as b:
        pfsConfig = b.get("pfsConfig", visit=visit)

    # Create bidirectional mappings
    obcode_to_fibers = {}
    fiber_to_obcode = {}

    for fiber_id, ob_code in zip(pfsConfig.fiberId, pfsConfig.obCode):
        fiber_id_int = int(fiber_id)

        # OB Code -> Fiber IDs
        if ob_code not in obcode_to_fibers:
            obcode_to_fibers[ob_code] = []
        obcode_to_fibers[ob_code].append(fiber_id_int)

        # Fiber ID -> OB Code
        fiber_to_obcode[fiber_id_int] = ob_code

    # Sort fiber IDs for each OB code
    for ob_code in obcode_to_fibers:
        obcode_to_fibers[ob_code] = sorted(obcode_to_fibers[ob_code])

    logger.info(
        f"Loaded visit {visit}: {len(pfsConfig.fiberId)} fibers, {len(obcode_to_fibers)} OB codes"
    )

    return pfsConfig, obcode_to_fibers, fiber_to_obcode


def check_pfsmerged_exists(datastore: str, base_collection: str, visit: int):
    """
    Check if pfsMerged dataset exists for a given visit.

    This function validates that the pfsMerged data product is available for a visit.
    pfsMerged is typically the last data product to arrive in the reduction pipeline,
    so its absence indicates that visit processing may still be in progress.

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name (e.g., "u/obsproc/s25a/20250520b")
    visit : int
        Visit number to check

    Returns
    -------
    bool
        True if pfsMerged exists for the visit, False otherwise

    Notes
    -----
    - Uses Butler.exists() to check for pfsMerged dataset
    - Returns False on any error (conservative approach)
    - This check should be performed when user attempts to load a visit,
      not during visit discovery (to avoid performance impact)
    """
    try:
        with open_butler(datastore, base_collection, visit) as butler:
            exists = butler.exists("pfsMerged", {"visit": visit})

        if not exists:
            logger.warning(
                f"Visit {visit}: pfsMerged not found - data reduction may still be in progress"
            )
            return False

        logger.debug(f"Visit {visit}: pfsMerged exists")
        return True

    except Exception as e:
        logger.warning(f"Visit {visit}: Failed to check pfsMerged existence: {e}")
        return False


def create_pfsconfig_dataframe(pfs_config):
    """Create DataFrame from pfsConfig for Tabulator display

    Extracts key fiber configuration parameters from pfsConfig object
    and returns them as a pandas DataFrame suitable for display in
    Panel Tabulator widget.

    Parameters
    ----------
    pfs_config : pfs.datamodel.PfsConfig
        PfsConfig object containing fiber configuration

    Returns
    -------
    pd.DataFrame
        DataFrame with columns: fiberId, spectrograph, objId, obCode, ra, dec,
        mag_g, mag_r, mag_i, mag_z, mag_y, catId, targetType, fiberStatus,
        proposalId.
        Sorted by fiberId for easier navigation.

    Notes
    -----
    - Enum fields (targetType, fiberStatus) are converted to string names
    - Bytes-type fields (obCode, proposalId) are decoded to UTF-8 strings
    - Large integers (objId) are converted to strings for Bokeh compatibility
    - Spectrograph ID is derived from fiberId using pfs.utils.fiberids.FiberIds
    - The mag_* columns are float64 AB magnitudes. All five are always present,
      with NaN where the fiber has no magnitude in that band. They come from
      the flux fields and the filterNames of pfsConfig, see
      ``target_magnitudes``
    - Filter names that have no band (for example ``u_sdss``) are logged once
      as one warning
    - DataFrame is sorted by fiberId in ascending order
    """
    # Get spectrograph ID mapping from fiber ID
    gfm = FiberIds()

    # Create a mapping from fiberId to spectrograph
    # FiberIds().fiberId is the full list of fiber IDs (1-2604)
    # FiberIds().spectrographId is the corresponding spectrograph ID (1-4)
    fiberid_to_spectrograph = dict(zip(gfm.fiberId, gfm.spectrographId))

    fluxes = {field: getattr(pfs_config, field) for field in FLUX_FIELDS}
    magnitudes, unmapped = build_magnitude_table(pfs_config.filterNames, fluxes)
    if unmapped:
        logger.warning(
            "Filter names with no band, left out of the magnitude columns: "
            f"{sorted(unmapped)}"
        )

    data = {
        "fiberId": pfs_config.fiberId.astype(np.int32),
        "spectrograph": [
            fiberid_to_spectrograph.get(fid, -1) for fid in pfs_config.fiberId
        ],
        "objId": pfs_config.objId.astype(
            str
        ),  # Convert large int64 to string for Bokeh compatibility
        "obCode": [
            code.decode("utf-8") if isinstance(code, bytes) else code
            for code in pfs_config.obCode
        ],
        "ra": pfs_config.ra.astype(np.float64),
        "dec": pfs_config.dec.astype(np.float64),
        **{f"mag_{band}": magnitudes[band] for band in BANDS},
        "catId": pfs_config.catId.astype(np.int32),
        "targetType": [TargetType(tt).name for tt in pfs_config.targetType],
        "fiberStatus": [FiberStatus(fs).name for fs in pfs_config.fiberStatus],
        "proposalId": [
            pid.decode("utf-8") if isinstance(pid, bytes) else pid
            for pid in pfs_config.proposalId
        ],
    }

    df = pd.DataFrame(data)

    # Sort by fiberId for easier navigation
    df = df.sort_values("fiberId").reset_index(drop=True)

    return df


# --- 2D image builder ---


def _create_detectormap_overlay(det_map, height, width, arm, spectrograph):
    """Create fiber ID and wavelength maps from detectorMap

    This function generates 2D arrays mapping each pixel to its fiber ID and wavelength.
    A Voronoi-style assignment is computed row-by-row to avoid allocating large
    (width × nFibers × chunk) tensors that previously exhausted memory.

    Parameters
    ----------
    det_map : DetectorMap
        DetectorMap object from Butler
    height : int
        Image height in pixels
    width : int
        Image width in pixels
    arm : str
        Arm name ('b', 'r', 'n', or 'm')
    spectrograph : int
        Spectrograph number (1-4)

    Returns
    -------
    fiber_id_map : numpy.ndarray
        2D array of fiber IDs for each pixel
    wavelength_map : numpy.ndarray
        2D array of wavelengths for each pixel

    Raises
    ------
    ValueError
        If detectorMap dimensions do not match image dimensions

    Notes
    -----
    Performance optimization uses detectorMap's vectorized methods to fetch per-row
    center positions and wavelengths, while keeping the assignment streaming in Y.
    """
    logger.info(f"Creating detectorMap overlay for arm {arm}, SM{spectrograph}")

    # Get ALL fiber data at once (fully vectorized!)
    # Shape: (nFibers,) - actual fiber ID for each fiber index
    fiber_ids_array = det_map.getFiberId()
    # Shape: (nFibers, nY) - X-center for each fiber at each Y coordinate
    x_centers_all = det_map.getXCenter()
    # Shape: (nFibers, nY) - wavelength for each fiber at each Y coordinate
    wavelengths_all = det_map.getWavelength()

    nFibers, nY = x_centers_all.shape
    logger.debug(
        f"Arm {arm}, SM{spectrograph}: Processing {nFibers} fibers × {nY} Y-pixels "
        f"= {nFibers * nY:,} data points (vectorized)"
    )

    # Validate dimensions - raise error if mismatch
    if nY != height:
        raise ValueError(
            f"DetectorMap Y-dimension mismatch for arm {arm}, SM{spectrograph}: "
            f"detectorMap has {nY} rows but image has {height} rows"
        )

    if len(fiber_ids_array) != nFibers:
        raise ValueError(
            f"Fiber ID array size mismatch for arm {arm}, SM{spectrograph}: "
            f"getFiberId() returned {len(fiber_ids_array)} IDs but expected {nFibers}"
        )

    # Initialize output arrays using compact dtypes
    INVALID_FIBER_ID = np.uint16(0)
    fiber_id_map = np.full((height, width), INVALID_FIBER_ID, dtype=np.uint16)
    wavelength_map = np.full((height, width), np.nan, dtype=np.float32)

    # Create X pixel coordinates array (reused for every row)
    x_pixels = np.arange(width, dtype=np.float64)

    # Process each detector row independently to keep memory bounded
    log_every = max(1, height // 10)
    for y in range(height):
        if y % log_every == 0:
            logger.debug(f"Arm {arm}, SM{spectrograph}: Processing row {y+1}/{height}")

        x_centers_row = x_centers_all[:, y]
        wavelengths_row = wavelengths_all[:, y]
        valid = np.isfinite(x_centers_row) & np.isfinite(wavelengths_row)

        if not np.any(valid):
            continue  # Nothing to assign for this row

        x_valid = x_centers_row[valid]
        fiber_ids_valid = fiber_ids_array[valid]
        wavelengths_valid = wavelengths_row[valid]

        order = np.argsort(x_valid)
        x_sorted = x_valid[order]
        fiber_sorted = fiber_ids_valid[order]
        wavelengths_sorted = wavelengths_valid[order]

        # Build Voronoi boundaries between neighboring fibers
        boundaries = np.empty(len(x_sorted) + 1, dtype=np.float64)
        boundaries[1:-1] = 0.5 * (x_sorted[:-1] + x_sorted[1:])
        boundaries[0] = -np.inf
        boundaries[-1] = np.inf

        assignment_idx = np.searchsorted(boundaries, x_pixels, side="right") - 1
        assignment_idx = np.clip(assignment_idx, 0, len(x_sorted) - 1)

        fiber_id_map[y, :] = fiber_sorted[assignment_idx].astype(np.uint16, copy=False)
        wavelength_map[y, :] = wavelengths_sorted[assignment_idx].astype(
            np.float32, copy=False
        )

    # Count valid pixels
    valid_pixels = np.count_nonzero(fiber_id_map)
    total_pixels = height * width

    if valid_pixels == 0:
        logger.warning(
            f"Arm {arm}, SM{spectrograph}: DetectorMap overlay has no valid pixels"
        )
        return None, None

    fiber_ids_valid = fiber_id_map[fiber_id_map > 0]
    wavelength_valid = wavelength_map[np.isfinite(wavelength_map)]

    if wavelength_valid.size == 0:
        wavelength_summary = "no valid wavelengths"
    else:
        wavelength_summary = (
            f"Wavelength range: [{np.nanmin(wavelength_valid):.2f}, "
            f"{np.nanmax(wavelength_valid):.2f}] nm"
        )

    logger.info(
        f"Arm {arm}, SM{spectrograph}: Created detectorMap overlay - "
        f"Valid pixels: {valid_pixels}/{total_pixels} "
        f"({100*valid_pixels/total_pixels:.1f}%), "
        f"Fiber ID range: [{int(np.min(fiber_ids_valid))}, {int(np.max(fiber_ids_valid))}], "
        f"{wavelength_summary}"
    )

    return fiber_id_map, wavelength_map


@dataclass(frozen=True, eq=False)
class ArmImage:
    """Sky-subtracted 2D image of one arm of one spectrograph

    The overlay maps are either both arrays or both None. ``traces`` is None
    when the image comes without trace centres.
    """

    spectrograph: int
    arm: str
    array: np.ndarray
    stats: DisplayStats
    fiber_id_map: np.ndarray | None = None
    wavelength_map: np.ndarray | None = None
    traces: FiberTraces | None = None


@dataclass(frozen=True)
class MissingArm:
    """An arm that the visit has no data for"""

    spectrograph: int
    arm: str


@dataclass(frozen=True)
class FailedArm:
    """An arm whose 2D image could not be built"""

    spectrograph: int
    arm: str
    error: str


def _build_single_2d_array(
    datastore: str,
    base_collection: str,
    visit: int,
    spectrograph: int,
    arm: str,
    enable_detmap_overlay: bool = False,
    pfsConfig_preloaded=None,
):
    """Build the 2D image of a single arm/spectrograph combination

    Helper function for parallel processing. The result is pickle-able
    (numpy arrays, not HoloViews objects).

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    visit : int
        Visit number
    spectrograph : int
        Spectrograph number (1-4)
    arm : str
        Arm name ('b', 'r', 'n', or 'm')
    enable_detmap_overlay : bool, optional
        Whether to enable detector map overlay (fiber ID and wavelength mapping). Default is False.
    pfsConfig_preloaded : pfs.datamodel.PfsConfig, optional
        Pre-loaded pfsConfig object to avoid redundant Butler.get() calls.
        If provided, skips loading pfsConfig from Butler (saves ~0.177s per arm).
        Default is None (load from Butler).

    Returns
    -------
    ArmImage, MissingArm or FailedArm
        The image as a raw float32 array with its display statistics,
        ``MissingArm`` if the Butler has no dataset for the arm, or
        ``FailedArm`` with the error message.
    """
    try:
        data_id = dict(visit=visit, spectrograph=spectrograph, arm=arm)

        # Each worker opens its own Butler. A Butler's database connection
        # cannot be shared between workers.
        with open_butler(datastore, base_collection, visit) as b:
            # Use pre-loaded pfsConfig if available (optimization to avoid redundant loads)
            if pfsConfig_preloaded is not None:
                pfs_config = pfsConfig_preloaded
                logger.debug(
                    f"Using pre-loaded pfsConfig for arm {arm}, SM{spectrograph}"
                )
            else:
                pfs_config = b.get("pfsConfig", data_id)
                logger.debug(
                    f"Loaded pfsConfig from Butler for arm {arm}, SM{spectrograph}"
                )
            exp = b.get("calexp", data_id)
            det_map = b.get("detectorMap", data_id)
            pfs_arm = b.get("pfsArm", data_id)
            sky1d = b.get("sky1d", data_id)
            profiles = b.get("fiberProfiles", data_id)

        subtractSky1d(pfs_arm, pfs_config, sky1d)
        pfs_arm.flux = pfs_arm.sky

        spectra = SpectrumSet.fromPfsArm(pfs_arm)
        traces = profiles.makeFiberTracesFromDetectorMap(det_map)
        image = spectra.makeImage(exp.getDimensions(), traces)

        del spectra

        exp.image -= image

        # Get numpy array with compact dtype
        image_array = exp.image.array.astype(np.float32)

        # Display-range statistics are computed here, in the worker
        display_stats = compute_display_stats(image_array)

        height, width = image_array.shape
        logger.info(
            f"Arm {arm}, SM{spectrograph}: Array shape = {image_array.shape} -> height={height}, width={width}"
        )

        if enable_detmap_overlay:
            fiber_id_map, wavelength_map = _create_detectormap_overlay(
                det_map, height, width, arm, spectrograph
            )
        else:
            fiber_id_map = wavelength_map = None

        # The marks of the selected fibers do not depend on the overlay switch.
        trace_centres = thin_traces(det_map.getFiberId(), det_map.getXCenter())

        return ArmImage(
            spectrograph,
            arm,
            image_array,
            display_stats,
            fiber_id_map,
            wavelength_map,
            trace_centres,
        )

    except DatasetNotFoundError as e:
        logger.warning(f"Data not available for arm {arm}, SM{spectrograph}: {e}")
        return MissingArm(spectrograph, arm)
    except Exception as e:
        logger.error(f"Failed to build 2D array for arm {arm}, SM{spectrograph}: {e}")
        return FailedArm(spectrograph, arm, str(e))


def build_2d_arrays_multi_spectrograph(
    datastore: str,
    base_collection: str,
    visit: int,
    spectrographs: list[int],
    arms: list[str],
    enable_detmap_overlay: bool = False,
    n_jobs: int = 16,
    pfsConfig_preloaded=None,
):
    """Build the 2D image of every (spectrograph, arm) pair with one Parallel call

    Returns
    -------
    list of ArmImage, MissingArm or FailedArm
        One result per pair, ordered by spectrograph and then as in ``arms``
    """

    if not spectrographs:
        raise ValueError("At least one spectrograph must be specified")
    if not arms:
        raise ValueError("At least one arm must be specified")

    logger.info(
        f"Building 2D arrays for {len(spectrographs) * len(arms)} task(s) (n_jobs={n_jobs})"
    )
    return Parallel(n_jobs=n_jobs, verbose=10)(
        delayed(_build_single_2d_array)(
            datastore,
            base_collection,
            visit,
            spectrograph,
            arm,
            enable_detmap_overlay,
            pfsConfig_preloaded,
        )
        for spectrograph in spectrographs
        for arm in arms
    )


# Class of <body> while a drag on a plot is in progress
DRAGGING_CLASS = "pfs-dragging"

_DRAGGING_JS = (
    f'document.body.classList.toggle("{DRAGGING_CLASS}", '
    'cb_obj.event_name === "panstart")'
)

# Bokeh puts a hover tooltip one arrow length away from the pointer and reads
# that length from these CSS variables. Without the arrow (hide_hover_arrow)
# the length is only the gap that keeps the tooltip off the pixels around the
# pointer. The tooltip element is a child of <body>, so only page-level CSS
# reaches it.
HOVER_TOOLTIP_CSS = f"""
.bk-Tooltip:not(.bk-show-arrow) {{
  --tooltip-arrow-width: 32px;
  --tooltip-arrow-height: 32px;
}}
body.{DRAGGING_CLASS} .bk-Tooltip.bk-non-interactive {{
  visibility: hidden;
}}
"""


def hide_hover_arrow(plot, element):
    """HoloViews plot hook that removes the arrow of the hover tooltip.

    The tip of the arrow sits on the pointer, so the arrow and the tooltip
    behind it cover the pixels that the user points at.
    ``HOVER_TOOLTIP_CSS`` moves a tooltip without an arrow away from them.

    Parameters
    ----------
    plot : holoviews.plotting.bokeh.element.ElementPlot
        Plot with a hover tool
    element : holoviews.Element
        Element of the plot (unused)
    """
    plot.handles["hover"].show_arrow = False


def hide_tooltip_while_dragging(fig):
    """Hide the hover tooltip of the page while a drag on a figure is in progress.

    In the right half of a plot the tooltip sits at the left of the pointer
    and covers the rectangle of a box zoom to the lower right (#155). The
    figure puts ``DRAGGING_CLASS`` on <body> between ``panstart`` and
    ``panend``, and ``HOVER_TOOLTIP_CSS`` hides the tooltip under that class.

    Parameters
    ----------
    fig : bokeh.models.Plot
        Figure that gets the callback. HoloViews runs hooks on every render,
        so the callback is attached only once per figure.
    """
    if any(cb.code == _DRAGGING_JS for cb in fig.js_event_callbacks.get("panstart", [])):
        return
    callback = CustomJS(code=_DRAGGING_JS)
    fig.js_on_event("panstart", callback)
    fig.js_on_event("panend", callback)


def _color_mapper_hook(on_mapper, key, stats):
    """Build a HoloViews plot hook that hands the Bokeh color mapper to on_mapper."""

    def hook(plot, element):
        on_mapper(key, plot.handles["color_mapper"], stats)

    return hook


def _fiber_marks_hook(on_marks, key, traces):
    """Build a plot hook that draws the fiber marks once for each figure."""

    def hook(plot, element):
        fig = plot.state
        if fig.select_one({"name": "fiber_marks"}) is not None:
            return
        source = ColumnDataSource(data={"xs": [], "ys": []})

        def draw(fiber_ids):
            source.data = mark_lines(traces, fiber_ids)

        on_marks(key, draw)
        fig.multi_line(
            "xs",
            "ys",
            source=source,
            name="fiber_marks",
            line_color=MARK_COLOR,
            line_width=1,
            line_alpha=MARK_ALPHA,
        )

    return hook


def _row_marks_hook(on_marks, key, row_fiber_ids):
    """Build a plot hook that adds the fiber marks of the 1D Image once

    The marks are the ticks of an axis at the right edge of the image, so
    they cover no data. The rows of the 1D Image have no gap between them.
    """

    def hook(plot, element):
        fig = plot.state
        # HoloViews resets the border on every update, before the hooks run
        fig.min_border_right = ROW_MARKS_BORDER
        if fig.select_one({"name": "fiber_marks"}) is not None:
            return
        ticker = FixedTicker(ticks=[])
        axis = LinearAxis(
            name="fiber_marks",
            ticker=ticker,
            axis_line_color=None,
            minor_tick_line_color=None,
            major_tick_line_color=MARK_COLOR,
            # The template's theme fades axis ticks to 0.5. It leaves a value
            # alone that differs from Bokeh's default of 1.
            major_tick_line_alpha=MARK_ALPHA,
            major_tick_line_width=2,
            major_tick_in=0,
            major_tick_out=10,
            major_label_text_color=MARK_COLOR,
        )

        def draw(fiber_ids):
            marks = row_marks(row_fiber_ids, fiber_ids)
            axis.major_label_overrides = marks
            ticker.ticks = list(marks)

        on_marks(key, draw)
        fig.add_layout(axis, "right")

    return hook


def create_arm_view(
    arm_image, range_mode=DEFAULT_DISPLAY_RANGE, on_mapper=None, on_marks=None
):
    """
    Create the HoloViews view of one arm image.
    Must be called in main thread (HoloViews objects are not pickle-able).

    The view is a DynamicMap that resamples the full-resolution image to
    the plot's window and frame size (``screen_resolution``), so the browser
    never receives more than about one pixel per screen pixel. ``on_mapper``
    therefore runs on every re-render, not once.

    The image carries raw values only. The color limits come from the
    display statistics and ``range_mode``, so the range can later be changed
    on the client by updating the Bokeh color mapper.

    Parameters
    ----------
    arm_image : ArmImage
        Image of one arm, from ``build_2d_arrays_multi_spectrograph``
    range_mode : str, optional
        Initial display range mode (see ``display_range.DISPLAY_RANGE_MODES``)
    on_mapper : callable, optional
        Called as ``on_mapper(key, color_mapper, stats)`` when the plot is
        rendered, with ``key = f"{arm}{spectrograph}"``.
    on_marks : callable, optional
        Called as ``on_marks(key, draw)`` when the plot is first rendered,
        with the same key. ``draw(fiber_ids)`` replaces the lines that mark
        the traces of those fibers on the image, as ``mark_lines`` builds
        them. Call it once for the first marks, and again to move them.
        Nothing is drawn without ``on_marks``, or if the image has no traces.

    Returns
    -------
    hv.DynamicMap
        Screen-resolution view of the image
    """
    arm, spectrograph = arm_image.arm, arm_image.spectrograph
    height, width = arm_image.array.shape

    # Flip vertically so (0,0) is at lower-left corner (astronomical convention)
    flipped_raw = np.flipud(arm_image.array).astype(np.float32, copy=False)

    fiber_id_map, wavelength_map = arm_image.fiber_id_map, arm_image.wavelength_map
    detmap_enabled = fiber_id_map is not None

    if detmap_enabled:
        combined_data = np.stack(
            [
                flipped_raw,
                np.flipud(fiber_id_map).astype(np.float32, copy=False),
                np.flipud(wavelength_map).astype(np.float32, copy=False),
            ],
            axis=-1,
        )
        vdims_list = ["raw_value", "fiber_id", "wavelength"]
    else:
        combined_data = flipped_raw
        vdims_list = ["raw_value"]

    # Set bounds: (left, bottom, right, top)
    img = hv.Image(
        combined_data,
        bounds=(0, 0, width, height),
        kdims=["x", "y"],
        vdims=vdims_list,
    )

    lookup_vdims = ("fiber_id", "wavelength") if detmap_enabled else ()
    view = screen_resolution(img, lookup_vdims)
    BASE_SIZE = 512
    aspect_ratio = width / height
    plot_width, plot_height = (
        (BASE_SIZE, int(BASE_SIZE / aspect_ratio))
        if aspect_ratio >= 1.0
        else (int(BASE_SIZE * aspect_ratio), BASE_SIZE)
    )
    logger.debug(
        f"{arm}: aspect={aspect_ratio:.3f}, plot={plot_width}x{plot_height}"
    )

    # Configure hover tooltips based on whether detector map is enabled
    if detmap_enabled:
        hover_tooltips = [
            ("X", "$x{0.0}"),
            ("Y", "$y{0.0}"),
            ("Raw Value", "@raw_value{0.2f}"),
            ("Fiber ID", "@fiber_id{int}"),
            ("Wavelength", "@wavelength{0.2f} nm"),
        ]
    else:
        hover_tooltips = [
            ("X", "$x{0.0}"),
            ("Y", "$y{0.0}"),
            ("Raw Value", "@raw_value{0.2f}"),
        ]

    stats = arm_image.stats
    hooks = [
        refresh_on_doubletap,
        hide_hover_arrow,
        lambda plot, element: hide_tooltip_while_dragging(plot.state),
    ] + (
        [_color_mapper_hook(on_mapper, f"{arm}{spectrograph}", stats)]
        if on_mapper is not None
        else []
    )
    if on_marks is not None and arm_image.traces is not None:
        hooks.append(_fiber_marks_hook(on_marks, f"{arm}{spectrograph}", arm_image.traces))

    view = view.opts(
        hv.opts.Image(
            cmap="cividis",
            clim=display_limits(stats, range_mode),
            colorbar=False,
            hooks=hooks,
            tools=[
                "box_zoom",
                "wheel_zoom",
                "pan",
                "undo",
                "redo",
                "reset",
                "save",
            ],
            active_tools=["box_zoom"],
            default_tools=[],  # Disable default tools to prevent duplicate tooltips
            hover_tooltips=hover_tooltips,
            frame_width=plot_width,
            frame_height=plot_height,
            data_aspect=1.0,  # 1:1 pixel aspect ratio
            title=f"{ARM_NAMES.get(arm, arm)} ({arm}{spectrograph})",
            xlabel="X (pixels)",
            ylabel="Y (pixels)",
            toolbar="above",
            axiswise=True,  # Disable axis linking between plots
            framewise=True,  # Each frame is independent
        )
    )
    return view


# --- Helper function for automatic y-axis range calculation ---
def compute_percentile_ylim(flux_arrays, mask_arrays, variance_arrays, mask_flags):
    """Calculate y-axis range from multiple fiber spectra using percentiles

    Collects the flux of the good pixels of all fibers and returns limits
    from its percentiles, so that outliers and bad pixels do not set the range.

    Parameters
    ----------
    flux_arrays : list of ndarray
        Flux array of each fiber
    mask_arrays : list of ndarray
        Integer mask array of each fiber, same lengths as ``flux_arrays``
    variance_arrays : list of ndarray
        Variance array of each fiber, same lengths as ``flux_arrays``
    mask_flags : int
        Mask bits that mark a bad pixel

    Returns
    -------
    tuple of float
        Y-axis limits as (ymin, ymax)

    Notes
    -----
    - A pixel is good if none of ``mask_flags`` is set and its variance is
      below the 95th percentile of the unmasked variances of its fiber
    - The limits are the 0.5th and 99.9th percentiles of the good flux, widened
      by 10% of their span below and 50% above (room for emission lines)
    - With fewer than 10 good pixels, the limits are the min and max of all flux
    """
    good_flux = []
    for flux, mask, variance in zip(flux_arrays, mask_arrays, variance_arrays):
        good = (mask & mask_flags) == 0
        if np.any(good):
            good &= variance < np.percentile(variance[good], 95)
            good_flux.append(flux[good])
    good_flux = np.concatenate(good_flux) if good_flux else np.empty(0)

    if len(good_flux) < 10:
        logger.warning(
            "Insufficient good pixels for percentile calculation, using min/max"
        )
        all_flux = np.concatenate(flux_arrays)
        return (float(np.min(all_flux)), float(np.max(all_flux)))

    p_low = np.percentile(good_flux, 0.5)
    p_high = np.percentile(good_flux, 99.9)

    span = p_high - p_low
    if span > 0:
        y_min = p_low - 0.1 * span
        y_max = p_high + 0.5 * span
    else:
        # All values are identical
        y_min = p_low - 100
        y_max = p_high + 100

    return (float(y_min), float(y_max))


@dataclass
class FiberTrace:
    """Raw spectrum of one fiber and the Bokeh sources that display it

    Attributes
    ----------
    fiber_id : int
        Fiber ID
    obj_id : str
        Object ID (string to avoid JavaScript integer overflow)
    ob_code : str
        OB code
    wavelength, flux, variance, mask : ndarray
        Raw pixel arrays from pfsMerged
    line_source : ColumnDataSource
        Source of the flux line (wavelength, flux, fiber_id, obj_id, ob_code)
    band_source : ColumnDataSource
        Source of the error band polygon (x, y; see ``error_band_patch``)
    """

    fiber_id: int
    obj_id: str
    ob_code: str
    wavelength: np.ndarray
    flux: np.ndarray
    variance: np.ndarray
    mask: np.ndarray
    line_source: ColumnDataSource
    band_source: ColumnDataSource


@dataclass
class Spectra1DPlot:
    """Bokeh figure of 1D spectra together with the data needed to rebin it

    Attributes
    ----------
    figure : bokeh.plotting.figure
        Plot whose line and band sources are rebinned
    traces : list of FiberTrace
        One entry per plotted fiber
    mask_flags : int
        Mask bits excluding a pixel from binning
    visit : int
        Visit number
    skipped_fiber_ids : list of int
        Requested fibers that pfsMerged has no spectrum for
    """

    figure: bokeh_figure
    traces: list[FiberTrace]
    mask_flags: int
    visit: int
    skipped_fiber_ids: list[int]

    def apply_binning(self, bin_size: int) -> None:
        """Rebin every line and band and show the bin size in the title

        Parameters
        ----------
        bin_size : int
            Number of consecutive pixels per bin (1 keeps every pixel)
        """
        for t in self.traces:
            wav, flx, var = bin_spectrum(
                t.wavelength, t.flux, t.variance, t.mask, bin_size, self.mask_flags
            )
            n = len(wav)
            t.line_source.data = dict(
                wavelength=wav,
                flux=flx,
                fiber_id=[t.fiber_id] * n,
                obj_id=[t.obj_id] * n,
                ob_code=[t.ob_code] * n,
            )
            band_x, band_y = error_band_patch(wav, flx, var)
            t.band_source.data = dict(x=band_x, y=band_y)

        suffix = f" (binned ×{bin_size})" if bin_size > 1 else ""
        self.figure.title.text = f"1D Spectra - visit={self.visit}{suffix}"


# --- 1D spectra builder using Bokeh (single visit) ---
def build_1d_bokeh_figure_single_visit(
    datastore: str,
    base_collection: str,
    visit: int,
    pfsConfig,
    fiber_ids,
    bin_size: int = 1,
) -> Spectra1DPlot:
    """Build interactive Bokeh plot for 1D spectra of selected fibers

    Creates multi-fiber overlay plot with error bands, interactive legend,
    and hover tooltips showing fiber metadata.

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    visit : int
        Visit number
    pfsConfig : pfs.datamodel.PfsConfig
        pfsConfig of the visit, for the object ID and OB code of each fiber
    fiber_ids : list of int
        Fiber IDs to display. A fiber without a spectrum in pfsMerged (for
        example an engineering fiber) is skipped and listed in
        ``skipped_fiber_ids`` of the result.
    bin_size : int, optional
        Number of consecutive pixels averaged per plotted point (default 1)

    Returns
    -------
    Spectra1DPlot
        Figure plus per-fiber data; call ``apply_binning`` to rebin it. The
        y range comes from ``compute_percentile_ylim`` on the raw (unbinned)
        pixels.

    Raises
    ------
    ValueError
        If pfsMerged has no spectrum for any of ``fiber_ids``
    """
    with open_butler(datastore, base_collection, visit) as b:
        pfsMerged = b.get("pfsMerged", visit=visit)

    with_spectrum = {int(fid) for fid in pfsMerged.fiberId}
    skipped_fiber_ids = [fid for fid in fiber_ids if fid not in with_spectrum]
    fiber_ids = [fid for fid in fiber_ids if fid in with_spectrum]
    if not fiber_ids:
        raise ValueError(
            f"None of the {len(skipped_fiber_ids)} selected fibers has a spectrum "
            f"in pfsMerged of visit {visit}"
        )

    # Get mask flags for bad pixel identification
    # Following the original notebook approach: exclude NO_DATA, SAT, BAD, CR pixels
    mask_flags = pfsMerged.flags.get("NO_DATA", "SAT", "BAD", "CR")

    p = bokeh_figure(
        width=1400,
        height=500,
        title=f"1D Spectra - visit={visit}",
        x_axis_label="Wavelength (nm)",
        y_axis_label="Flux (electrons/nm)",
        tools="pan,wheel_zoom,box_zoom,undo,redo,reset,save",
        active_drag="box_zoom",
        sizing_mode="scale_width",
        toolbar_location="above",  # Display toolbar above the plot
    )

    hover = HoverTool(
        tooltips=[
            ("Fiber ID", "@fiber_id"),
            ("Object ID", "@obj_id"),
            ("OB Code", "@ob_code"),
            ("Wavelength", "@wavelength{0.2f} nm"),
            ("Flux", "@flux{0.2f}"),
        ]
    )
    p.add_tools(hover)
    hide_tooltip_while_dragging(p)

    colors = Category10_10

    legend_items = []
    traces = []
    line_renderers = []

    for i, fid in enumerate(fiber_ids):
        sel = pfsMerged.select(pfsConfig, fiberId=fid)
        wav = sel.wavelength[0]
        flx = sel.flux[0]
        var = sel.variance[0]
        msk = sel.mask[0]

        pfs_sel = pfsConfig.select(fiberId=fid)
        obj_id = str(
            pfs_sel.objId[0]
        )  # Convert to string to avoid JavaScript integer overflow
        ob_code = pfs_sel.obCode[0]

        color = colors[i % len(colors)]

        # Only the first fiber starts visible
        is_muted = i != 0

        # Filled by Spectra1DPlot.apply_binning() below
        line_source = ColumnDataSource(
            data=dict(wavelength=[], flux=[], fiber_id=[], obj_id=[], ob_code=[])
        )
        band_source = ColumnDataSource(data=dict(x=[], y=[]))
        traces.append(
            FiberTrace(
                fiber_id=fid,
                obj_id=obj_id,
                ob_code=ob_code,
                wavelength=wav,
                flux=flx,
                variance=var,
                mask=msk,
                line_source=line_source,
                band_source=band_source,
            )
        )

        line = p.line(
            "wavelength",
            "flux",
            source=line_source,
            line_width=2,
            alpha=0.85,
            color=color,
            name=f"fid={fid}",
            muted_alpha=0.1,
            muted_color=color,
        )
        line.muted = is_muted
        line_renderers.append(line)

        band = p.patch(
            x="x",
            y="y",
            source=band_source,
            level="underlay",
            fill_alpha=0.25,
            fill_color=color,
            line_alpha=0,
            muted_fill_alpha=0,
            muted_line_alpha=0,
        )
        band.muted = is_muted

        legend_items.append(LegendItem(label=f"fid={fid}", renderers=[line, band]))

    # Hit-test only the fiber lines: the bands and zero line lack the tooltip fields.
    hover.renderers = line_renderers

    p.line(
        [wav.min(), wav.max()],
        [0, 0],
        line_dash="dashed",
        color="black",
        line_width=1,
    )

    legend = Legend(items=legend_items, location="top_left", click_policy="mute")
    legend.label_text_font_size = "12pt"
    p.add_layout(legend, "right")

    ylim = compute_percentile_ylim(
        [t.flux for t in traces],
        [t.mask for t in traces],
        [t.variance for t in traces],
        mask_flags,
    )
    logger.info(f"Auto-calculated ylim: {ylim}")
    p.y_range.start = ylim[0]
    p.y_range.end = ylim[1]

    plot = Spectra1DPlot(
        figure=p,
        traces=traces,
        mask_flags=mask_flags,
        visit=visit,
        skipped_fiber_ids=skipped_fiber_ids,
    )
    plot.apply_binning(bin_size)
    return plot


# --- 1D spectra as 2D image (single visit) ---
def build_1d_spectra_as_image(
    datastore: str,
    base_collection: str,
    visit: int,
    range_mode: str = DEFAULT_DISPLAY_RANGE,
    on_mapper=None,
    on_marks=None,
):
    """
    Create a 2D image representation of all 1D spectra (similar to showAllSpectraAsImage).

    The image columns lie on a uniform wavelength grid. A non-uniform pfsMerged
    grid (m-arm visits) is resampled to its finest step by nearest neighbour,
    see ``spectrum_binning.uniform_wavelength_columns``. Display statistics are
    computed on the original pixels.

    Parameters
    ----------
    datastore : str
        Path to Butler datastore
    base_collection : str
        Base collection name
    visit : int
        Visit number
    range_mode : str, optional
        Initial display range mode (see ``display_range.DISPLAY_RANGE_MODES``)
    on_mapper : callable, optional
        Called as ``on_mapper("1d_image", color_mapper, stats)`` when the plot
        is rendered, so the range can be changed later without re-rendering.
    on_marks : callable, optional
        Called as ``on_marks("1d_image", draw)`` when the plot is first
        rendered. ``draw(fiber_ids)`` puts a red tick, labelled with the Fiber
        ID, at the right edge of the image for each of the fibers that the
        image holds. Call it again to move the ticks.

    Returns
    -------
    hv.DynamicMap
        DynamicMap that resamples the full-resolution image to the visible window
        and frame size (``screen_resolution``). Zoomed out, each screen row
        shows one real fiber of the several under it: ``fiberId`` names that
        fiber and ``flux`` is the mean of its pixels along wavelength only.
        Zoomed in to one row per fiber or closer, every fiber is shown.
    """
    with open_butler(datastore, base_collection, visit) as b:
        pfsMerged = b.get("pfsMerged", visit=visit)

    flux_array = pfsMerged.flux
    wavelength_array = pfsMerged.wavelength
    fiber_id_array = pfsMerged.fiberId

    n_fibers = len(fiber_id_array)

    logger.info(f"Creating 1D spectra image for {n_fibers} fibers")
    logger.info(f"Flux array shape: {flux_array.shape}")
    logger.info(
        f"Flux range (raw): [{flux_array.min():.2f}, {flux_array.max():.2f}]"
    )

    # Get wavelength range from the middle fiber (similar to showAllSpectraAsImage)
    ibar = n_fibers // 2
    lam0, lam1 = wavelength_array[ibar][0], wavelength_array[ibar][-1]

    logger.info(f"Wavelength range: {lam0:.2f} - {lam1:.2f} nm")

    flux_float = flux_array.astype(np.float32)
    stats = compute_display_stats(flux_float)
    flux_float = flux_float[:, uniform_wavelength_columns(wavelength_array[ibar])]
    n_wavelength = flux_float.shape[1]

    fid_min = fiber_id_array.min()
    fid_max = fiber_id_array.max()

    # Calculate pixel size for proper centering
    wavelength_step = (
        (lam1 - lam0) / (n_wavelength - 1) if n_wavelength > 1 else 1.0
    )
    # FiberId: spacing is 1 (consecutive integers)
    fid_step = 1.0

    logger.info(
        f"Creating full resolution image: {n_fibers} fibers × {n_wavelength} wavelengths = {n_fibers * n_wavelength} pixels"
    )
    logger.info(
        f"Pixel sizes: wavelength_step={wavelength_step:.3f} nm, fiberId_step={fid_step}"
    )

    # Flip array vertically so row 0 is at the bottom, like the 2D images
    flipped_flux = np.flipud(flux_float)

    # fiberId lookup array for the hover tool: each row holds its fiberId
    flipped_fiber_ids = np.flipud(fiber_id_array)
    fiber_id_2d = np.tile(flipped_fiber_ids[:, np.newaxis], (1, n_wavelength))

    # Stack flux and fiberId along a new axis for multiple vdims
    combined_data = np.stack(
        [flipped_flux, fiber_id_2d.astype(np.float32)], axis=-1
    )

    # Create HoloViews Image with wavelength and fiber index coordinates
    # bounds = (left, bottom, right, top) in data coordinates
    # NOTE: fiberIds are not continuous (has gaps), so Y-axis uses fiber INDEX (0 to n-1)
    # Similar to showAllSpectraAsImage: extent=(lam0, lam1, -0.5, n-1+0.5)
    # X-axis: wavelength (lam0 to lam1) with half-pixel extension for accuracy
    # Y-axis: fiber index (0 to n-1) with half-pixel extension
    img = hv.Image(
        combined_data,
        bounds=(
            lam0 - wavelength_step / 2,
            -0.5,  # Fiber index starts at 0
            lam1 + wavelength_step / 2,
            n_fibers - 0.5,  # Fiber index ends at n-1
        ),
        kdims=["wavelength", "fiber_index"],
        vdims=["flux", "fiberId"],
    )

    # Calculate plot dimensions
    plot_width = 1000  # Reduced from 1400 for better layout
    plot_height = max(200, min(500, int(n_fibers * 0.25)))

    logger.info(
        f"Created image: {n_fibers} fibers × {n_wavelength} wavelengths, plot size {plot_width}x{plot_height}"
    )

    hooks = [
        refresh_on_doubletap,
        hide_hover_arrow,
        lambda plot, element: hide_tooltip_while_dragging(plot.state),
    ] + (
        [_color_mapper_hook(on_mapper, "1d_image", stats)]
        if on_mapper is not None
        else []
    )
    if on_marks is not None:
        hooks.append(_row_marks_hook(on_marks, "1d_image", fiber_id_array))

    view = screen_resolution(
        img, lookup_vdims=("fiberId",), sampled_kdims=("fiber_index",)
    )

    # Apply options with hover_tooltips
    # NOTE: data_aspect=1.0 causes rendering issues with large non-square arrays
    # For 2D detector images (4k×4k square), data_aspect=1.0 works fine
    # For 1D spectra image (2604×11501 landscape), it prevents rendering
    view = view.opts(
        hv.opts.Image(
            cmap="cividis",
            clim=display_limits(stats, range_mode),
            colorbar=False,
            hooks=hooks,
            tools=[
                "hover",
                "box_zoom",
                "wheel_zoom",
                "pan",
                "undo",
                "redo",
                "reset",
                "save",
            ],
            active_tools=["box_zoom"],
            default_tools=[],
            frame_width=plot_width,
            frame_height=plot_height,
            # data_aspect removed - causes white screen with large landscape arrays
            xlabel="Wavelength (nm)",
            ylabel="Fiber Index",  # 0-based index, not fiberId (has gaps)
            title=f"1D Spectra as Image - Visit {visit} ({n_fibers} fibers, fiberIds {fid_min}-{fid_max})",
            toolbar="above",
            axiswise=True,  # Disable axis linking
            framewise=True,  # Each frame is independent
            hover_tooltips=[
                ("Wavelength", "$x{0.1f} nm"),
                ("Fiber Index", "$y{int}"),
                ("Fiber ID", "@fiberId"),
                ("Flux", "@flux{0.2f}"),
            ],
        )
    )

    logger.info("1D spectra image created successfully")
    return view
