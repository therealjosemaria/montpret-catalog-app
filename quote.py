"""
quote.py — Quote entity.
"""

from datetime import datetime, timezone, timedelta

BOLIVIA_TZ = timezone(timedelta(hours=-4))


class Quote:
    __slots__ = (
        "diameter",
        "length",
        "quantity",
        "unit_price",
        "total_price",
        "transport_zone",
        "customer_name",
        "customer_phone",
        "created_at_utc",
    )

    def __init__(
        self,
        diameter: str,
        length: str,
        quantity: int,
        unit_price: float,
        total_price: float,
        transport_zone: str = "",
        customer_name: str = "",
        customer_phone: str = "",
    ):
        self.diameter = diameter
        self.length = length
        self.quantity = quantity
        self.unit_price = unit_price
        self.total_price = total_price
        self.transport_zone = transport_zone
        self.customer_name = customer_name
        self.customer_phone = customer_phone
        self.created_at_utc: datetime = datetime.now(timezone.utc)

    @property
    def created_at_bo(self) -> datetime:
        return self.created_at_utc.astimezone(BOLIVIA_TZ)

    @property
    def created_at_bo_str(self) -> str:
        return self.created_at_bo.strftime("%d/%m/%Y %H:%M")

    def to_dict(self) -> dict:
        return {
            "diameter": self.diameter,
            "length": self.length,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "total_price": self.total_price,
            "transport_zone": self.transport_zone,
            "customer_name": self.customer_name,
            "customer_phone": self.customer_phone,
            "created_at_utc": self.created_at_utc.isoformat(),
            "created_at_bo": self.created_at_bo_str,
        }
