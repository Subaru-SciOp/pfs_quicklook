"""Pixel binning and wavelength regridding of 1D spectra"""

import numpy as np


def bin_spectrum(wavelength, flux, variance, mask, bin_size, mask_flags):
    """Bin a 1D spectrum by averaging consecutive pixels

    Parameters
    ----------
    wavelength : ndarray
        Wavelength of each pixel
    flux : ndarray
        Flux of each pixel
    variance : ndarray
        Variance of each pixel
    mask : ndarray
        Bitmask of each pixel
    bin_size : int
        Number of consecutive pixels per bin. 1 keeps every pixel but still
        blanks the excluded ones.
    mask_flags : int
        Pixels with any of these mask bits set are excluded from the average

    Returns
    -------
    wavelength_b : ndarray
        Mean wavelength of all pixels in each bin
    flux_b : ndarray
        Mean flux of the good pixels in each bin
    variance_b : ndarray
        ``sum(variance_good) / n_good**2`` for each bin

    Notes
    -----
    The last partial bin is kept. A bin without good pixels (masked or
    non-finite flux/variance) gets NaN flux and variance, so the plot shows
    a gap there at every bin size.
    """
    n = len(flux)
    n_bins = -(-n // bin_size)
    pad = n_bins * bin_size - n

    good = ((mask & mask_flags) == 0) & np.isfinite(flux) & np.isfinite(variance)

    def chunk_sum(a):
        return np.pad(a, (0, pad)).reshape(n_bins, bin_size).sum(axis=1)

    wl_b = chunk_sum(np.asarray(wavelength, dtype=float)) / chunk_sum(np.ones(n))
    n_good = chunk_sum(good.astype(float))
    flux_sum = chunk_sum(np.where(good, flux, 0.0))
    var_sum = chunk_sum(np.where(good, variance, 0.0))

    has_good = n_good > 0
    safe_n = np.where(has_good, n_good, 1.0)
    flux_b = np.where(has_good, flux_sum / safe_n, np.nan)
    variance_b = np.where(has_good, var_sum / safe_n**2, np.nan)
    return wl_b, flux_b, variance_b


def error_band_patch(wavelength, flux, variance):
    """Outline of the flux ± 1σ band as NaN-separated polygons

    Bokeh's ``varea`` bridges NaN points, so a gap in the spectrum would
    still be covered by the band. A ``patch`` with NaN separators draws one
    polygon per run of finite points and leaves the gaps empty.

    Parameters
    ----------
    wavelength, flux, variance : ndarray
        Points of one (possibly binned) spectrum

    Returns
    -------
    x, y : ndarray
        Polygon vertices: for each run, the lower edge left to right and the
        upper edge right to left, with runs separated by NaN
    """
    err = np.sqrt(variance)
    lower, upper = flux - err, flux + err
    idx = np.flatnonzero(np.isfinite(lower) & np.isfinite(upper))
    if idx.size == 0:
        return np.array([]), np.array([])
    runs = np.split(idx, np.flatnonzero(np.diff(idx) != 1) + 1)
    xs, ys = [], []
    for r in runs:
        xs += [wavelength[r], wavelength[r][::-1], [np.nan]]
        ys += [lower[r], upper[r][::-1], [np.nan]]
    return np.concatenate(xs)[:-1], np.concatenate(ys)[:-1]


def uniform_wavelength_columns(wavelength):
    """Source pixel of each column of a uniform wavelength grid

    Parameters
    ----------
    wavelength : ndarray
        Increasing wavelength of each source pixel

    Returns
    -------
    columns : slice or ndarray of int
        Index along the source pixel axis, so ``flux[..., columns]`` has one
        column per uniform grid point. Column ``j`` sits at
        ``wavelength[0] + j * step`` with
        ``step = (wavelength[-1] - wavelength[0]) / (n_columns - 1)``.
        ``slice(None)`` when ``wavelength`` is already uniform, so indexing
        returns a view.

    Notes
    -----
    The grid counts as uniform when every pixel lies within 1% of a step of
    the straight line from the first to the last wavelength. Otherwise the
    step is the finest step of the input, or slightly finer when the span is
    not a whole number of finest steps (the column count is rounded up), and
    each column takes the nearest source pixel. Since no source step is finer
    than the grid step, every source pixel appears at least once.
    """
    wavelength = np.asarray(wavelength, dtype=float)
    n = wavelength.size
    lam0, lam1 = wavelength[0], wavelength[-1]
    linear = np.linspace(lam0, lam1, n)
    if np.abs(wavelength - linear).max() <= 0.01 * (lam1 - lam0) / (n - 1):
        return slice(None)

    # Round up so the grid step never exceeds the finest source step; the
    # tolerance absorbs float noise in a ratio that is a whole number.
    n_columns = int(np.ceil((lam1 - lam0) / np.diff(wavelength).min() - 1e-6)) + 1
    grid = np.linspace(lam0, lam1, n_columns)
    right = np.searchsorted(wavelength, grid).clip(1, n - 1)
    left = right - 1
    take_left = grid - wavelength[left] <= wavelength[right] - grid
    return np.where(take_left, left, right)
