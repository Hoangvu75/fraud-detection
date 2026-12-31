from decide import Limits, Rule, by_points, by_rule

LIMITS = Limits(ask_above=0.02, block_above=0.27)
RULE = Rule(ask_above_amount=2_000_000, ask_from_payments=4)


def test_by_points_at_and_around_both_limits() -> None:
    assert by_points(0.0, LIMITS) == "pass"
    assert by_points(0.02, LIMITS) == "pass"
    assert by_points(0.0200001, LIMITS) == "ask"
    assert by_points(0.27, LIMITS) == "ask"
    assert by_points(0.2700001, LIMITS) == "block"
    assert by_points(1.0, LIMITS) == "block"


def test_by_rule_asks_and_never_blocks() -> None:
    assert by_rule(2_000_000, 1, RULE) == "pass"
    assert by_rule(2_000_001, 1, RULE) == "ask"
    assert by_rule(1000, 3, RULE) == "pass"
    assert by_rule(1000, 4, RULE) == "ask"
    assert by_rule(1000, None, RULE) == "pass"
    assert by_rule(2_000_001, None, RULE) == "ask"
    assert by_rule(9_000_000, 20, RULE) == "ask"
