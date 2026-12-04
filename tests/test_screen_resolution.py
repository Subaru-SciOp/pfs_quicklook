import math

import holoviews as hv
import numpy as np
import pytest

from screen_resolution import refresh_on_doubletap, resample, screen_resolution

hv.extension("bokeh")

SIZE = 16


def _image(vdims=("raw_value",), nan_pixels=(), bounds=(0, 0, SIZE, SIZE)):
    base = np.arange(SIZE * SIZE, dtype=np.float32).reshape(SIZE, SIZE)
    for x, y in nan_pixels:
        base[SIZE - 1 - y, x] = np.nan
    data = np.stack([base + 1000 * k for k in range(len(vdims))], axis=-1)
    if len(vdims) == 1:
        data = data[..., 0]
    return hv.Image(data, bounds=bounds, kdims=["x", "y"], vdims=list(vdims)), base


def _at(img, name, x, y):
    return float(img.reindex(vdims=[name])[x, y])


def _block(img, name, x, y, dx, dy):
    sel = img[x - dx / 2 : x + dx / 2, y - dy / 2 : y + dy / 2]
    return np.asarray(sel.dimension_values(name))


def _centres(out):
    xs = out.dimension_values("x", expanded=False)
    ys = out.dimension_values("y", expanded=False)
    return xs, ys, xs[1] - xs[0], ys[1] - ys[0]


def test_full_frame_is_at_most_frame_size_and_value_is_block_mean():
    img, _ = _image()
    out = resample(img, (), (0, SIZE), (0, SIZE), 4, 4)
    xs, ys, dx, dy = _centres(out)
    assert len(xs) <= 4 and len(ys) <= 4
    for x in xs:
        for y in ys:
            np.testing.assert_allclose(
                _at(out, "raw_value", x, y),
                _block(img, "raw_value", x, y, dx, dy).mean(),
            )


def test_lookup_values_come_from_the_source_block():
    vdims = ("raw_value", "fiber_id", "wavelength")
    img, _ = _image(vdims)
    out = resample(img, ("fiber_id", "wavelength"), (0, SIZE), (0, SIZE), 4, 4)
    xs, ys, dx, dy = _centres(out)
    for name in vdims[1:]:
        for x in xs:
            for y in ys:
                assert _at(out, name, x, y) in _block(img, name, x, y, dx, dy)


def test_window_smaller_than_frame_returns_source_pixels():
    vdims = ("raw_value", "fiber_id", "wavelength")
    img, _ = _image(vdims)
    out = resample(img, ("fiber_id", "wavelength"), (4, 8), (2, 6), 64, 64)
    xs, ys, _, _ = _centres(out)
    assert (len(xs), len(ys)) == (4, 4)
    for name in vdims:
        for x in xs:
            for y in ys:
                assert _at(out, name, x, y) == _at(img, name, x, y)


def test_unaligned_window_returns_the_pixels_it_touches_on_the_source_grid():
    vdims = ("raw_value", "fiber_id", "wavelength")
    img, _ = _image(vdims)
    out = resample(img, ("fiber_id", "wavelength"), (4.3, 8.6), (2.2, 5.9), 64, 64)
    xs, ys, dx, dy = _centres(out)
    np.testing.assert_allclose(xs, np.arange(4, 9) + 0.5)
    np.testing.assert_allclose(ys, np.arange(2, 6) + 0.5)
    assert (dx, dy) == (1.0, 1.0)
    for name in vdims:
        for x in xs:
            for y in ys:
                assert _at(out, name, x, y) == _at(img, name, x, y)


FRAME = 4
LOOKUP_VDIMS = ("raw_value", "fiber_id", "wavelength")
GRIDS = {
    "no lookup": (("raw_value",), (), (0, 0, SIZE, SIZE)),
    "lookups": (LOOKUP_VDIMS, LOOKUP_VDIMS[1:], (0, 0, SIZE, SIZE)),
    "fractional pixel width": (
        ("raw_value", "fiber_id"),
        ("fiber_id",),
        (380.0, -0.5, 380.0 + SIZE * 0.37, SIZE - 0.5),
    ),
}
# Viewports in source pixels; None is the whole axis. A span of FRAME pixels or
# fewer fits the frame, the whole axis (SIZE pixels) is downsampled.
OFF_IMAGE = {
    "off left": ((-6, -2), None),
    "off left, y fits": ((-6, -2), (5, 8)),
    "off right": ((18, 22), None),
    "off right, y fits": ((18, 22), (5, 8)),
    "off bottom": (None, (-6, -2)),
    "off bottom, x fits": ((5, 8), (-6, -2)),
    "off top": (None, (18, 22)),
    "off top, x fits": ((5, 8), (18, 22)),
    "off top right corner": ((18, 22), (18, 22)),
    "off bottom left corner": ((-6, -2), (-6, -2)),
    "touching the right edge": ((SIZE, SIZE + 4), None),
    "touching the bottom edge": (None, (-3, 0)),
}
ON_IMAGE = {
    "one row": (None, (5.2, 5.8)),
    "one column": ((5.2, 5.8), None),
    "one pixel": ((5.2, 5.8), (10.1, 10.9)),
    "first row": (None, (0.1, 0.4)),
    "last row": (None, (SIZE - 0.7, SIZE - 0.1)),
}
# screen_resolution hands resample an xarray-backed image; the 1D Image samples y.
PATHS = {
    "array": (False, ()),
    "xarray": (True, ()),
    "xarray, sampled y": (True, ("y",)),
}


def _viewport(img, pixels):
    left, bottom, right, top = img.bounds.lbrt()

    def coords(span, lo, hi):
        if span is None:
            return None
        return tuple(lo + p * (hi - lo) / SIZE for p in span)

    return coords(pixels[0], left, right), coords(pixels[1], bottom, top)


def _resample_viewport(grid, pixels, path):
    vdims, lookup, bounds = GRIDS[grid]
    to_xarray, sampled = PATHS[path]
    img, _ = _image(vdims, bounds=bounds)
    source = img.clone(datatype=["xarray"]) if to_xarray else img
    x_range, y_range = _viewport(img, pixels)
    out = resample(source, lookup, x_range, y_range, FRAME, FRAME, sampled)
    return img, x_range, y_range, out


@pytest.mark.parametrize(
    "pixels", [*OFF_IMAGE.values(), *ON_IMAGE.values()], ids=[*OFF_IMAGE, *ON_IMAGE]
)
@pytest.mark.parametrize("grid", GRIDS)
@pytest.mark.parametrize("path", PATHS)
def test_any_viewport_gives_a_non_empty_image_inside_the_source(path, grid, pixels):
    img, _, _, out = _resample_viewport(grid, pixels, path)
    assert [d.name for d in out.vdims] == [d.name for d in img.vdims]
    assert [d.name for d in out.kdims] == ["x", "y"]
    n_y, n_x = out.dimension_values("raw_value", flat=False).shape
    assert 1 <= n_x <= FRAME and 1 <= n_y <= FRAME
    left, bottom, right, top = img.bounds.lbrt()
    out_left, out_bottom, out_right, out_top = out.bounds.lbrt()
    assert left - 1e-9 <= out_left < out_right <= right + 1e-9
    assert bottom - 1e-9 <= out_bottom < out_top <= top + 1e-9


@pytest.mark.parametrize("pixels", ON_IMAGE.values(), ids=ON_IMAGE)
@pytest.mark.parametrize("grid", GRIDS)
@pytest.mark.parametrize("path", PATHS)
def test_narrow_viewport_is_covered_by_the_source_pixels_under_it(path, grid, pixels):
    img, x_range, y_range, out = _resample_viewport(grid, pixels, path)
    left, bottom, right, top = out.bounds.lbrt()
    x0, x1 = x_range or img.bounds.lbrt()[::2]
    y0, y1 = y_range or img.bounds.lbrt()[1::2]
    assert left <= x0 and x1 <= right and bottom <= y0 and y1 <= top
    xs = out.dimension_values("x", expanded=False)
    ys = out.dimension_values("y", expanded=False)
    dx, dy = (right - left) / len(xs), (top - bottom) / len(ys)
    _, lookup, _ = GRIDS[grid]
    _, sampled = PATHS[path]
    for name in (d.name for d in img.vdims):
        samples = zip(*(out.dimension_values(d) for d in ("x", "y", name)))
        for x, y, value in samples:
            sel = img[x - dx / 2 : x + dx / 2, y - dy / 2 : y + dy / 2]
            block = sel.dimension_values(name, flat=False)
            if name in lookup:
                assert value in block
            elif "y" in sampled:
                assert np.isclose(value, block.mean(axis=1)).any(), (x, y, value)
            else:
                np.testing.assert_allclose(value, block.mean())


def test_vdim_names_and_order_are_preserved():
    for vdims, lookup in [
        (("raw_value",), ()),
        (("raw_value", "fiber_id", "wavelength"), ("fiber_id", "wavelength")),
    ]:
        img, _ = _image(vdims)
        out = resample(img, lookup, (0, SIZE), (0, SIZE), 4, 4)
        assert [d.name for d in out.vdims] == list(vdims)
        assert [d.name for d in out.kdims] == ["x", "y"]


def test_nan_is_ignored_unless_the_whole_block_is_nan():
    whole_block = [(x, y) for x in range(4) for y in range(12, 16)]
    img, _ = _image(nan_pixels=[*whole_block, (8, 7)])
    out = resample(img, (), (0, SIZE), (0, SIZE), 4, 4)
    assert np.isnan(_at(out, "raw_value", 2, 14))
    np.testing.assert_allclose(
        _at(out, "raw_value", 10, 6), np.nanmean(_block(img, "raw_value", 10, 6, 4, 4))
    )
    xs, ys, _, _ = _centres(out)
    finite = sum(np.isfinite(_at(out, "raw_value", x, y)) for x in xs for y in ys)
    assert finite == len(xs) * len(ys) - 1


def test_doubletap_emits_one_ranges_update_across_rerenders():
    renders = []
    img, _ = _image()
    view = screen_resolution(img).opts(
        hooks=[refresh_on_doubletap, lambda plot, element: renders.append(plot.state)]
    )
    plot = hv.renderer("bokeh").get_plot(view)
    (ranges,) = [s for s in view.streams if isinstance(s, hv.streams.RangeXY)]
    ranges.event(x_range=(4, 8), y_range=(4, 8))

    assert len(renders) > 1 and all(fig is plot.state for fig in renders)
    (callback,) = plot.state.js_event_callbacks["doubletap"]
    assert "RangesUpdate" in callback.code


NX, NY = 40, 12
STEP = 0.37
LAM0 = 380.0
BOUNDS_1D = (LAM0 - STEP / 2, -0.5, LAM0 + (NX - 1) * STEP + STEP / 2, NY - 0.5)
KDIMS_1D = ["wavelength", "fiber_index"]


def _image_1d():
    flux = np.arange(NX * NY, dtype=np.float32).reshape(NY, NX)
    flux[:, 7] = np.nan
    fiber_id = np.tile((100 + 3 * np.arange(NY, dtype=np.float32))[:, None], (1, NX))
    data = np.stack([flux[::-1], fiber_id[::-1]], axis=-1)
    return hv.Image(data, bounds=BOUNDS_1D, kdims=KDIMS_1D, vdims=["flux", "fiberId"])


def _at_1d(img, name, x, y):
    return float(img.reindex(vdims=[name])[x, y])


def _centres_1d(out):
    xs = out.dimension_values("wavelength", expanded=False)
    ys = out.dimension_values("fiber_index", expanded=False)
    return xs, ys, xs[1] - xs[0], ys[1] - ys[0]


def test_1d_image_full_frame_value_is_block_mean_and_lookup_is_real():
    img = _image_1d()
    out = resample(img, ("fiberId",), None, None, 10, 4)
    assert [d.name for d in out.kdims] == KDIMS_1D
    assert [d.name for d in out.vdims] == ["flux", "fiberId"]
    xs, ys, dx, dy = _centres_1d(out)
    assert len(xs) <= 10 and len(ys) <= 4
    real_ids = {float(v) for v in img.dimension_values("fiberId")}
    for x in xs:
        for y in ys:
            sel = img[x - dx / 2 : x + dx / 2, y - dy / 2 : y + dy / 2]
            flux = np.asarray(sel.dimension_values("flux"))
            ids = np.asarray(sel.dimension_values("fiberId"))
            if np.isfinite(flux).any():
                np.testing.assert_allclose(
                    _at_1d(out, "flux", x, y), np.nanmean(flux), rtol=1e-5
                )
            assert _at_1d(out, "fiberId", x, y) in ids
            assert _at_1d(out, "fiberId", x, y) in real_ids


def test_1d_image_unaligned_window_returns_source_pixels_on_source_grid():
    img = _image_1d()
    x_range = (LAM0 + 5.3 * STEP, LAM0 + 11.6 * STEP)
    y_range = (2.2, 5.9)
    out = resample(img, ("fiberId",), x_range, y_range, 200, 200)
    xs, ys, dx, dy = _centres_1d(out)
    np.testing.assert_allclose(dx, STEP)
    np.testing.assert_allclose(dy, 1.0)
    np.testing.assert_allclose(xs, LAM0 + np.arange(5, 13) * STEP)
    np.testing.assert_allclose(ys, np.arange(2, 7))
    for name in ("flux", "fiberId"):
        for x in xs:
            for y in ys:
                a, b = _at_1d(out, name, x, y), _at_1d(img, name, x, y)
                assert a == b or (np.isnan(a) and np.isnan(b))


def _tall_image(rows, cols, nan_rows=(), left=0, step=1, row_scale=1000):
    i = np.arange(rows, dtype=np.float32)[:, None]
    value = row_scale * i + np.arange(cols, dtype=np.float32)
    value[list(nan_rows)] = np.nan
    row_id = np.broadcast_to(100 + 3 * i, (rows, cols))
    data = np.stack([value[::-1], row_id[::-1]], axis=-1)
    return hv.Image(
        data,
        bounds=(left, -0.5, left + cols * step, rows - 0.5),
        kdims=["x", "y"],
        vdims=["value", "row_id"],
    )


def _assert_each_row_is_one_source_row(img, out, row_step=1):
    xs, ys, dx, dy = _centres(out)
    for y in ys[::row_step]:
        ids = {_at(out, "row_id", x, y) for x in xs}
        assert len(ids) == 1, (y, ids)
        (row_id,) = ids
        row = (row_id - 100) / 3
        assert y - dy / 2 < row + 0.5 and row - 0.5 < y + dy / 2, (y, dy, row)
        for x in xs:
            sel = img[x - dx / 2 : x + dx / 2, row - 0.25 : row + 0.25]
            assert set(sel.dimension_values("row_id")) == {row_id}
            np.testing.assert_allclose(
                _at(out, "value", x, y),
                np.asarray(sel.dimension_values("value")).mean(),
                rtol=1e-6,
                err_msg=f"x={x} y={y} row_id={row_id}",
            )


def test_sampled_kdim_takes_the_source_row_the_lookup_names():
    img = _tall_image(rows=23, cols=40)
    for x_range, y_range, width, height in [
        (None, None, 10, 5),
        ((4.3, 27.6), (3.3, 16.1), 6, 4),
    ]:
        out = resample(
            img, ("row_id",), x_range, y_range, width, height, sampled_kdims=("y",)
        )
        xs, ys, _, _ = _centres(out)
        assert len(xs) <= width and len(ys) <= height
        _assert_each_row_is_one_source_row(img, out)


def test_sampled_kdim_keeps_a_nan_row_instead_of_taking_the_next_row():
    img = _tall_image(rows=23, cols=40, nan_rows=range(0, 23, 2))
    out = resample(img, ("row_id",), None, None, 10, 5, sampled_kdims=("y",))
    xs, ys, _, _ = _centres(out)
    assert np.isnan([_at(out, "value", x, ys[0]) for x in xs]).all()
    _assert_each_row_is_one_source_row(img, out)


def test_screen_resolution_passes_sampled_kdims_to_resample():
    img = _tall_image(rows=1030, cols=4)
    out = screen_resolution(img, ("row_id",), ("y",))[()]
    xs, ys, _, _ = _centres(out)
    assert len(ys) < 1030
    _assert_each_row_is_one_source_row(img, out, row_step=37)


WIDE_STEP = 0.0677
WIDE_LEFT = 369.966 - WIDE_STEP / 2
WIDE_COLS, WIDE_ROWS = 1500, 30
WIDE_FRAME = (16, 4)
WIDE_Y_RANGE = (2.3, 24.6)


def _wide_image(row_scale=1000):
    return _tall_image(
        WIDE_ROWS, WIDE_COLS, left=WIDE_LEFT, step=WIDE_STEP, row_scale=row_scale
    )


def _wide_window(p0, p1):
    """x range from fractional column positions; the number of columns it touches."""
    x_range = (WIDE_LEFT + p0 * WIDE_STEP, WIDE_LEFT + p1 * WIDE_STEP)
    return x_range, math.ceil(p1) - math.floor(p0)


def _wide_n_y():
    y0, y1 = WIDE_Y_RANGE
    return math.ceil(y1 + 0.5) - math.floor(y0 + 0.5)


def test_sampled_kdim_with_fractional_pixel_width_gives_frame_size_and_source_rows():
    img = _wide_image()
    width, height = WIDE_FRAME
    for p0, p1 in [
        (153.1, 184.6),
        (153.1, 280.6),
        (230.7, 357.6),
        (17.3, 96.6),
        (17.3, 144.6),
    ]:
        x_range, n_x = _wide_window(p0, p1)
        assert n_x % width == 0
        out = resample(
            img, ("row_id",), x_range, WIDE_Y_RANGE, width, height, sampled_kdims=("y",)
        )
        xs, ys, _, _ = _centres(out)
        assert (len(xs), len(ys)) == (min(n_x, width), min(_wide_n_y(), height)), (p0, p1)
        _assert_each_row_is_one_source_row(img, out)


def test_axis_that_fits_the_frame_keeps_exact_source_pixels():
    img = _wide_image(row_scale=0)
    width, height = WIDE_FRAME
    for sampled in [(), ("y",)]:
        for p0, p1 in [
            (11.3, 14.3),
            (21.2, 33.0),
            (27.8, 41.3),
            (34.4, 49.6),
            (14.6, 24.7),
            (50.9, 64.1),
        ]:
            x_range, n_x = _wide_window(p0, p1)
            assert n_x <= width
            out = resample(
                img, ("row_id",), x_range, WIDE_Y_RANGE, width, height, sampled
            )
            xs, ys, _, _ = _centres(out)
            np.testing.assert_allclose(
                xs,
                WIDE_LEFT + (np.arange(math.floor(p0), math.ceil(p1)) + 0.5) * WIDE_STEP,
                err_msg=f"{sampled} {p0} {p1}",
            )
            for x in xs:
                source = _at(img, "value", x, 0)
                for y in ys:
                    np.testing.assert_allclose(
                        _at(out, "value", x, y), source, rtol=1e-6,
                        err_msg=f"{sampled} {p0} {p1} x={x} y={y}",
                    )
