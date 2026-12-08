from decimal import Decimal

from rates import delivery_fee, estimate_days, normalize_region


def subtotal_for(items: list[tuple[Decimal, int]]) -> Decimal:
    """Sum unit prices multiplied by the ordered quantities."""
    if any(quantity < 1 for _, quantity in items):
        raise ValueError("Item quantities must be positive")
    return sum((price * quantity for price, quantity in items), Decimal("0.00"))


def quote_order(items, region, express=False):
    """Build a customer quote including shipping and the expected arrival."""
    zone = normalize_region(region)
    subtotal = subtotal_for(items)
    shipping = delivery_fee(subtotal, zone)
    return {"total": subtotal + shipping, "shipping": shipping, "days": estimate_days(zone, express)}


def receipt_number(order_id: int) -> str:
    return f"PARCEL-{order_id:06d}"
