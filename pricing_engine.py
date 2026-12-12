"""
pricing_engine.py — Deterministic price calculation, 2-decimal rounding.
"""

from pricing_repository import get_unit_price


def calculate_price(
    diameter: str, length: str, quantity: int
) -> tuple[float, float] | tuple[None, None]:
    """
    Returns (unit_price, total_price) rounded to 2 decimals,
    or (None, None) if the diameter/length combo is not priced.
    """
    unit_price = get_unit_price(diameter, length)
    if unit_price is None:
        return None, None

    total_price = round(unit_price * quantity, 2)
    return round(unit_price, 2), total_price
