"""Stop a whole run when its changes look like bad input data and not like a decision.

One cost with a missing decimal point moves one price too far. A broken import moves too many prices
at once. The breaker has one limit for each. It never drops the bad row and applies the rest.
"""
from decimal import Context, Decimal, InvalidOperation, localcontext
from numbers import Real


class CircuitBreakerTripped(Exception):
    """`reasons` has one sentence for each problem."""

    def __init__(self, reasons: list[str]):
        super().__init__(reasons)
        self.reasons = reasons

    def __str__(self):
        return "; ".join(self.reasons)


def check_moves(changes: list[dict], *, max_move_pct: float, max_changed_share: float,
                old_key="old", new_key="new") -> None:
    """Raise CircuitBreakerTripped when one row moves too far or too many rows change.

    max_move_pct       the limit for one row, as a percentage of the old value: 30 is 30%
    max_changed_share  the limit for the run, from 0 to 1: 0.5 is half of the rows

    Pass every row that the run looked at, the rows that stay equal too. They are the base of the share.
    An old or a new value that is missing, zero, negative or not a number trips the breaker.
    """
    with localcontext(Context(prec=50)):             # the caller's own precision could round a move down
        reasons = _reasons(changes, max_move_pct, max_changed_share, old_key, new_key)
    if reasons:
        raise CircuitBreakerTripped(reasons)


def _reasons(changes, max_move_pct, max_changed_share, old_key, new_key) -> list[str]:
    move_limit, share_limit = _number(max_move_pct), _number(max_changed_share)
    if move_limit is None or move_limit < 0:
        raise ValueError(f"max_move_pct must be a number from 0 up, not {max_move_pct!r}")
    if share_limit is None or not 0 <= share_limit <= 1:
        raise ValueError(f"max_changed_share must be a number from 0 to 1, not {max_changed_share!r}")

    reasons = []
    changed = total = 0
    for total, row in enumerate(changes, 1):
        old, new = _number(row.get(old_key)), _number(row.get(new_key))
        if old is None or old <= 0:
            reasons.append(f"row {total}: the old value is {row.get(old_key)!r}, so the move has no measure")
        elif new is None or new <= 0:
            reasons.append(f"row {total}: the new value is {row.get(new_key)!r}")
        elif abs(new - old) * 100 > move_limit * old:
            reasons.append(f"row {total}: {old} to {new} is a move of {abs(new - old) * 100 / old:.1f}%, "
                           f"over the limit of {move_limit}%")
        changed += old != new or old is None
    if changed > share_limit * total:
        reasons.append(f"{changed} of {total} rows change, over the limit of {share_limit * 100:.0f}%")
    return reasons


def _number(value) -> Decimal | None:
    """An exact decimal, or None. A failed read is None, and it never becomes a zero."""
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None
