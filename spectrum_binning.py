"""Pixel binning of 1D spectra"""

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
