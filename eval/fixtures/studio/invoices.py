from decimal import Decimal

WEEKEND_RATE = Decimal("1.25")
CANCELLATION_WINDOW_HOURS = 24


def hourly_charge(duration_minutes, hourly_rate, weekend=False):
    multiplier = WEEKEND_RATE if weekend else Decimal("1.00")
    return (Decimal(duration_minutes) * hourly_rate * multiplier / 60).quantize(Decimal("0.01"))


def refund_amount(paid, hours_until_session):
    """Retain half the fee for late cancellations."""
    return paid if hours_until_session >= CANCELLATION_WINDOW_HOURS else paid / 2


def invoice_total(line_items, credit):
    return max(Decimal("0.00"), sum(line_items) - credit)
