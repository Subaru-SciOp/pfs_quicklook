import pytest

pytest.importorskip("lsst.daf.butler")

from quicklook_core import discover_visits

BASE = "u/obsproc/s26b/20261029a"
DATE = "2026-11-19"


def add_visit(datastore, name, *entries):
    visit_dir = datastore / BASE / name
    visit_dir.mkdir(parents=True)
    for entry in entries:
        (visit_dir / entry).mkdir()


def test_lists_the_visits_of_the_date_newest_first(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002", "20261120T050000Z")
    add_visit(tmp_path, "100003", "20261119T060000Z")
    registry.observe(100001, "2026-11-19T04:50:00")
    registry.observe(100002, "2026-11-20T04:50:00")
    registry.observe(100003, "2026-11-19T05:50:00")

    assert discover_visits(str(tmp_path), BASE, DATE) == [100003, 100001]


def test_a_reprocessed_visit_stays_under_the_date_it_was_observed(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T050000Z", "20261121T200000Z")
    registry.observe(100001, "2026-11-19T04:50:00")

    assert discover_visits(str(tmp_path), BASE, "2026-11-19") == [100001]
    assert discover_visits(str(tmp_path), BASE, "2026-11-21") == []


def test_a_visit_is_dated_by_the_utc_date_its_exposure_started(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T000500Z")
    registry.observe(100001, "2026-11-18T23:59:50", seconds=30)

    assert discover_visits(str(tmp_path), BASE, "2026-11-18") == [100001]
    assert discover_visits(str(tmp_path), BASE, "2026-11-19") == []


def test_the_date_runs_from_midnight_to_the_next_midnight_utc(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002", "20261120T050000Z")
    registry.observe(100001, "2026-11-19T00:00:00")
    registry.observe(100002, "2026-11-20T00:00:00")

    assert discover_visits(str(tmp_path), BASE, "2026-11-19") == [100001]
    assert discover_visits(str(tmp_path), BASE, "2026-11-20") == [100002]


@pytest.mark.parametrize("not_a_date", ["2026/11/19", "2026-11-19T12:00", "2026-11-1"])
def test_a_value_that_is_not_a_date_is_an_error(tmp_path, registry, not_a_date):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    registry.observe(100001, "2026-11-19T04:50:00")

    with pytest.raises(ValueError):
        discover_visits(str(tmp_path), BASE, not_a_date)


def test_lists_only_visits_of_the_base_collection_that_the_registry_knows(
    tmp_path, registry
):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002", "20261119T050000Z")
    registry.observe(100001, "2026-11-19T04:50:00")
    registry.observe(100003, "2026-11-19T04:50:00")

    assert discover_visits(str(tmp_path), BASE, DATE) == [100001]


def test_skips_entries_that_are_not_visits(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "calibs", "20261119T050000Z")
    add_visit(tmp_path, "12345", "20261119T050000Z")
    add_visit(tmp_path, "1234567", "20261119T050000Z")
    registry.observe(100001, "2026-11-19T04:50:00")
    registry.observe(12345, "2026-11-19T04:50:00")
    registry.observe(1234567, "2026-11-19T04:50:00")

    assert discover_visits(str(tmp_path), BASE, DATE) == [100001]


def test_a_base_collection_without_a_directory_has_no_visits(tmp_path, registry):
    assert discover_visits(str(tmp_path), BASE, DATE) == []


def test_a_base_collection_that_cannot_be_listed_is_an_error(tmp_path, registry):
    base = tmp_path / BASE
    base.parent.mkdir(parents=True)
    base.write_text("a file where the base collection directory should be")

    with pytest.raises(OSError):
        discover_visits(str(tmp_path), BASE, DATE)


def test_a_registry_that_cannot_be_reached_is_an_error(tmp_path, registry):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    registry.observe(100001, "2026-11-19T04:50:00")
    registry.reachable = False

    with pytest.raises(ConnectionError):
        discover_visits(str(tmp_path), BASE, DATE)


def test_leaves_no_butler_open(tmp_path, registry):
    # A live Butler holds a registry connection (#116).
    add_visit(tmp_path, "100001", "20261119T050000Z")
    registry.observe(100001, "2026-11-19T04:50:00")

    discover_visits(str(tmp_path), BASE, DATE)

    assert registry.open_butlers == 0
