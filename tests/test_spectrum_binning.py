import numpy as np

from spectrum_binning import bin_spectrum, error_band_patch

FLAGS = 0b1


def _spec(n):
    wl = np.arange(n, dtype=float)
    flux = np.arange(n, dtype=float) * 2
    var = np.ones(n)
    mask = np.zeros(n, dtype=int)
    return wl, flux, var, mask


def test_bin_size_one_keeps_pixels_and_blanks_excluded_ones():
    wl, flux, var, mask = _spec(5)
    mask[1] = FLAGS
    var[3] = np.inf
    wl_b, flux_b, var_b = bin_spectrum(wl, flux, var, mask, 1, FLAGS)
    np.testing.assert_array_equal(wl_b, wl)
    np.testing.assert_array_equal(flux_b, [0.0, np.nan, 4.0, np.nan, 8.0])
    np.testing.assert_array_equal(var_b, [1.0, np.nan, 1.0, np.nan, 1.0])


def test_partial_last_bin_kept():
    wl, flux, var, mask = _spec(7)
    wl_b, flux_b, var_b = bin_spectrum(wl, flux, var, mask, 3, FLAGS)
    assert len(wl_b) == len(flux_b) == len(var_b) == 3
    assert wl_b[-1] == 6.0
    assert flux_b[-1] == 12.0
    assert var_b[-1] == 1.0


def test_masked_and_nan_pixels_excluded():
    wl, flux, var, mask = _spec(6)
    mask[1] = FLAGS
    flux[4] = np.nan
    _, flux_b, var_b = bin_spectrum(wl, flux, var, mask, 3, FLAGS)
    assert flux_b[0] == (0 + 4) / 2
    assert var_b[0] == 2 / 2**2
    assert flux_b[1] == (6 + 10) / 2
    assert var_b[1] == 2 / 2**2


def test_unrelated_mask_bits_ignored():
    wl, flux, var, mask = _spec(4)
    mask[0] = 0b10
    _, flux_b, _ = bin_spectrum(wl, flux, var, mask, 2, FLAGS)
    assert flux_b[0] == 1.0


def test_fully_masked_bin_is_nan():
    wl, flux, var, mask = _spec(6)
    mask[3:] = FLAGS
    _, flux_b, var_b = bin_spectrum(wl, flux, var, mask, 3, FLAGS)
    assert np.isfinite(flux_b[0]) and np.isfinite(var_b[0])
    assert np.isnan(flux_b[1]) and np.isnan(var_b[1])


def test_constant_variance_scales_as_one_over_n():
    wl, flux, _, mask = _spec(20)
    var = np.full(20, 4.0)
    for n in (3, 5, 10):
        _, _, var_b = bin_spectrum(wl, flux, var, mask, n, FLAGS)
        full = 20 // n
        np.testing.assert_allclose(var_b[:full], 4.0 / n)


def test_wavelength_is_chunk_mean_including_masked():
    wl, flux, var, mask = _spec(6)
    mask[0] = FLAGS
    wl_b, _, _ = bin_spectrum(wl, flux, var, mask, 3, FLAGS)
    np.testing.assert_allclose(wl_b, [1.0, 4.0])


def test_error_band_leaves_gaps_empty():
    wl = np.arange(8, dtype=float)
    flux = np.array([1, 1, 1, np.nan, np.nan, 2, 2, 2], dtype=float)
    var = np.full(8, 0.25)
    x, y = error_band_patch(wl, flux, var)
    breaks = np.flatnonzero(np.isnan(x))
    assert len(breaks) == 1  # two polygons
    first, second = x[: breaks[0]], x[breaks[0] + 1 :]
    assert set(first) == {0.0, 1.0, 2.0}
    assert set(second) == {5.0, 6.0, 7.0}
    # lower edge then upper edge: flux -/+ 0.5
    np.testing.assert_array_equal(y[: breaks[0]], [0.5, 0.5, 0.5, 1.5, 1.5, 1.5])


def test_error_band_of_all_nan_spectrum_is_empty():
    x, y = error_band_patch(np.arange(3.0), np.full(3, np.nan), np.ones(3))
    assert x.size == 0 and y.size == 0
