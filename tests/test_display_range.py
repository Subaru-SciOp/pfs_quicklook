import numpy as np
import pytest

from display_range import (
    DISPLAY_RANGE_MODES,
    SIGMA_MODES,
    compute_display_stats,
    display_limits,
)


def _noise_image(seed=0, shape=(2000, 2000)):
    rng = np.random.default_rng(seed)
    img = rng.normal(0.0, 2.0, shape).astype(np.float32)
    img[:, 100:103] += 500.0  # bright traces
    img[:, 900:902] += 300.0
    return img


def test_sigma_and_median_are_robust_to_bright_columns():
    stats = compute_display_stats(_noise_image())
    assert stats.sigma == pytest.approx(2.0, rel=0.05)
    assert stats.median == pytest.approx(0.0, abs=0.1)


def test_non_finite_pixels_are_ignored():
    # Small image: subsample step is 1, so every pixel is seen.
    clean = _noise_image(shape=(500, 500))
    dirty = clean.copy()
    dirty[::2, 0] = np.nan
    dirty[1, ::2] = np.inf
    dirty[3, ::2] = -np.inf
    reference = dirty.copy()
    # Same pixels removed in a way that cannot confuse the statistics:
    # a NaN-masked copy must give identical stats to the inf/NaN version.
    reference[~np.isfinite(reference)] = np.nan
    stats = compute_display_stats(dirty)
    assert stats == compute_display_stats(reference)
    assert all(np.isfinite(v) for v in vars(stats).values())
    # Infinities must not leak into min/max.
    assert stats.vmax == float(np.nanmax(reference))
    assert stats.vmin == float(np.nanmin(reference))


def test_minmax_sees_hot_pixel_off_subsample_grid():
    img = _noise_image()  # 4 Mpix -> step 2
    img[1, 1] = 1e6
    img[3, 5] = -1e6
    stats = compute_display_stats(img)
    assert display_limits(stats, "minmax") == (-1e6, 1e6)


def test_modes_map_to_limits():
    stats = compute_display_stats(_noise_image())
    for mode, n in SIGMA_MODES.items():
        lo, hi = display_limits(stats, mode)
        assert lo == pytest.approx(stats.median - n * stats.sigma)
        assert hi == pytest.approx(stats.median + n * stats.sigma)
    assert display_limits(stats, "zscale") == (stats.z1, stats.z2)
    assert display_limits(stats, "minmax") == (stats.vmin, stats.vmax)
    assert set(DISPLAY_RANGE_MODES) == {*SIGMA_MODES, "zscale", "minmax"}


def test_unknown_mode_raises():
    stats = compute_display_stats(_noise_image(shape=(50, 50)))
    with pytest.raises(ValueError):
        display_limits(stats, "bogus")
