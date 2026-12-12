"""
pricing_repository.py — Static price data.
"""

import re

# diameter_mm (str from list) → { length_m (str from list) → unit_price Bs }
# Supports both "1.0" and "1", "2.0" and "2" for lengths
PRICE_TABLE: dict[str, dict[str, float]] = {
    "300": {"1.0": 100.00, "1": 100.00, "1.5": 140.00, "2.0": 180.00, "2": 180.00},
    "600": {"1.0": 180.00, "1": 180.00, "1.5": 250.00, "2.0": 320.00, "2": 320.00},
}


def _normalize_key(value: str) -> str:
    """
    Extract numeric part from template IDs.
    Examples:
      "300 mm" → "300"
      "300mm" → "300"
      "300" → "300"
      "1.5 m" → "1.5"
      "1.5m" → "1.5"
      "1 m" → "1"
      "2 m" → "2"
    """
    # Extract first number (int or float)
    match = re.match(r"^(\d+\.?\d*)", value.strip())
    if match:
        return match.group(1)
    return value


def get_unit_price(diameter: str, length: str) -> float | None:
    """Return unit price or None if combo not found."""
    import logging
    logger = logging.getLogger("montpret")

    # Normalize inputs to match pricing table keys
    norm_diameter = _normalize_key(diameter)
    norm_length = _normalize_key(length)

    logger.debug(
        "pricing_lookup: diameter=%r→%r length=%r→%r",
        diameter, norm_diameter, length, norm_length
    )

    lengths = PRICE_TABLE.get(norm_diameter)
    if lengths is None:
        logger.warning(
            "pricing_lookup_failed: diameter_not_found norm_diameter=%r available=%s",
            norm_diameter, list(PRICE_TABLE.keys())
        )
        return None

    price = lengths.get(norm_length)
    if price is None:
        logger.warning(
            "pricing_lookup_failed: length_not_found norm_length=%r available=%s",
            norm_length, list(lengths.keys())
        )

    return price
