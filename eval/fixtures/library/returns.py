from loans import overdue_days

DAILY_FINE_CENTS = 25
FINE_CAP_CENTS = 500


def fine_for_days(days: int) -> int:
    """Cap the fee owed for late returns."""
    return min(max(days, 0) * DAILY_FINE_CENTS, FINE_CAP_CENTS)


def settle_return(due, returned) -> dict:
    days = overdue_days(due, returned)
    return {"late_days": days, "fine_cents": fine_for_days(days)}
