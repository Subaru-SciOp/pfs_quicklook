import warnings

import numpy as np
import pytest

from target_magnitudes import BANDS, build_magnitude_table, filter_band, flux_to_ab_mag

ZERO_MAG_FLUX = 3631e9  # nJy; 31.4 is the rounded zero point, so 0 mag within 1e-3


@pytest.mark.parametrize(
    "name, band",
    [
        ("bp_gaia", "g"),
        ("g_gaia", "r"),
        ("rp_gaia", "i"),
        ("BP_Gaia", "g"),
        ("r2_hsc", "r"),
        ("i_old_hsc", "i"),
        ("g_skymapper", "g"),
        ("g_cfht", "g"),
        ("z_ps1", "z"),
        ("y_ps1", "y"),
    ],
)
def test_filter_band_maps_names_to_bands(name, band):
    assert filter_band(name) == (False, band)


@pytest.mark.parametrize("name", ["none", "None", "nan", "NaN", ""])
def test_filter_band_tells_no_filter_from_a_name_without_band(name):
    assert filter_band(name) == (True, None)


def test_a_name_with_no_band_is_not_no_filter():
    assert filter_band("u_sdss") == (False, None)


def test_zero_flux_point_is_zero_mag():
    assert flux_to_ab_mag(ZERO_MAG_FLUX) == pytest.approx(0.0, abs=1e-3)
    assert flux_to_ab_mag(3631e9 / 100) == pytest.approx(5.0, abs=1e-3)


def test_flux_that_is_not_positive_or_not_finite_has_no_magnitude_and_no_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        mag = flux_to_ab_mag([0.0, -1.0, np.nan, np.inf, -np.inf, 3631e9])
    assert np.isnan(mag[:5]).all()
    assert mag[5] == pytest.approx(0.0, abs=1e-3)


def table(names, **fluxes):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return build_magnitude_table(names, fluxes)


def test_table_has_every_band_even_when_empty():
    result, unmapped = table([["g_ps1"]], totalFlux=[[ZERO_MAG_FLUX]])
    assert tuple(result) == BANDS
    assert result["g"][0] == pytest.approx(0.0, abs=1e-3)
    assert all(np.isnan(result[b]).all() for b in "rizy")
    assert result["g"].dtype == np.float64
    assert unmapped == set()


def test_fiber_without_slots_has_no_magnitude():
    result, _ = table([[], ["r_ps1"]], totalFlux=[[], [ZERO_MAG_FLUX]])
    assert np.isnan(result["r"][0])
    assert result["r"][1] == pytest.approx(0.0, abs=1e-3)


def test_total_flux_wins_over_psf_flux():
    result, _ = table(
        [["g_ps1", "r_ps1"]],
        totalFlux=[[ZERO_MAG_FLUX, np.nan]],
        psfFlux=[[ZERO_MAG_FLUX / 100, ZERO_MAG_FLUX / 100]],
    )
    assert result["g"][0] == pytest.approx(0.0, abs=1e-3)
    assert result["r"][0] == pytest.approx(5.0, abs=1e-3)  # falls back to psfFlux


def test_fiber_flux_is_used_last():
    result, _ = table([["g_ps1"]], psfFlux=[[np.nan]], fiberFlux=[[ZERO_MAG_FLUX]])
    assert result["g"][0] == pytest.approx(0.0, abs=1e-3)


def test_flux_list_shorter_than_names_gives_nan_for_missing_slots():
    result, _ = table([["g_ps1", "r_ps1", "i_ps1"]], totalFlux=[[ZERO_MAG_FLUX]])
    assert result["g"][0] == pytest.approx(0.0, abs=1e-3)
    assert np.isnan(result["r"][0]) and np.isnan(result["i"][0])


def test_flux_not_positive_leaves_the_cell_empty():
    result, _ = table([["g_ps1", "r_ps1"]], totalFlux=[[0.0, -3.0]])
    assert np.isnan(result["g"][0]) and np.isnan(result["r"][0])


def test_gaia_slot_order_does_not_matter():
    flux = {
        "bp_gaia": ZERO_MAG_FLUX,
        "g_gaia": ZERO_MAG_FLUX / 100,
        "rp_gaia": ZERO_MAG_FLUX / 1e4,
    }

    def gaia(order):
        return table([list(order)], totalFlux=[[flux[n] for n in order]])[0]

    a = gaia(("g_gaia", "bp_gaia", "rp_gaia"))
    b = gaia(("bp_gaia", "g_gaia", "rp_gaia"))
    for band, expected in zip("gri", (0.0, 5.0, 10.0)):
        assert b[band][0] == pytest.approx(expected, abs=1e-3)
        assert a[band][0] == pytest.approx(expected, abs=1e-3)


def test_first_slot_with_a_magnitude_wins_for_a_shared_band():
    # g_gaia and r_ps1 both map to r; the first slot has no flux
    result, _ = table([["g_gaia", "r_ps1"]], totalFlux=[[np.nan, ZERO_MAG_FLUX]])
    assert result["r"][0] == pytest.approx(0.0, abs=1e-3)
    result, _ = table(
        [["g_gaia", "r_ps1"]], totalFlux=[[ZERO_MAG_FLUX / 100, ZERO_MAG_FLUX]]
    )
    assert result["r"][0] == pytest.approx(5.0, abs=1e-3)


def test_unmapped_names_are_reported_and_no_filter_is_not():
    result, unmapped = table(
        [["u_sdss", "none", "None", "nan", ""]],
        totalFlux=[[ZERO_MAG_FLUX] * 5],
    )
    assert unmapped == {"u_sdss"}
    assert all(np.isnan(result[b]).all() for b in BANDS)
