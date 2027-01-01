import pandas as pd
import pytest

from answers import answers


@pytest.mark.parametrize(
    ("answer", "reply", "complaint", "fraud"),
    [
        (None, None, False, False),
        (None, None, True, True),
        ("pass", False, False, False),
        ("pass", None, True, True),
        ("ask", True, False, False),
        ("ask", True, True, True),
        ("ask", False, False, True),
        ("ask", None, False, None),
        ("ask", None, True, None),
        ("block", True, True, None),
    ],
)
def test_answer(
    answer: str | None, reply: bool | None, complaint: bool, fraud: bool | None
) -> None:
    payments = pd.DataFrame({"payment_id": ["p"]}, index=[7])
    complaints = pd.DataFrame({"payment_id": ["p"] if complaint else []})
    decisions = pd.DataFrame(
        {
            "payment_id": ["p" if answer else "other"],
            "decided_at": [1],
            "answer": [answer],
            "decided_by": ["model"],
            "points": [0.27],
            "block_above": [0.27],
            "ask_one_in": [None if answer == "block" else 20],
        }
    )
    replies = pd.DataFrame(
        {"payment_id": ["p"], "answered_at": [2], "confirmed": [reply]}
    )
    table, counts = answers(payments, complaints, decisions, replies.dropna())
    assert counts["no_reply"] == int(answer == "ask" and reply is None)
    assert counts["blocked_unknown"] == int(answer == "block")
    assert counts["would_block"] == counts["asked_instead"] == 0
    if fraud is None:
        assert table.empty
    else:
        assert table["fraud"].tolist() == [fraud]
        assert table["weight"].tolist() == [1]
        assert pd.api.types.is_integer_dtype(table["weight"])


def test_latest_answers_use_the_rate_at_each_payment() -> None:
    decisions = pd.DataFrame(
        [
            ("retry", 2, "ask", "model", 20),
            ("complaint", 2, "ask", "model", 10),
            ("confirmed", 2, "ask", "model", 20),
            ("silent", 2, "ask", "model", 10),
            ("blocked", 2, "block", "model", 20),
            ("rule", 2, "ask", "rule", 20),
            ("old_ask", 2, "ask", "model", None),
            ("old_block", 2, "block", "model", None),
            ("retry", 1, "block", "model", 1),
            ("other_period", 1, "ask", "model", 1),
        ],
        columns=["payment_id", "decided_at", "answer", "decided_by", "ask_one_in"],
    ).assign(points=0.9, block_above=0.27)
    payments = decisions.iloc[:8][["payment_id"]]
    complaints = pd.DataFrame({"payment_id": ["complaint"]})
    replies = pd.DataFrame(
        [
            ("retry", 4, False),
            ("complaint", 3, True),
            ("confirmed", 3, True),
            ("rule", 3, False),
            ("old_ask", 3, True),
            ("retry", 3, True),
        ],
        columns=["payment_id", "answered_at", "confirmed"],
    )
    table, counts = answers(payments, complaints, decisions, replies)
    assert list(table.itertuples(index=False, name=None)) == [
        ("retry", True, 20),
        ("complaint", True, 10),
        ("confirmed", False, 20),
        ("rule", True, 1),
        ("old_ask", False, 1),
    ]
    assert counts == {
        "would_block": 5,
        "asked_instead": 4,
        "expected_asked_instead": pytest.approx(0.35),
        "no_reply": 1,
        "blocked_unknown": 1,
    }
