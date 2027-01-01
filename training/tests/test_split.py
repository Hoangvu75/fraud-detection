from datetime import date, datetime

import pytest

from split import VIETNAM, Split, split_for


def test_original_exam() -> None:
    split = split_for(date(2026, 12, 30))
    assert split == Split(
        learn_from=date(2026, 9, 1),
        learn_to=date(2026, 10, 3),
        exam_from=date(2026, 11, 1),
        exam_to=date(2026, 12, 1),
    )
    _, start, end = split.periods()[1]
    assert start == datetime(2026, 11, 1, tzinfo=VIETNAM)
    assert end == datetime(2026, 12, 1, tzinfo=VIETNAM)


def test_at_least_fourteen_days_to_learn() -> None:
    assert split_for(date(2026, 12, 12)).learn_to == date(2026, 9, 15)
    with pytest.raises(ValueError, match="14 days"):
        split_for(date(2026, 12, 11))


def test_exam_excludes_days_with_blocked_payments() -> None:
    assert split_for(date(2027, 1, 30)).exam_to == date(2027, 1, 1)
    with pytest.raises(ValueError, match="blocked payments"):
        split_for(date(2027, 1, 31))
