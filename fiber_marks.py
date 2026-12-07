"""Marks of the selected fibers on the 2D images and on the 1D Image.

Depends only on numpy so it can be imported without the LSST stack. On the 2D
images each fiber gets two lines beside its trace. The traces are thinned in
the worker, so the pickle that crosses the process boundary and the data sent
to the browser stay small. On the 1D Image each fiber gets a tick at its row.
"""

from dataclasses import dataclass

import numpy as np

TRACE_ROW_STEP = 64  # keep every 64th detector row
MARK_OFFSET = 3.0  # pixels on each side of the trace centre
MAX_MARKED_FIBERS = 100  # above this many selected fibers, no marks are drawn
MAX_LABELLED_FIBERS = 20  # above this many marked rows, the 1D Image ticks have no label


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


def row_marks(row_fiber_ids, fiber_ids, max_labels=MAX_LABELLED_FIBERS):
    """Find the rows of fibers in the 1D Image, and the label of each mark

    Parameters
    ----------
    row_fiber_ids : array_like of int
        Fiber ID of each row of the image. Row i is centred at y = i.
    fiber_ids : iterable of int
        Selected fibers. Fibers that the image does not hold are skipped.
    max_labels : int, optional
        Above this many marked rows the labels would overlap, so every label
        is empty.

    Returns
    -------
    dict
        ``{row index: label}``, in row order. The label is the Fiber ID.
    """
    row_fiber_ids = np.asarray(row_fiber_ids)
    rows = np.flatnonzero(np.isin(row_fiber_ids, list(fiber_ids)))
    labelled = len(rows) <= max_labels
    return {int(row): str(int(row_fiber_ids[row])) if labelled else "" for row in rows}
