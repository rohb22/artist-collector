import pytest

from artist_collector.selection import parse_selection


def test_parses_ranges_and_singles() -> None:
    assert parse_selection("1,3,5-8", 10) == [0, 2, 4, 5, 6, 7]


def test_rejects_out_of_range() -> None:
    with pytest.raises(ValueError):
        parse_selection("0", 5)
    with pytest.raises(ValueError):
        parse_selection("6", 5)


def test_rejects_empty() -> None:
    with pytest.raises(ValueError):
        parse_selection(" , ", 5)
