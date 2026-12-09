"""
Pydantic data contracts for the 8 raw marketplace tables.

Each model is a "bouncer at the club door": a row either fits the contract and
gets into the RAW layer, or it is turned away to raw.quarantine_events (the
dead-letter queue) together with the reason.

Important design choice: the models only *check* the row. The RAW layer keeps
the original strings (e.g. "1.250,50 €") so Bronze is a faithful copy of the
source. Type casting happens later in dbt staging, where it is version-controlled
and testable.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

TIMESTAMP_FORMATS = ("%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%Y-%m-%d")

ORDER_STATUSES = {"created", "approved", "invoiced", "processing", "shipped", "delivered",
                  "canceled", "unavailable", "refunded"}
PAYMENT_TYPES = {"credit_card", "paypal", "klarna", "sepa_debit", "sofort", "ideal", "voucher",
                 "refund", "boleto", "debit_card", "not_defined"}
SELLER_TIERS = {"Gold", "Silver", "Bronze"}


# ---------------------------------------------------------------------------
# Reusable parsers (also imported by the unit tests)
# ---------------------------------------------------------------------------
def parse_timestamp(value: str) -> datetime:
    """Accept ISO ('2026-01-31 18:30:00') or German ('31.01.2026 18:30:00') timestamps."""
    for fmt in TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    raise ValueError(f"unparseable timestamp '{value}'")


def parse_eu_number(value: str) -> Decimal:
    """'1.250,50 €' -> Decimal('1250.50'); '12,00 %' -> Decimal('12.00')."""
    cleaned = value.replace("€", "").replace("%", "").replace(" ", "").strip()
    cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"not a European number: '{value}'") from exc


def _check_optional_ts(value: Optional[str]) -> Optional[str]:
    if value is None or value == "":
        return None
    parse_timestamp(value)
    return value


class RawRow(BaseModel):
    """Base settings: rows stay strings, unknown extra columns are allowed."""

    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Transaction tables
# ---------------------------------------------------------------------------
class OrderRow(RawRow):
    order_id: str
    customer_id: str
    order_status: str
    carrier_name: Optional[str] = None
    order_purchase_timestamp: str
    order_approved_at: Optional[str] = None
    order_delivered_carrier_date: Optional[str] = None
    order_delivered_customer_date: Optional[str] = None
    order_estimated_delivery_date: Optional[str] = None
    order_updated_at: Optional[str] = None

    @field_validator("order_status")
    @classmethod
    def known_status(cls, v: str) -> str:
        if v not in ORDER_STATUSES:
            raise ValueError(f"unknown order_status '{v}'")
        return v

    @field_validator("order_purchase_timestamp")
    @classmethod
    def purchase_is_timestamp(cls, v: str) -> str:
        parse_timestamp(v)
        return v

    @field_validator("order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date",
                     "order_estimated_delivery_date", "order_updated_at")
    @classmethod
    def optional_timestamps(cls, v: Optional[str]) -> Optional[str]:
        return _check_optional_ts(v)


class OrderItemRow(RawRow):
    order_id: str
    order_item_id: int
    product_id: str
    seller_id: str
    shipping_limit_date: Optional[str] = None
    price: str
    freight_value: str

    @field_validator("price", "freight_value")
    @classmethod
    def non_negative_eur(cls, v: str) -> str:
        if parse_eu_number(v) < 0:
            raise ValueError(f"negative amount '{v}'")
        return v

    @field_validator("shipping_limit_date")
    @classmethod
    def limit_is_timestamp(cls, v: Optional[str]) -> Optional[str]:
        return _check_optional_ts(v)


class PaymentRow(RawRow):
    order_id: str
    payment_sequential: int
    payment_type: str
    payment_installments: int
    payment_value: str
    payment_timestamp: Optional[str] = None

    @field_validator("payment_type")
    @classmethod
    def known_type(cls, v: str) -> str:
        if v not in PAYMENT_TYPES:
            raise ValueError(f"unknown payment_type '{v}'")
        return v

    @model_validator(mode="after")
    def sign_matches_type(self) -> "PaymentRow":
        # Only refunds may carry a negative amount.
        amount = parse_eu_number(self.payment_value)
        if amount < 0 and self.payment_type != "refund":
            raise ValueError("negative payment that is not a refund")
        return self


class ReviewRow(RawRow):
    review_id: str
    order_id: str
    review_score: int
    review_comment_message: Optional[str] = None
    review_creation_date: Optional[str] = None
    review_answer_timestamp: Optional[str] = None

    @field_validator("review_score")
    @classmethod
    def score_range(cls, v: int) -> int:
        if not 1 <= v <= 5:
            raise ValueError(f"review_score {v} outside 1-5")
        return v


# ---------------------------------------------------------------------------
# Master data tables
# ---------------------------------------------------------------------------
class CustomerRow(RawRow):
    customer_id: str
    customer_unique_id: str
    customer_country: str


class SellerRow(RawRow):
    seller_id: str
    fulfillment_tier: str
    commission_rate: str
    seller_updated_at: str

    @field_validator("fulfillment_tier")
    @classmethod
    def known_tier(cls, v: str) -> str:
        if v not in SELLER_TIERS:
            raise ValueError(f"unknown tier '{v}'")
        return v

    @field_validator("commission_rate")
    @classmethod
    def rate_in_range(cls, v: str) -> str:
        if not 0 <= parse_eu_number(v) <= 50:
            raise ValueError(f"commission '{v}' outside 0-50 %")
        return v

    @field_validator("seller_updated_at")
    @classmethod
    def updated_is_timestamp(cls, v: str) -> str:
        parse_timestamp(v)
        return v


class ProductRow(RawRow):
    product_id: str
    product_category_name: Optional[str] = None


class GeolocationRow(RawRow):
    geolocation_zip_code_prefix: str
    geolocation_lat: str
    geolocation_lng: str

    @field_validator("geolocation_lat", "geolocation_lng")
    @classmethod
    def is_coordinate(cls, v: str) -> str:
        parse_eu_number(v)
        return v


# Table name -> (contract, columns that identify a business record)
CONTRACTS: dict[str, type[RawRow]] = {
    "orders": OrderRow,
    "order_items": OrderItemRow,
    "payments": PaymentRow,
    "reviews": ReviewRow,
    "customers": CustomerRow,
    "sellers": SellerRow,
    "products": ProductRow,
    "geolocation": GeolocationRow,
}
