from datetime import date, datetime, timedelta

import pytest

from split import LABEL_WAIT, SPLIT, VIETNAM, Split, check


def test_bounds_are_vietnam_midnights() -> None:
    start, end = SPLIT.bounds(SPLIT.exam_from, SPLIT.exam_to)
    assert start == datetime(2026, 11, 1, tzinfo=VIETNAM)
    assert end == datetime(2026, 12, 1, tzinfo=VIETNAM)


def test_frozen_split_waits_long_enough() -> None:
    check(SPLIT, datetime(2026, 12, 30, tzinfo=VIETNAM))


def test_learning_too_close_to_the_exam() -> None:
    split = Split(
        learn_from=date(2026, 9, 1),
        learn_to=date(2026, 10, 4),
        exam_from=date(2026, 11, 1),
        exam_to=date(2026, 12, 1),
    )
    with pytest.raises(ValueError, match="learning ends"):
        check(split, datetime(2026, 12, 30, tzinfo=VIETNAM))


def test_exam_too_close_to_as_of() -> None:
    as_of = datetime(2026, 12, 1, tzinfo=VIETNAM) + LABEL_WAIT - timedelta(seconds=1)
    with pytest.raises(ValueError, match="exam ends"):
        check(SPLIT, as_of)


def test_as_of_needs_a_time_zone() -> None:
    with pytest.raises(ValueError, match="time zone"):
        check(SPLIT, datetime(2026, 12, 30))
