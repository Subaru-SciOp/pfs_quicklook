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
        Number of consecutive pixels per bin. 1 returns the inputs unchanged.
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
    non-finite flux/variance) gets NaN flux and variance.
    """
    if bin_size == 1:
        return wavelength, flux, variance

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
