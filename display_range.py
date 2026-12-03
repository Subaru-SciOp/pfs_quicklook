"""Display-range statistics and limits for image color scaling.

Depends only on numpy and astropy so it can be imported without the LSST stack.
Statistics are computed once per image (in the worker), and the limits for any
mode are then a table lookup, so switching modes needs no image data.
"""

from dataclasses import dataclass

import numpy as np
from astropy.stats import mad_std
from astropy.visualization import ZScaleInterval

SIGMA_MODES = {
    "median ± 1σ": 1,
    "median ± 2σ": 2,
    "median ± 3σ": 3,
    "median ± 5σ": 5,
}
DISPLAY_RANGE_MODES = [*SIGMA_MODES, "zscale", "minmax"]
DEFAULT_DISPLAY_RANGE = "median ± 3σ"

_TARGET_SAMPLE_SIZE = 1e6


@dataclass(frozen=True)
class DisplayStats:
    """Per-image statistics needed to derive display limits (pickle-able)."""

    median: float
    sigma: float  # MAD scaled to a Gaussian sigma (astropy mad_std)
    z1: float  # ZScaleInterval lower limit
    z2: float  # ZScaleInterval upper limit
    vmin: float  # finite minimum over the full array
    vmax: float  # finite maximum over the full array


def compute_display_stats(image: np.ndarray) -> DisplayStats:
    """Compute robust statistics of an image, ignoring non-finite pixels.

    Median, MAD and zscale use a strided subsample of about 1 Mpix; min and
    max use the full array.
    """
    step = max(1, round(np.sqrt(image.size / _TARGET_SAMPLE_SIZE)))
    sample = image[::step, ::step]
    sample = sample[np.isfinite(sample)]
    if sample.size == 0:
        raise ValueError("image has no finite pixels")

    median = float(np.median(sample))
    sigma = float(mad_std(sample))
    z1, z2 = ZScaleInterval().get_limits(sample)

    finite = image[np.isfinite(image)]
    return DisplayStats(
        median=median,
        sigma=sigma,
        z1=float(z1),
        z2=float(z2),
        vmin=float(finite.min()),
        vmax=float(finite.max()),
    )


def display_limits(stats: DisplayStats, mode: str) -> tuple[float, float]:
    """Return (low, high) color limits for a display-range mode."""
    if mode in SIGMA_MODES:
        n = SIGMA_MODES[mode]
        return (stats.median - n * stats.sigma, stats.median + n * stats.sigma)
    if mode == "zscale":
        return (stats.z1, stats.z2)
    if mode == "minmax":
        return (stats.vmin, stats.vmax)
    raise ValueError(f"Unknown display range mode: {mode!r}")
