"""The generator must be deterministic, cover all 8 tables and contain the planned mess."""

from datetime import date

from ingestion.generate_eu_ecommerce_data import TIER_REVIEW_DATES, build_universe, format_eur, make_extract

EXPECTED_TABLES = {"orders", "order_items", "payments", "reviews", "customers", "sellers", "products", "geolocation"}


def test_format_eur_uses_european_separators():
    assert format_eur(1250.5) == "1.250,50 €"
    assert format_eur(-4.95) == "-4,95 €"


def test_extract_has_all_tables(small_cfg, tmp_path):
    tables = make_extract(date(2026, 1, 1), 92, small_cfg, raw_dir=tmp_path)
    assert set(tables) == EXPECTED_TABLES
    assert all(len(df) > 0 for df in tables.values())


def test_extract_is_deterministic(small_cfg, tmp_path):
    a = make_extract(date(2026, 1, 1), 30, small_cfg, raw_dir=tmp_path)
    b = make_extract(date(2026, 1, 1), 30, small_cfg, raw_dir=tmp_path)
    for name in EXPECTED_TABLES:
        assert a[name].equals(b[name]), name


def test_extract_contains_planned_messiness(small_cfg, tmp_path):
    tables = make_extract(date(2026, 1, 1), 92, small_cfg, raw_dir=tmp_path)
    orders = tables["orders"]
    assert orders["order_id"].duplicated().any(), "expected duplicate order IDs"
    prices = tables["order_items"]["price"]
    assert prices.str.endswith("€").mean() > 0.99, "prices are written the European way"
    assert (prices == "N/A").any() or prices.str.startswith("-").any(), "expected some broken prices"
    assert tables["customers"]["customer_email"].str.contains("@").any(), "expected raw PII e-mails"


def test_seller_tiers_change_over_time(small_cfg, tmp_path):
    universe = build_universe(small_cfg, raw_dir=tmp_path)
    history = universe["seller_history"]
    changed = history[history["valid_from"].isin(TIER_REVIEW_DATES)]
    assert len(changed) > 0, "at least one seller should change tier at a quarterly review"


def test_orders_only_inside_window(small_cfg, tmp_path):
    tables = make_extract(date(2025, 7, 1), 92, small_cfg, raw_dir=tmp_path)
    assert len(tables["orders"]) == 0  # history starts on 2025-07-01
