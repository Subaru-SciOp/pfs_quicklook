"""AB magnitudes of the targets in the Target Info table.

Depends only on numpy so it can be imported without the LSST stack. The flux
of each target comes from the ``pfsConfig`` fields in nJy, and the band of
each slot comes from its filter name.
"""

import numpy as np

BANDS = ("g", "r", "i", "z", "y")

# The Gaia bands follow ``filter_category`` of the target uploader
# (Subaru-PFS/spt_target_uploader). The slot of a Gaia filter is not
# fixed (``sky_field_*`` designs store (g_gaia, bp_gaia, rp_gaia), the target
# uploader stores (bp_gaia, g_gaia, rp_gaia)), so only the name counts.
GAIA_BANDS = {"bp_gaia": "g", "g_gaia": "r", "rp_gaia": "i"}

NO_FILTER_NAMES = frozenset({"none", "nan", ""})

# Flux fields of a slot, in order of preference
FLUX_FIELDS = ("totalFlux", "psfFlux", "fiberFlux")

AB_ZERO_POINT_NJY = 31.4


def filter_band(name):
    """Map a filter name to a band

    Parameters
    ----------
    name : str
        Filter name, compared case-insensitively

    Returns
    -------
    no_filter : bool
        True when the name means "no filter" (``none``, ``None``, ``nan`` or
        an empty string)
    band : str or None
        The band, or None when there is no filter or the name has no band
        (for example ``u_sdss``)
    """
    key = str(name).strip().lower()
    if key in NO_FILTER_NAMES:
        return True, None
    if key in GAIA_BANDS:
        return False, GAIA_BANDS[key]
    return False, (key[0] if key[0] in BANDS else None)


def flux_to_ab_mag(flux):
    """Convert flux in nJy to AB magnitude

    Parameters
    ----------
    flux : array_like of float
        Flux in nJy

    Returns
    -------
    numpy.ndarray
        ``31.4 - 2.5 * log10(flux)``, NaN where the flux is not finite or not
        positive. Same shape as ``flux``, and no numpy warning is raised.
    """
    flux = np.asarray(flux, dtype=np.float64)
    valid = np.isfinite(flux) & (flux > 0)
    mag = np.full(flux.shape, np.nan)
    mag[valid] = AB_ZERO_POINT_NJY - 2.5 * np.log10(flux[valid])
    return mag


def build_magnitude_table(filter_names, fluxes):
    """Build the fiber x band table of AB magnitudes

    Parameters
    ----------
    filter_names : sequence of sequence of str
        Filter names of each fiber. A fiber can have no slot.
    fluxes : dict of str to sequence of sequence of float
        Flux in nJy for each field of `FLUX_FIELDS` that the pfsConfig has,
        with one list per fiber. A list can be shorter than the name list, and
        a missing slot has no flux. The first finite value among the fields is
        the flux of a slot.

    Returns
    -------
    table : dict of str to numpy.ndarray
        Band to float64 array of length n_fibers, NaN where the fiber has no
        magnitude in that band. When two slots of a fiber map to the same
        band, the first slot with a magnitude wins.
    unmapped : set of str
        Filter names that are not "no filter" and have no band.
    """
    table = {band: np.full(len(filter_names), np.nan) for band in BANDS}
    unmapped = set()
    for i, names in enumerate(filter_names):
        for slot, name in enumerate(names):
            no_filter, band = filter_band(name)
            if band is None:
                if not no_filter:
                    unmapped.add(str(name))
                continue
            if not np.isnan(table[band][i]):
                continue
            for field in FLUX_FIELDS:
                values = fluxes.get(field)
                row = values[i] if values is not None else ()
                flux = row[slot] if slot < len(row) else np.nan
                if np.isfinite(flux):
                    table[band][i] = flux_to_ab_mag(flux)
                    break
    return table, unmapped
