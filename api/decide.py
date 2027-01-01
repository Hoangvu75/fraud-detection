from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

Answer = Literal["pass", "ask", "block"]


@dataclass(frozen=True)
class Limits:
    ask_above: float
    block_above: float
    ask_one_in: int

    def __post_init__(self) -> None:
        if self.ask_one_in < 0:
            raise ValueError("ASK_ONE_IN must be at least 0")


def ask_instead(payment_id: str, ask_one_in: int) -> bool:
    if ask_one_in == 0:
        return False
    # The draw must agree across pods and be independent of the simulator's reply.
    draw = sha256(f"ask instead of block:{payment_id}".encode()).digest()
    return int.from_bytes(draw, "big") % ask_one_in == 0


def by_points(points: float, limits: Limits) -> Answer:
    if points > limits.block_above:
        return "block"
    if points > limits.ask_above:
        return "ask"
    return "pass"


@dataclass(frozen=True)
class Rule:
    ask_above_amount: int
    ask_from_payments: int


def by_rule(amount: int, payments_now: int | None, rule: Rule) -> Answer:
    # The store did not answer, so only the amount can ask. The rule never blocks.
    often = payments_now is not None and payments_now >= rule.ask_from_payments
    if amount > rule.ask_above_amount or often:
        return "ask"
    return "pass"
