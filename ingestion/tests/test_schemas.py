"""Unit tests for the Pydantic contracts and European parsers (Faker-style fixtures)."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from ingestion.schemas import OrderItemRow, OrderRow, PaymentRow, ReviewRow, SellerRow, parse_eu_number, parse_timestamp

GOOD_ORDER = {
    "order_id": "a" * 32,
    "customer_id": "b" * 32,
    "order_status": "delivered",
    "carrier_name": "NordParcel",
    "order_purchase_timestamp": "2026-01-31 18:30:00",
    "order_delivered_customer_date": "03.02.2026 10:15:00",
}


@pytest.mark.parametrize(
    "text, expected",
    [("1.250,50 €", Decimal("1250.50")), ("4,95 €", Decimal("4.95")), ("-45,90 €", Decimal("-45.90")),
     ("12,00 %", Decimal("12.00")), ("52,520008", Decimal("52.520008"))],
)
def test_parse_eu_number(text, expected):
    assert parse_eu_number(text) == expected


def test_parse_eu_number_rejects_garbage():
    with pytest.raises(ValueError):
        parse_eu_number("N/A")


def test_parse_timestamp_accepts_iso_and_german():
    assert parse_timestamp("2026-01-31 18:30:00") == parse_timestamp("31.01.2026 18:30:00")


def test_valid_order_passes():
    OrderRow.model_validate(GOOD_ORDER)


@pytest.mark.parametrize(
    "patch",
    [{"customer_id": None}, {"order_purchase_timestamp": "not-a-date"}, {"order_status": "lost_in_space"}],
)
def test_broken_orders_are_rejected(patch):
    with pytest.raises(ValidationError):
        OrderRow.model_validate({**GOOD_ORDER, **patch})


def test_negative_item_price_is_rejected():
    with pytest.raises(ValidationError):
        OrderItemRow.model_validate({"order_id": "x", "order_item_id": 1, "product_id": "p", "seller_id": "s",
                                     "price": "-10,00 €", "freight_value": "0,00 €"})


def test_only_refunds_may_be_negative():
    base = {"order_id": "x", "payment_sequential": 1, "payment_installments": 1, "payment_value": "-20,00 €"}
    PaymentRow.model_validate({**base, "payment_type": "refund"})
    with pytest.raises(ValidationError):
        PaymentRow.model_validate({**base, "payment_type": "paypal"})


def test_review_score_range():
    with pytest.raises(ValidationError):
        ReviewRow.model_validate({"review_id": "r", "order_id": "o", "review_score": 7})


def test_seller_tier_and_commission():
    SellerRow.model_validate({"seller_id": "s", "fulfillment_tier": "Gold", "commission_rate": "12,00 %",
                              "seller_updated_at": "2025-10-01 00:00:00"})
    with pytest.raises(ValidationError):
        SellerRow.model_validate({"seller_id": "s", "fulfillment_tier": "Platinum", "commission_rate": "12,00 %",
                                  "seller_updated_at": "2025-10-01 00:00:00"})
