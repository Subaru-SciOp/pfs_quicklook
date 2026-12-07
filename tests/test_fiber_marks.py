import pickle

import numpy as np

from fiber_marks import (
    MARK_OFFSET,
    MAX_LABELLED_FIBERS,
    FiberTraces,
    mark_lines,
    row_marks,
    thin_traces,
)


def make_traces(n_rows=200, fiber_ids=(10, 11, 12), step=64):
    x = np.array([[100.0 + 6 * i + 0.01 * r for r in range(n_rows)] for i in range(len(fiber_ids))])
    return x, thin_traces(fiber_ids, x, step)


def test_thinning_keeps_every_step_row_and_the_last_row():
    _, traces = make_traces(n_rows=200)

    assert traces.rows.tolist() == [0, 64, 128, 192, 199]


def test_thinning_does_not_repeat_a_last_row_that_is_a_step_row():
    _, traces = make_traces(n_rows=129)

    assert traces.rows.tolist() == [0, 64, 128]


def test_thinning_keeps_the_trace_centres_of_the_kept_rows_as_float32():
    x, traces = make_traces()

    assert traces.x_centers.dtype == np.float32
    assert traces.x_centers.shape == (3, 5)
    np.testing.assert_allclose(traces.x_centers, x[:, traces.rows], rtol=1e-6)
    assert traces.fiber_ids.tolist() == [10, 11, 12]


def test_each_selected_fiber_gets_a_line_on_each_side_of_its_trace():
    x, traces = make_traces()

    lines = mark_lines(traces, [11])

    assert len(lines["xs"]) == len(lines["ys"]) == 2
    centre = x[1, traces.rows] + 0.5
    np.testing.assert_allclose(lines["xs"][0], centre - MARK_OFFSET, rtol=1e-6)
    np.testing.assert_allclose(lines["xs"][1], centre + MARK_OFFSET, rtol=1e-6)


def test_the_lines_run_through_the_middle_of_the_kept_rows():
    _, traces = make_traces()

    lines = mark_lines(traces, [10])

    for y in lines["ys"]:
        assert y.tolist() == [0.5, 64.5, 128.5, 192.5, 199.5]


def test_the_offset_is_three_pixels():
    assert MARK_OFFSET == 3.0


def test_a_fiber_that_the_arm_does_not_hold_is_skipped():
    _, traces = make_traces()

    lines = mark_lines(traces, [11, 99])

    assert len(lines["xs"]) == 2


def test_no_fibers_give_no_lines():
    _, traces = make_traces()

    assert mark_lines(traces, []) == {"xs": [], "ys": []}


def test_a_nan_trace_centre_stays_in_the_line_as_a_gap():
    x = np.full((1, 130), 50.0)
    x[0, 64] = np.nan
    traces = thin_traces([5], x)

    lines = mark_lines(traces, [5])

    assert np.isnan(lines["xs"][0][1])
    assert not np.isnan(lines["xs"][0][[0, 2]]).any()


def test_traces_survive_the_trip_between_processes():
    _, traces = make_traces()

    copy = pickle.loads(pickle.dumps(traces))

    assert isinstance(copy, FiberTraces)
    assert copy.rows.tolist() == traces.rows.tolist()
    np.testing.assert_array_equal(copy.x_centers, traces.x_centers)


def test_row_marks_finds_the_rows_of_the_selected_fibers_in_row_order():
    assert row_marks([30, 10, 20, 40], [40, 10]) == {1: "10", 3: "40"}


def test_row_marks_skips_a_fiber_that_the_image_does_not_hold():
    assert row_marks([10, 20], [20, 99]) == {1: "20"}
    assert row_marks([10, 20], [99]) == {}


def test_a_mark_is_labelled_with_the_fiber_id_not_the_row():
    marks = row_marks(np.arange(1000, 1010), [1007])

    assert marks == {7: "1007"}


def test_marks_up_to_the_limit_are_labelled():
    fibers = list(range(MAX_LABELLED_FIBERS))

    marks = row_marks(np.arange(100), fibers)

    assert len(marks) == MAX_LABELLED_FIBERS
    assert marks[5] == "5"


def test_marks_above_the_limit_have_empty_labels():
    fibers = list(range(MAX_LABELLED_FIBERS + 1))

    marks = row_marks(np.arange(100), fibers)

    assert list(marks) == fibers
    assert set(marks.values()) == {""}


def test_the_label_limit_counts_the_marked_rows_not_the_selected_fibers():
    # One fiber more than the limit is selected, and the image does not hold it
    fibers = [*range(MAX_LABELLED_FIBERS), 1000]

    marks = row_marks(np.arange(100), fibers)

    assert marks[5] == "5"


def test_the_label_limit_is_twenty_marks():
    assert MAX_LABELLED_FIBERS == 20
