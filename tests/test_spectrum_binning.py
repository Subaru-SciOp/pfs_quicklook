import numpy as np
import pytest

from spectrum_binning import bin_spectrum, error_band_patch, uniform_wavelength_columns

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


def _merged_m_arm_grid():
    """pfsMerged grid of an m-arm visit (155674): 0.08 nm, one 0.04 nm step,
    0.045 nm, one 0.04 nm step, 0.08 nm"""
    blue = np.linspace(370.0, 694.96, 4063)
    medium = np.linspace(695.0, 905.0, 4667)
    nir = np.linspace(905.04, 1270.0, 4563)
    return np.concatenate([blue, medium, nir])


def _column_wavelengths(wl, columns):
    n_columns = np.arange(len(wl))[columns].size
    return np.linspace(wl[0], wl[-1], n_columns)


def test_nonuniform_grid_puts_pixel_at_its_wavelength():
    wl = _merged_m_arm_grid()
    assert wl[1799] == pytest.approx(513.92)
    columns = uniform_wavelength_columns(wl)
    grid = _column_wavelengths(wl, columns)
    step = grid[1] - grid[0]
    j = np.argmin(np.abs(grid - 513.92))
    assert columns[j] == 1799
    assert abs(grid[j] - 513.92) <= step / 2


def test_nonuniform_grid_is_linear_at_finest_step_and_spans_input():
    wl = _merged_m_arm_grid()
    grid = _column_wavelengths(wl, uniform_wavelength_columns(wl))
    assert grid.size == 22501
    np.testing.assert_allclose(np.diff(grid), 0.04, rtol=1e-9)
    assert grid[0] == wl[0]
    assert grid[-1] == wl[-1]


def test_nonuniform_grid_keeps_every_pixel_in_order():
    wl = _merged_m_arm_grid()
    columns = uniform_wavelength_columns(wl)
    assert np.all(np.diff(columns) >= 0)
    np.testing.assert_array_equal(np.unique(columns), np.arange(wl.size))


@pytest.mark.parametrize(
    "wl",
    [
        [0, 10.75, 11.75, 12.75, 23.49],
        [0, 1, 2, 3.5, 5, 6.3],
        np.concatenate([np.arange(0, 50, 0.8), 50.2 + np.arange(0, 21.3, 0.3)]),
    ],
    ids=["span 23.49 steps", "span 6.3 steps", "two step sizes"],
)
def test_span_that_is_not_a_whole_number_of_finest_steps_keeps_every_pixel(wl):
    wl = np.asarray(wl, dtype=float)
    columns = uniform_wavelength_columns(wl)
    grid = _column_wavelengths(wl, columns)
    np.testing.assert_array_equal(np.unique(columns), np.arange(wl.size))
    assert grid[1] - grid[0] <= np.diff(wl).min() * (1 + 1e-9)
    assert grid[0] == wl[0]
    assert grid[-1] == pytest.approx(wl[-1])


def test_nonuniform_grid_picks_nearest_pixel():
    wl = _merged_m_arm_grid()
    columns = uniform_wavelength_columns(wl)
    grid = _column_wavelengths(wl, columns)
    picked = np.abs(grid - wl[columns])
    for neighbour in (np.maximum(columns - 1, 0), np.minimum(columns + 1, wl.size - 1)):
        assert np.all(picked <= np.abs(grid - wl[neighbour]) + 1e-9)


def test_uniform_grid_is_identity_without_copy():
    wl = np.linspace(370.0, 1270.0, 11251)
    flux = np.arange(3 * wl.size, dtype=np.float32).reshape(3, wl.size)
    selected = flux[:, uniform_wavelength_columns(wl)]
    np.testing.assert_array_equal(selected, flux)
    assert np.shares_memory(selected, flux)
