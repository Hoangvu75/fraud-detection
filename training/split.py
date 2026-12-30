from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
# A stolen payment looks honest until the customer complains, and that takes up to 29 days.
LABEL_WAIT = timedelta(days=29)


@dataclass(frozen=True)
class Split:
    learn_from: date
    learn_to: date
    exam_from: date
    exam_to: date

    def bounds(self, start: date, end: date) -> tuple[datetime, datetime]:
        return (
            datetime.combine(start, time.min, tzinfo=VIETNAM),
            datetime.combine(end, time.min, tzinfo=VIETNAM),
        )


SPLIT = Split(
    learn_from=date(2026, 9, 1),
    learn_to=date(2026, 10, 3),
    exam_from=date(2026, 11, 1),
    exam_to=date(2026, 12, 1),
)


def check(split: Split, as_of: datetime) -> None:
    if as_of.tzinfo is None:
        raise ValueError("as_of must include a time zone")
    _, learn_end = split.bounds(split.learn_from, split.learn_to)
    exam_start, exam_end = split.bounds(split.exam_from, split.exam_to)
    if exam_start - learn_end < LABEL_WAIT:
        raise ValueError("learning ends less than 29 days before the exam starts")
    if as_of - exam_end < LABEL_WAIT:
        raise ValueError("the exam ends less than 29 days before as_of")
