from datetime import date, timedelta

LOAN_PERIOD = 21
MAX_RENEWALS = 2


def due_date(borrowed: date) -> date:
    """Calculate when a borrowed title must be brought back."""
    return borrowed + timedelta(days=LOAN_PERIOD)


def renew_loan(due: date, renewals: int, on_hold: bool) -> date:
    """Renew a loan unless another patron is waiting or the limit was reached."""
    if on_hold or renewals >= MAX_RENEWALS:
        raise ValueError("Loan cannot be renewed")
    return due + timedelta(days=LOAN_PERIOD)


def overdue_days(due: date, returned: date) -> int:
    return max((returned - due).days, 0)
