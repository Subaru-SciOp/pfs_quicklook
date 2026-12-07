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


def test_lists_the_visits_of_the_date_newest_first(tmp_path):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002", "20261120T050000Z")
    add_visit(tmp_path, "100003", "20261119T060000Z")

    visits, cache = discover_visits(str(tmp_path), BASE, DATE)

    assert visits == [100003, 100001]
    assert cache == {100001: DATE, 100003: DATE}


def test_the_newest_timestamp_of_a_visit_decides_its_date(tmp_path):
    add_visit(tmp_path, "100001", "20261118T230000Z", "20261119T010000Z")
    add_visit(tmp_path, "100002", "20261119T230000Z", "20261120T010000Z")

    visits, _ = discover_visits(str(tmp_path), BASE, DATE)

    assert visits == [100001]


def test_skips_entries_that_are_not_processed_visits(tmp_path):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002")
    add_visit(tmp_path, "100003", "20261119T050000Z.dmQa")
    add_visit(tmp_path, "calibs", "20261119T050000Z")
    add_visit(tmp_path, "12345", "20261119T050000Z")
    add_visit(tmp_path, "1234567", "20261119T050000Z")
    (tmp_path / BASE / "100009").write_text("")

    visits, _ = discover_visits(str(tmp_path), BASE, DATE)

    assert visits == [100001]


def test_keeps_a_cached_visit_and_adds_a_new_one(tmp_path):
    add_visit(tmp_path, "100001", "20261119T050000Z")
    add_visit(tmp_path, "100002", "20261119T060000Z")

    visits, cache = discover_visits(
        str(tmp_path), BASE, DATE, cached_visits={100001: DATE}
    )

    assert visits == [100002, 100001]
    assert cache == {100001: DATE, 100002: DATE}


def test_a_base_collection_without_a_directory_has_no_visits(tmp_path):
    assert discover_visits(str(tmp_path), BASE, DATE) == ([], {})


def test_a_base_collection_that_cannot_be_listed_is_an_error(tmp_path):
    base = tmp_path / BASE
    base.parent.mkdir(parents=True)
    base.write_text("a file where the base collection directory should be")

    with pytest.raises(OSError):
        discover_visits(str(tmp_path), BASE, DATE)
