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


def _viewport(img, pixels):
    left, bottom, right, top = img.bounds.lbrt()

    def coords(span, lo, hi):
        if span is None:
            return None
        return tuple(lo + p * (hi - lo) / SIZE for p in span)

    return coords(pixels[0], left, right), coords(pixels[1], bottom, top)


def _resample_viewport(grid, pixels):
    vdims, lookup, bounds = GRIDS[grid]
    img, _ = _image(vdims, bounds=bounds)
    x_range, y_range = _viewport(img, pixels)
    return img, x_range, y_range, resample(img, lookup, x_range, y_range, FRAME, FRAME)


@pytest.mark.parametrize(
    "pixels", [*OFF_IMAGE.values(), *ON_IMAGE.values()], ids=[*OFF_IMAGE, *ON_IMAGE]
)
@pytest.mark.parametrize("grid", GRIDS)
def test_any_viewport_gives_a_non_empty_image_inside_the_source(grid, pixels):
    img, _, _, out = _resample_viewport(grid, pixels)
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
def test_narrow_viewport_is_covered_by_the_source_pixels_under_it(grid, pixels):
    img, x_range, y_range, out = _resample_viewport(grid, pixels)
    left, bottom, right, top = out.bounds.lbrt()
    x0, x1 = x_range or img.bounds.lbrt()[::2]
    y0, y1 = y_range or img.bounds.lbrt()[1::2]
    assert left <= x0 and x1 <= right and bottom <= y0 and y1 <= top
    xs = out.dimension_values("x", expanded=False)
    ys = out.dimension_values("y", expanded=False)
    dx, dy = (right - left) / len(xs), (top - bottom) / len(ys)
    _, lookup, _ = GRIDS[grid]
    for name in (d.name for d in img.vdims):
        samples = zip(*(out.dimension_values(d) for d in ("x", "y", name)))
        for x, y, value in samples:
            block = _block(img, name, x, y, dx, dy)
            if name in lookup:
                assert value in block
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
