"""Screen-resolution views of large detector images.

Depends only on xarray, holoviews and datashader so it can be imported without
the LSST stack. The server keeps the full-resolution image and sends the
browser a view that is a function of the visible window and the frame size,
recomputed on every zoom or pan.
"""

import math

import holoviews as hv
import xarray as xr
from bokeh.models import CustomJS
from holoviews.operation.datashader import regrid

VALUE_AGGREGATOR = "mean"
LOOKUP_AGGREGATOR = "first"

DEFAULT_FRAME_SIZE = 512

# Bokeh's box zoom undoes the last zoom on a double tap without emitting
# RangesUpdate, the only event the RangeXY stream listens to.
_DOUBLETAP_JS = """
const {RangesUpdate} = Bokeh.require("core/bokeh_events")
const {x_range, y_range} = plot
plot.trigger_event(new RangesUpdate(x_range.start, x_range.end, y_range.start, y_range.end))
"""


def _regrid(image, aggregator, width, height):
    """Regrid over the image's own range. regrid sizes its output as int() of the
    requested span over the image's span, so any other ratio can lose a pixel."""
    return regrid(
        image,
        aggregator=aggregator,
        width=width,
        height=height,
        dynamic=False,
        upsample=False,
    )


def _first_keeping_nan(image, width, height):
    """datashader ``first`` skips NaN and would take the next pixel, so NaN is
    regridded as a separate finite mask."""
    names = [d.name for d in image.vdims]
    masks = {f"{n} is nan": image.data[n].isnull().astype("float32") for n in names}
    finite = hv.Image(
        image.data.fillna(0).assign(masks), kdims=image.kdims, vdims=names + list(masks)
    )
    out = _regrid(finite, LOOKUP_AGGREGATOR, width, height).data
    return xr.Dataset({n: out[n].where(out[f"{n} is nan"] == 0) for n in names})


def _snap(window, origin, upper, density):
    eps = 1e-9
    lo = origin + math.floor((min(window) - origin) * density + eps) / density
    hi = origin + math.ceil((max(window) - origin) * density - eps) / density
    lo, hi = max(lo, origin), min(hi, upper)
    # HoloViews fails on an empty slice and on a one-pixel axis (no density).
    two = 2 / density
    lo = min(lo, upper - two)
    hi = max(hi, lo + two)
    return lo, hi


def resample(image, lookup_vdims, x_range, y_range, width, height, sampled_kdims=()):
    """Resample ``image`` to the visible window at screen resolution.

    Parameters
    ----------
    image : hv.Image
        Full-resolution image. With an xarray backend the window is a view, not
        a copy.
    lookup_vdims : sequence of str
        Names of vdims that must stay real source values (resampled with
        ``first``). Every other vdim is averaged (``mean``), except along
        ``sampled_kdims``.
    x_range, y_range : tuple of float or None
        Visible window. ``None`` means the whole image.
    width, height : int
        Frame size in screen pixels.
    sampled_kdims : sequence of str, optional
        Names of kdims along which no vdim is averaged: each output pixel takes
        one source pixel along that axis, the same one for every vdim, lookups
        included. Along a kdim not listed here the non-lookup vdims are still
        the mean.

    Returns
    -------
    hv.Image
        Same kdims and vdims (names and order) as ``image``. The window is first
        expanded outward to the source pixel edges, clipped to the image, and
        widened inside the image to at least two source pixels per axis; a window
        off the image becomes the two pixels at the nearest edge. When the
        expanded window has no more detector pixels than the frame has screen
        pixels in both axes, the result is the source pixels of that window
        unchanged, on the source's own pixel grid. Otherwise those pixels are
        resampled, and along an axis that fits the frame the output still has one
        pixel per source pixel.
    """
    left, bottom, right, top = image.bounds.lbrt()
    x_range = _snap(x_range or (left, right), left, right, image.xdensity)
    y_range = _snap(y_range or (bottom, top), bottom, top, image.ydensity)
    n_x = round((x_range[1] - x_range[0]) * image.xdensity)
    n_y = round((y_range[1] - y_range[0]) * image.ydensity)
    window = image[x_range[0] : x_range[1], y_range[0] : y_range[1]]
    if n_x <= width and n_y <= height:
        return window
    x_dim, y_dim = (d.name for d in image.kdims)
    size = (
        n_x if x_dim in sampled_kdims else width,
        n_y if y_dim in sampled_kdims else height,
    )
    names = [d.name for d in image.vdims]
    values = [n for n in names if n not in lookup_vdims]
    lookups = [n for n in names if n in lookup_vdims]
    parts = [
        _regrid(window.reindex(vdims=group), aggregator, *size).data
        for group, aggregator in (
            (values, VALUE_AGGREGATOR),
            (lookups, LOOKUP_AGGREGATOR),
        )
        if group
    ]
    out = hv.Image(xr.merge(parts, join="exact"), kdims=image.kdims, vdims=image.vdims)
    if sampled_kdims:
        out = hv.Image(
            _first_keeping_nan(out, width, height), kdims=image.kdims, vdims=image.vdims
        )
    return out


def screen_resolution(image, lookup_vdims=(), sampled_kdims=()):
    """Return a DynamicMap that resamples ``image`` to the plot's window and size.

    Parameters
    ----------
    image : hv.Image
        Full-resolution image.
    lookup_vdims : sequence of str, optional
        Passed to ``resample``.
    sampled_kdims : sequence of str, optional
        Passed to ``resample``.

    Returns
    -------
    hv.DynamicMap
        ``resample`` of ``image``, with the window from the plot's range stream
        and the size from its frame, so the view is recomputed on every zoom,
        pan and resize.
    """
    image = image.clone(datatype=["xarray"])
    ranges = hv.streams.RangeXY()
    size = hv.streams.PlotSize()

    def view(x_range, y_range, width, height, scale):
        # PlotSize has already applied scale to width and height
        return resample(
            image,
            lookup_vdims,
            x_range,
            y_range,
            width or DEFAULT_FRAME_SIZE,
            height or DEFAULT_FRAME_SIZE,
            sampled_kdims,
        )

    return hv.DynamicMap(view, streams=[ranges, size])


def refresh_on_doubletap(plot, element):
    """Plot hook that resamples a ``screen_resolution`` view after a double tap.

    Parameters
    ----------
    plot : holoviews.plotting.bokeh.ElementPlot
        Plot whose Bokeh figure gets the callback. HoloViews runs hooks on
        every render, so the callback is attached only once per figure.
    element : hv.Element
        Unused; part of the hook signature.
    """
    fig = plot.state
    if any(cb.code == _DOUBLETAP_JS for cb in fig.js_event_callbacks.get("doubletap", [])):
        return
    fig.js_on_event("doubletap", CustomJS(args={"plot": fig}, code=_DOUBLETAP_JS))
