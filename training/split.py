from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
# A stolen payment looks honest until the customer complains, and that takes up to 29 days.
LABEL_WAIT = timedelta(days=29)


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=VIETNAM)


@dataclass(frozen=True)
class Split:
    learn_from: date
    learn_to: date
    exam_from: date
    exam_to: date

    def periods(self) -> tuple[tuple[str, datetime, datetime], ...]:
        return (
            ("learn", midnight(self.learn_from), midnight(self.learn_to)),
            ("exam", midnight(self.exam_from), midnight(self.exam_to)),
        )


def split_for(night: date) -> Split:
    exam_to = night - LABEL_WAIT
    exam_from = exam_to - timedelta(days=30)
    learn_to = exam_from - LABEL_WAIT
    learn_from = date(2026, 9, 1)
    if learn_to - learn_from < timedelta(days=14):
        raise ValueError("There are fewer than 14 days to learn from.")
    if exam_to > date(2027, 1, 1):
        raise ValueError(
            "From 2027-01-01 on, blocked payments get no complaints. "
            "Learning from them makes the model blind: docs/notes/blind.md."
        )
    return Split(learn_from, learn_to, exam_from, exam_to)
