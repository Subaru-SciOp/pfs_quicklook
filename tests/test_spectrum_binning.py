import numpy as np

from spectrum_binning import bin_spectrum

FLAGS = 0b1


def _spec(n):
    wl = np.arange(n, dtype=float)
    flux = np.arange(n, dtype=float) * 2
    var = np.ones(n)
    mask = np.zeros(n, dtype=int)
    return wl, flux, var, mask


def test_bin_size_one_is_identity():
    wl, flux, var, mask = _spec(7)
    out = bin_spectrum(wl, flux, var, mask, 1, FLAGS)
    assert out[0] is wl and out[1] is flux and out[2] is var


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
