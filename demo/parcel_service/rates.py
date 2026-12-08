from decimal import Decimal

FREE_DELIVERY_MINIMUM = Decimal("50.00")
REMOTE_SURCHARGE = Decimal("5.00")


def delivery_fee(subtotal: Decimal, region: str) -> Decimal:
    """Calculate shipping and waive the base fee for larger baskets."""
    base = Decimal("0.00") if subtotal >= FREE_DELIVERY_MINIMUM else Decimal("7.00")
    return base + (REMOTE_SURCHARGE if region == "remote" else Decimal("0.00"))


def estimate_days(region: str, express: bool = False) -> int:
    """Return the estimated transit time in business days."""
    standard = 5 if region == "remote" else 3
    return max(1, standard - 2) if express else standard


def normalize_region(region: str) -> str:
    value = region.strip().lower()
    if value not in {"metro", "remote"}:
        raise ValueError("Unknown delivery region")
    return value
