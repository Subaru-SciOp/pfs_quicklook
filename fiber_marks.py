"""Trace marks of the selected fibers on the 2D images.

Depends only on numpy so it can be imported without the LSST stack. The traces
are thinned in the worker, so the pickle that crosses the process boundary and
the data sent to the browser stay small.
"""

from dataclasses import dataclass

import numpy as np

TRACE_ROW_STEP = 64  # keep every 64th detector row
MARK_OFFSET = 3.0  # pixels on each side of the trace centre
MAX_MARKED_FIBERS = 100  # above this many selected fibers, no marks are drawn


@dataclass(frozen=True, eq=False)
class FiberTraces:
    """Thinned trace centres of the fibers of one arm (pickle-able)

    Attributes
    ----------
    fiber_ids : numpy.ndarray
        Fiber IDs, shape (n_fibers,)
    rows : numpy.ndarray
        Detector row index of each kept row, shape (n_rows,)
    x_centers : numpy.ndarray
        Trace centre column of each fiber at each kept row, float32, shape
        (n_fibers, n_rows). An integer value is the centre of that pixel.
    """

    fiber_ids: np.ndarray
    rows: np.ndarray
    x_centers: np.ndarray


def thin_traces(fiber_ids, x_centers, step=TRACE_ROW_STEP):
    """Keep every ``step``-th row of the trace centres, and the last row

    Parameters
    ----------
    fiber_ids : array_like of int
        Fiber IDs, shape (n_fibers,)
    x_centers : array_like of float
        Trace centre column of each fiber at every detector row, shape
        (n_fibers, n_rows)
    step : int, optional
        Spacing of the kept rows

    Returns
    -------
    FiberTraces
        Rows 0, step, 2 * step, ... and the last row
    """
    x_centers = np.asarray(x_centers)
    last = x_centers.shape[1] - 1
    rows = np.unique(np.append(np.arange(0, last + 1, step), last))
    return FiberTraces(
        fiber_ids=np.asarray(fiber_ids),
        rows=rows,
        x_centers=x_centers[:, rows].astype(np.float32),
    )


def mark_lines(traces, fiber_ids):
    """Build the lines that mark the traces of fibers

    Each fiber gets two lines, one on each side of its trace at
    ``MARK_OFFSET`` pixels, so the trace itself stays visible between them.
    The coordinates are those of an image drawn with ``bounds=(0, 0, width,
    height)``, where pixel (column i, row r) covers x in [i, i + 1] and y in
    [r, r + 1], hence the 0.5 shift.

    Parameters
    ----------
    traces : FiberTraces
        Traces of one arm
    fiber_ids : iterable of int
        Selected fibers. Fibers that the arm does not hold are skipped.

    Returns
    -------
    dict
        ``{"xs": [...], "ys": [...]}``, one array for each line, as the data
        of a Bokeh ``multi_line``. A NaN in a line leaves a gap.
    """
    wanted = np.isin(traces.fiber_ids, list(fiber_ids))
    y = traces.rows + 0.5
    xs, ys = [], []
    for x_center in traces.x_centers[wanted]:
        for side in (-MARK_OFFSET, MARK_OFFSET):
            xs.append(x_center + (0.5 + side))
            ys.append(y)
    return {"xs": xs, "ys": ys}
