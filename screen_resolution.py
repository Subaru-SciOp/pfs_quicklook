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


def _regrid(image, aggregator, x_range, y_range, width, height):
    return regrid(
        image,
        aggregator=aggregator,
        x_range=x_range,
        y_range=y_range,
        width=width,
        height=height,
        dynamic=False,
        upsample=False,
    )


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


def resample(image, lookup_vdims, x_range, y_range, width, height):
    """Resample ``image`` to the visible window at screen resolution.

    Parameters
    ----------
    image : hv.Image
        Full-resolution image.
    lookup_vdims : sequence of str
        Names of vdims that must stay real source values (resampled with
        ``first``). Every other vdim is averaged (``mean``).
    x_range, y_range : tuple of float or None
        Visible window. ``None`` means the whole image.
    width, height : int
        Frame size in screen pixels.

    Returns
    -------
    hv.Image
        Same kdims and vdims (names and order) as ``image``. The window is first
        expanded outward to the source pixel edges, clipped to the image, and
        widened inside the image to at least two source pixels per axis; a window
        off the image becomes the two pixels at the nearest edge. When the
        expanded window has no more detector pixels than the frame has screen
        pixels in both axes, the result is the source pixels of that window
        unchanged, on the source's own pixel grid. Otherwise it is resampled.
    """
    left, bottom, right, top = image.bounds.lbrt()
    x_range = _snap(x_range or (left, right), left, right, image.xdensity)
    y_range = _snap(y_range or (bottom, top), bottom, top, image.ydensity)
    n_x = round((x_range[1] - x_range[0]) * image.xdensity)
    n_y = round((y_range[1] - y_range[0]) * image.ydensity)
    if n_x <= width and n_y <= height:
        return image[x_range[0] : x_range[1], y_range[0] : y_range[1]]
    names = [d.name for d in image.vdims]
    values = [n for n in names if n not in lookup_vdims]
    lookups = [n for n in names if n in lookup_vdims]

    parts = [
        _regrid(image.reindex(vdims=group), aggregator, x_range, y_range, width, height).data
        for group, aggregator in ((values, VALUE_AGGREGATOR), (lookups, LOOKUP_AGGREGATOR))
        if group
    ]
    return hv.Image(
        xr.merge(parts, join="exact"),
        kdims=image.kdims,
        vdims=image.vdims,
    )


def screen_resolution(image, lookup_vdims=()):
    """Return a DynamicMap that resamples ``image`` to the plot's window and size.

    The window comes from the plot's range stream and the size from its frame,
    so the view is recomputed on every zoom, pan and resize.
    """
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
