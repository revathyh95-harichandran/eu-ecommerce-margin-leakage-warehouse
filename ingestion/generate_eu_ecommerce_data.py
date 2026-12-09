"""
Synthetic European e-commerce marketplace generator.

What it does
------------
Builds 8 relational tables that look like an export from a multi-vendor
marketplace operating across the EU:

    orders, order_items, payments, reviews,
    customers, sellers, products, geolocation

Why it exists
-------------
I want a realistic, *messy* source system without paying for data or touching
real customer records. The generator deliberately injects the problems I see in
real marketplace exports, so the pipeline has something real to defend against:

    * EUR prices written the European way ("1.250,50 €")
    * mixed timestamp formats (ISO and German "31.12.2025 18:30:00")
    * duplicate order IDs (exact copies and stale status versions)
    * impossible timelines (delivered before it was shipped)
    * broken rows (missing keys, "N/A" prices, review score 7)
    * raw PII (names, e-mails, phone numbers, street addresses)
    * seller fulfilment tiers that change every quarter (for SCD Type 2)

Everyday example: think of it as a flight simulator for data engineers. The
"weather" is fake, but the turbulence is the same kind you meet in production.

Real-data fallback
------------------
If the public Olist CSV files are placed in data/raw/ (e.g.
data/raw/olist_orders_dataset.csv), they are used as the backbone instead of the
synthetic universe. Prices are converted from BRL to EUR, dates are shifted into
the project window and EU-style formatting/messiness is applied on top.

Usage
-----
    python ingestion/generate_eu_ecommerce_data.py --run-date 2026-07-01 --lookback-days 92

The output lands in data/raw/<run-date>/<table>.csv (UTF-8).
The same seed + run date always produces the same files (idempotent extracts).
"""

from __future__ import annotations

import argparse
import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

# ---------------------------------------------------------------------------
# Global settings
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

# The business window the marketplace history covers (12 months).
HISTORY_START = datetime(2025, 7, 1)
HISTORY_END = datetime(2026, 7, 1)  # exclusive

# Quarterly seller reviews: on these dates a seller can move up or down a tier.
TIER_REVIEW_DATES = [
    datetime(2025, 10, 1),
    datetime(2026, 1, 1),
    datetime(2026, 4, 1),
    datetime(2026, 7, 1),
]

COUNTRY_WEIGHTS = {
    "DE": 0.40, "FR": 0.15, "NL": 0.10, "AT": 0.08,
    "IT": 0.08, "PL": 0.07, "ES": 0.07, "BE": 0.05,
}
COUNTRY_LOCALE = {
    "DE": "de_DE", "FR": "fr_FR", "NL": "nl_NL", "AT": "de_AT",
    "IT": "it_IT", "PL": "pl_PL", "ES": "es_ES", "BE": "nl_BE",
}
COUNTRY_CENTROID = {
    "DE": (51.16, 10.45), "FR": (46.60, 1.89), "NL": (52.13, 5.29), "AT": (47.52, 14.55),
    "IT": (41.87, 12.57), "PL": (51.92, 19.15), "ES": (40.46, -3.75), "BE": (50.50, 4.47),
}
SELLER_COUNTRY_WEIGHTS = {
    "DE": 0.50, "PL": 0.15, "NL": 0.10, "FR": 0.08, "IT": 0.07, "ES": 0.05, "AT": 0.05,
}

# Product categories with a typical (median) price in EUR and weight in grams.
CATEGORIES = {
    "fashion_apparel": (45.0, 600),
    "fashion_shoes": (79.0, 1200),
    "electronics_accessories": (89.0, 700),
    "home_kitchen": (35.0, 1500),
    "beauty_personal_care": (22.0, 300),
    "sports_outdoor": (55.0, 1800),
    "toys_games": (28.0, 900),
    "furniture_decor": (220.0, 14000),
    "books_media": (15.0, 500),
    "pet_supplies": (25.0, 2500),
}

# Fictional last-mile carriers. Late probabilities are only known to the
# generator; the warehouse has to *discover* them from the data.
CARRIER_LATE_PROB = {
    "NordParcel": 0.05,
    "RheinExpress": 0.08,
    "EuroLink Logistics": 0.12,
    "CityHop Couriers": 0.21,
    "AlpenFreight": 0.10,
}
CARRIER_BY_COUNTRY = {
    "DE": {"NordParcel": 0.35, "RheinExpress": 0.28, "CityHop Couriers": 0.22, "EuroLink Logistics": 0.15},
    "AT": {"AlpenFreight": 0.55, "NordParcel": 0.25, "EuroLink Logistics": 0.20},
    "IT": {"AlpenFreight": 0.45, "EuroLink Logistics": 0.40, "CityHop Couriers": 0.15},
    "DEFAULT": {"EuroLink Logistics": 0.45, "RheinExpress": 0.25, "CityHop Couriers": 0.20, "NordParcel": 0.10},
}

TIER_COMMISSION = {"Gold": 0.12, "Silver": 0.14, "Bronze": 0.16}

PAYMENT_TYPES = ["credit_card", "paypal", "klarna", "sepa_debit", "sofort"]
PAYMENT_WEIGHTS = [0.22, 0.30, 0.25, 0.13, 0.10]

ISO_FMT = "%Y-%m-%d %H:%M:%S"
GERMAN_FMT = "%d.%m.%Y %H:%M:%S"


@dataclass
class GeneratorConfig:
    """Size knobs. Defaults give ~48k orders and a DuckDB file well under 150 MB."""

    seed: int = 42
    n_customers: int = 30_000
    n_sellers: int = 400
    n_products: int = 3_000
    orders_per_day: float = 130.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def stable_id(prefix: str, number: int) -> str:
    """Return a 32-char hex ID (Olist style) that is stable for a given number."""
    return hashlib.md5(f"{prefix}-{number}".encode("utf-8")).hexdigest()  # nosec B324 - not used for security


def format_eur(value: float) -> str:
    """Format a number the European way: 1250.5 -> '1.250,50 €'."""
    us_style = f"{value:,.2f}"  # '1,250.50'
    eu_style = us_style.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{eu_style} €"


def format_decimal_eu(value: float, digits: int = 6) -> str:
    """Format a coordinate with a decimal comma: 52.52 -> '52,520000'."""
    return f"{value:.{digits}f}".replace(".", ",")


def format_ts(ts: pd.Series, german_share: float, rng: np.random.Generator) -> pd.Series:
    """Turn timestamps into strings. A share of rows uses the German format."""
    iso = ts.dt.strftime(ISO_FMT)
    german = ts.dt.strftime(GERMAN_FMT)
    use_german = rng.random(len(ts)) < german_share
    out = iso.where(~use_german, german)
    return out.where(ts.notna(), None)


def weighted_choice(rng: np.random.Generator, weights: dict, size: int) -> np.ndarray:
    keys = list(weights.keys())
    probs = np.array(list(weights.values()), dtype=float)
    return rng.choice(keys, size=size, p=probs / probs.sum())


# ---------------------------------------------------------------------------
# Step 1 - reference data: geolocation, customers, sellers, products
# ---------------------------------------------------------------------------
def build_geolocation(rng: np.random.Generator) -> pd.DataFrame:
    """Postcode prefixes per country with a few repeated coordinate rows per zip
    (like Olist, where one zip appears many times with slightly different points)."""
    rows = []
    for country, locale in COUNTRY_LOCALE.items():
        fake = Faker(locale)
        fake.seed_instance(int(rng.integers(0, 1_000_000)))
        lat0, lng0 = COUNTRY_CENTROID[country]
        for _ in range(120):
            zip_prefix = str(fake.postcode()).replace(" ", "")[:5]
            city = fake.city()
            base_lat = lat0 + rng.normal(0, 1.2)
            base_lng = lng0 + rng.normal(0, 1.6)
            for _ in range(int(rng.integers(1, 4))):
                rows.append({
                    "geolocation_zip_code_prefix": zip_prefix,
                    "geolocation_lat": format_decimal_eu(base_lat + rng.normal(0, 0.01)),
                    "geolocation_lng": format_decimal_eu(base_lng + rng.normal(0, 0.01)),
                    "geolocation_city": city,
                    "geolocation_country": country,
                })
    return pd.DataFrame(rows)


def build_customers(rng: np.random.Generator, cfg: GeneratorConfig, geo: pd.DataFrame) -> pd.DataFrame:
    """Customers with raw PII. Names are drawn from per-locale pools for speed."""
    countries = weighted_choice(rng, COUNTRY_WEIGHTS, cfg.n_customers)
    frames = []
    for country, locale in COUNTRY_LOCALE.items():
        idx = np.where(countries == country)[0]
        if len(idx) == 0:
            continue
        fake = Faker(locale)
        fake.seed_instance(int(rng.integers(0, 1_000_000)))
        first_pool = [fake.first_name() for _ in range(250)]
        last_pool = [fake.last_name() for _ in range(250)]
        street_pool = [fake.street_address() for _ in range(400)]
        phone_pool = [fake.phone_number() for _ in range(400)]
        geo_c = geo[geo["geolocation_country"] == country].drop_duplicates("geolocation_zip_code_prefix")

        first = rng.choice(first_pool, len(idx))
        last = rng.choice(last_pool, len(idx))
        geo_pick = geo_c.iloc[rng.integers(0, len(geo_c), len(idx))]
        domains = rng.choice(["gmail.com", "web.de", "gmx.de", "outlook.com", "yahoo.fr", "proton.me"], len(idx))
        emails = [
            f"{f.lower()}.{l.lower()}{n}@{d}".replace(" ", "")
            for f, l, n, d in zip(first, last, rng.integers(1, 999, len(idx)), domains)
        ]
        frames.append(pd.DataFrame({
            "_row": idx,
            "customer_first_name": first,
            "customer_last_name": last,
            "customer_email": emails,
            "customer_phone": rng.choice(phone_pool, len(idx)),
            "customer_street_address": rng.choice(street_pool, len(idx)),
            "customer_zip_code_prefix": geo_pick["geolocation_zip_code_prefix"].to_numpy(),
            "customer_city": geo_pick["geolocation_city"].to_numpy(),
            "customer_country": country,
        }))
    customers = pd.concat(frames).sort_values("_row").reset_index(drop=True)
    customers.insert(0, "customer_id", [stable_id("cust", i) for i in range(cfg.n_customers)])
    # A person can hold several customer_ids (guest checkout) -> customer_unique_id.
    unique_pool = int(cfg.n_customers * 0.92)
    customers.insert(1, "customer_unique_id", [stable_id("person", int(i)) for i in rng.integers(0, unique_pool, cfg.n_customers)])
    signup_days = rng.integers(0, 900, cfg.n_customers)
    customers["customer_created_at"] = [
        (HISTORY_START - timedelta(days=int(d))).strftime(ISO_FMT) for d in signup_days
    ]
    # 1% of e-mails are malformed (typed without "@") - realistic form-input noise.
    bad = rng.random(cfg.n_customers) < 0.01
    customers.loc[bad, "customer_email"] = customers.loc[bad, "customer_email"].str.replace("@", " at ", regex=False)
    return customers.drop(columns="_row")


def build_seller_history(rng: np.random.Generator, cfg: GeneratorConfig, geo: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sellers plus a full tier history (one row per tier period).

    Each seller has a hidden 'reliability' score. At every quarterly review the
    score drifts a little and the tier is recomputed from it. That is how tiers
    change over time - exactly what an SCD Type 2 dimension must remember.
    """
    fake = Faker("de_DE")
    fake.seed_instance(cfg.seed)
    countries = weighted_choice(rng, SELLER_COUNTRY_WEIGHTS, cfg.n_sellers)
    reliability = rng.beta(5, 2, cfg.n_sellers)

    # 90% of sellers were onboarded before the window, 10% join during the year.
    onboard_days = rng.integers(0, 900, cfg.n_sellers)
    onboarded = [HISTORY_START - timedelta(days=int(d)) for d in onboard_days]
    late_joiners = rng.random(cfg.n_sellers) < 0.10
    for i in np.where(late_joiners)[0]:
        onboarded[i] = HISTORY_START + timedelta(days=int(rng.integers(10, 300)), hours=int(rng.integers(8, 18)))

    def tier_for(score: float) -> str:
        if score >= 0.78:
            return "Gold"
        if score >= 0.58:
            return "Silver"
        return "Bronze"

    sellers, history = [], []
    for i in range(cfg.n_sellers):
        seller_id = stable_id("seller", i)
        country = countries[i]
        geo_c = geo[geo["geolocation_country"] == country]
        if geo_c.empty:
            geo_c = geo
        g = geo_c.iloc[int(rng.integers(0, len(geo_c)))]
        company = fake.company()
        sellers.append({
            "seller_id": seller_id,
            "seller_name": company,
            "seller_email": f"ops@{company.lower().replace(' ', '').replace('&', '').replace(',', '')[:18]}.example",
            "seller_phone": fake.phone_number(),
            "seller_zip_code_prefix": g["geolocation_zip_code_prefix"],
            "seller_city": g["geolocation_city"],
            "seller_country": country,
            "seller_onboarded_at": onboarded[i],
            "_reliability": reliability[i],
        })
        # Walk through the quarterly reviews and record a new period when the tier changes.
        score = reliability[i]
        current_tier = tier_for(score)
        history.append({"seller_id": seller_id, "valid_from": onboarded[i], "fulfillment_tier": current_tier, "reliability": score})
        for review in TIER_REVIEW_DATES:
            if review <= onboarded[i]:
                continue
            score = float(np.clip(score + rng.normal(0, 0.09), 0.05, 0.99))
            new_tier = tier_for(score)
            if new_tier != current_tier:
                history.append({"seller_id": seller_id, "valid_from": review, "fulfillment_tier": new_tier, "reliability": score})
                current_tier = new_tier
            else:
                history[-1]["reliability"] = score
    return pd.DataFrame(sellers), pd.DataFrame(history)


def sellers_as_of(sellers: pd.DataFrame, history: pd.DataFrame, as_of: datetime) -> pd.DataFrame:
    """What the seller master table looks like when extracted on `as_of`."""
    known = sellers[sellers["seller_onboarded_at"] <= as_of].copy()
    h = history[history["valid_from"] <= as_of].sort_values("valid_from").groupby("seller_id").tail(1)
    out = known.merge(h[["seller_id", "fulfillment_tier", "valid_from"]], on="seller_id", how="inner")
    out["commission_rate"] = out["fulfillment_tier"].map(TIER_COMMISSION).map(lambda r: f"{r * 100:.2f}".replace(".", ",") + " %")
    out["seller_updated_at"] = out["valid_from"].dt.strftime(ISO_FMT)
    out["seller_onboarded_at"] = out["seller_onboarded_at"].dt.strftime(ISO_FMT)
    cols = [
        "seller_id", "seller_name", "seller_email", "seller_phone", "seller_zip_code_prefix",
        "seller_city", "seller_country", "fulfillment_tier", "commission_rate",
        "seller_onboarded_at", "seller_updated_at",
    ]
    return out[cols]


def build_products(rng: np.random.Generator, cfg: GeneratorConfig) -> pd.DataFrame:
    cats = rng.choice(list(CATEGORIES.keys()), cfg.n_products, p=[0.18, 0.10, 0.12, 0.13, 0.10, 0.10, 0.08, 0.04, 0.07, 0.08])
    medians = np.array([CATEGORIES[c][0] for c in cats])
    weights = np.array([CATEGORIES[c][1] for c in cats])
    return pd.DataFrame({
        "product_id": [stable_id("prod", i) for i in range(cfg.n_products)],
        "product_category_name": cats,
        "product_weight_g": (weights * rng.lognormal(0, 0.35, cfg.n_products)).round().astype(int),
        "product_length_cm": rng.integers(10, 80, cfg.n_products),
        "product_height_cm": rng.integers(2, 50, cfg.n_products),
        "product_width_cm": rng.integers(8, 60, cfg.n_products),
        "_list_price": np.round(medians * rng.lognormal(0, 0.45, cfg.n_products), 2),
    })


# ---------------------------------------------------------------------------
# Step 2 - transactional data: orders, items, payments, reviews
# ---------------------------------------------------------------------------
def build_transactions(
    rng: np.random.Generator,
    cfg: GeneratorConfig,
    customers: pd.DataFrame,
    sellers: pd.DataFrame,
    history: pd.DataFrame,
    products: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    # --- 2a. Purchase timestamps with weekly and seasonal patterns -------------
    days = pd.date_range(HISTORY_START, HISTORY_END - timedelta(days=1), freq="D")
    month_factor = {7: 0.90, 8: 0.88, 9: 0.97, 10: 1.0, 11: 1.45, 12: 1.35, 1: 0.85, 2: 0.88, 3: 0.98, 4: 1.0, 5: 1.02, 6: 0.95}
    counts = [
        rng.poisson(cfg.orders_per_day * month_factor[d.month] * (1.12 if d.weekday() in (0, 6) else 0.97))
        for d in days
    ]
    purchase = np.concatenate([
        np.datetime64(d.to_datetime64()) + (rng.integers(6 * 3600, 23 * 3600, c)).astype("timedelta64[s]")
        for d, c in zip(days, counts)
    ])
    n = len(purchase)
    orders = pd.DataFrame({"order_purchase_timestamp": pd.to_datetime(purchase)})
    orders.insert(0, "order_id", [stable_id("order", i) for i in range(n)])

    # --- 2b. Customer, seller (only sellers already onboarded) and carrier ---
    cust_idx = rng.integers(0, len(customers), n)
    orders["customer_id"] = customers["customer_id"].to_numpy()[cust_idx]
    cust_country = customers["customer_country"].to_numpy()[cust_idx]

    seller_weights = rng.pareto(1.6, len(sellers)) + 0.2
    seller_idx = rng.choice(len(sellers), n, p=seller_weights / seller_weights.sum())
    onboarded = sellers["seller_onboarded_at"].to_numpy()
    early = np.where(onboarded < np.datetime64(HISTORY_START))[0]
    too_new = onboarded[seller_idx] > orders["order_purchase_timestamp"].to_numpy()
    seller_idx[too_new] = rng.choice(early, too_new.sum())
    orders["_seller_id"] = sellers["seller_id"].to_numpy()[seller_idx]
    seller_country = sellers["seller_country"].to_numpy()[seller_idx]
    cross_border = seller_country != cust_country

    carriers = np.empty(n, dtype=object)
    for country in np.unique(cust_country):
        mask = cust_country == country
        carriers[mask] = weighted_choice(rng, CARRIER_BY_COUNTRY.get(country, CARRIER_BY_COUNTRY["DEFAULT"]), mask.sum())
    orders["carrier_name"] = carriers

    # --- 2c. Seller reliability at purchase time drives dispatch delays ------
    h = history.sort_values("valid_from")
    orders_sorted = orders[["order_id", "_seller_id", "order_purchase_timestamp"]].sort_values("order_purchase_timestamp")
    asof = pd.merge_asof(
        orders_sorted, h.rename(columns={"seller_id": "_seller_id"}),
        left_on="order_purchase_timestamp", right_on="valid_from", by="_seller_id", direction="backward",
    ).set_index("order_id").reindex(orders["order_id"])
    reliability = asof["reliability"].fillna(0.6).to_numpy()
    p_seller_late = 0.02 + 0.32 * (1 - reliability) ** 2
    seller_late = rng.random(n) < p_seller_late
    seller_delay_h = np.where(seller_late, rng.integers(26, 5 * 24, n), 0)

    # --- 2d. Timeline: purchase -> approved -> carrier pickup -> delivered ---
    approve_min = rng.integers(5, 24 * 60, n)
    handling_h = rng.integers(8, 44, n)
    peak = (orders["order_purchase_timestamp"].dt.month.isin([11, 12])).to_numpy()
    late_p = np.array([CARRIER_LATE_PROB[c] for c in carriers]) * np.where(peak, 1.8, 1.0)
    carrier_late = rng.random(n) < late_p
    carrier_delay_h = np.where(carrier_late, rng.integers(24, 7 * 24, n), 0)
    transit_h = np.where(cross_border, 4 * 24, 2 * 24) + rng.integers(-10, 14, n)
    promised_days = np.where(cross_border, 7, 4)

    p = orders["order_purchase_timestamp"]
    orders["order_approved_at"] = p + pd.to_timedelta(approve_min, unit="m")
    orders["order_delivered_carrier_date"] = orders["order_approved_at"] + pd.to_timedelta(handling_h + seller_delay_h, unit="h")
    orders["order_delivered_customer_date"] = orders["order_delivered_carrier_date"] + pd.to_timedelta(transit_h + carrier_delay_h, unit="h")
    orders["order_estimated_delivery_date"] = (p + pd.to_timedelta(promised_days, unit="D")).dt.normalize() + pd.Timedelta(hours=23, minutes=59, seconds=59)

    status = np.full(n, "delivered", dtype=object)
    roll = rng.random(n)
    status[roll < 0.018] = "canceled"
    status[(roll >= 0.018) & (roll < 0.022)] = "unavailable"
    orders["order_status"] = status
    not_shipped = np.isin(status, ["canceled", "unavailable"])
    orders.loc[not_shipped, ["order_delivered_carrier_date", "order_delivered_customer_date"]] = pd.NaT
    orders["order_updated_at"] = orders["order_delivered_customer_date"].fillna(orders["order_approved_at"] + pd.Timedelta(hours=6))

    # --- 2e. Order items -----------------------------------------------------
    n_items = rng.choice([1, 2, 3, 4], n, p=[0.74, 0.18, 0.06, 0.02])
    item_order = np.repeat(np.arange(n), n_items)
    item_seq = np.concatenate([np.arange(1, k + 1) for k in n_items])
    prod_idx = rng.integers(0, len(products), len(item_order))
    price = np.round(products["_list_price"].to_numpy()[prod_idx] * rng.uniform(0.95, 1.05, len(item_order)), 2)
    items = pd.DataFrame({
        "order_id": orders["order_id"].to_numpy()[item_order],
        "order_item_id": item_seq,
        "product_id": products["product_id"].to_numpy()[prod_idx],
        "seller_id": orders["_seller_id"].to_numpy()[item_order],
        "shipping_limit_date": (orders["order_approved_at"] + pd.Timedelta(days=2)).to_numpy()[item_order],
        "_price": price,
    })
    # Customer shipping fee: free above 49 EUR basket, otherwise 4,95 (7,95 cross-border) on item 1.
    basket = items.groupby("order_id")["_price"].transform("sum")
    fee = np.where(cross_border[item_order], 7.95, 4.95)
    items["_freight"] = np.where((basket < 49) & (items["order_item_id"] == 1), fee, 0.0)

    # --- 2f. Payments (charge + optional voucher split + refunds) ------------
    order_total = items.groupby("order_id")[["_price", "_freight"]].sum().sum(axis=1).reindex(orders["order_id"]).to_numpy()
    pay_type = rng.choice(PAYMENT_TYPES, n, p=PAYMENT_WEIGHTS)
    pay_type[(cust_country == "NL") & (rng.random(n) < 0.6)] = "ideal"
    voucher = (rng.random(n) < 0.06) & (order_total > 30)
    voucher_amt = np.where(voucher, np.round(rng.uniform(5, 20, n), 2), 0.0)
    pay_rows = [pd.DataFrame({
        "order_id": orders["order_id"],
        "payment_sequential": 1,
        "payment_type": pay_type,
        "payment_installments": np.where(pay_type == "credit_card", rng.integers(1, 7, n), 1),
        "_value": np.round(order_total - voucher_amt, 2),
        "payment_timestamp": orders["order_approved_at"],
    })]
    pay_rows.append(pd.DataFrame({
        "order_id": orders["order_id"][voucher],
        "payment_sequential": 2,
        "payment_type": "voucher",
        "payment_installments": 1,
        "_value": voucher_amt[voucher],
        "payment_timestamp": orders["order_approved_at"][voucher],
    }))

    # Refund logic: the later the parcel, the more likely a goodwill refund.
    delivered = orders["order_delivered_customer_date"]
    delay_days = ((delivered.dt.normalize() - orders["order_estimated_delivery_date"].dt.normalize()).dt.days).fillna(0).clip(lower=0).to_numpy()
    r = rng.random(n)
    refund_share = np.zeros(n)
    refund_share[(delay_days == 0) & (r < 0.02)] = 1.0                           # damaged / lost
    m1 = (delay_days >= 1) & (delay_days <= 2) & (r < 0.18)
    refund_share[m1] = rng.uniform(0.10, 0.20, n)[m1]                            # goodwill voucher
    m2 = (delay_days >= 3) & (delay_days <= 5) & (r < 0.38)
    refund_share[m2] = rng.uniform(0.30, 1.00, n)[m2]                            # partial refund
    m3 = (delay_days > 5) & (r < 0.62)
    refund_share[m3] = 1.0                                                      # full refund
    refund_share[orders["order_status"].to_numpy() == "canceled"] = 1.0
    refunded = refund_share > 0
    refund_ts = np.where(
        orders["order_status"].to_numpy() == "canceled",
        orders["order_approved_at"] + pd.Timedelta(days=1),
        delivered + pd.to_timedelta(rng.integers(1, 10, n), unit="D"),
    )
    pay_rows.append(pd.DataFrame({
        "order_id": orders["order_id"][refunded],
        "payment_sequential": np.where(voucher, 3, 2)[refunded],
        "payment_type": "refund",
        "payment_installments": 1,
        "_value": -np.round(order_total * refund_share, 2)[refunded],
        "payment_timestamp": pd.to_datetime(refund_ts[refunded]),
    }))
    payments = pd.concat(pay_rows, ignore_index=True).sort_values(["order_id", "payment_sequential"])
    orders.loc[refunded & (orders["order_status"] == "delivered").to_numpy() & (refund_share == 1.0), "order_status"] = "refunded"

    # --- 2g. Reviews: late parcels get angry reviews ------------------------
    has_review = (rng.random(n) < 0.82) & orders["order_delivered_customer_date"].notna().to_numpy()
    score = np.empty(n, dtype=int)
    for mask, probs in [
        (delay_days == 0, [0.03, 0.03, 0.09, 0.25, 0.60]),
        ((delay_days >= 1) & (delay_days <= 3), [0.15, 0.15, 0.25, 0.25, 0.20]),
        (delay_days > 3, [0.45, 0.20, 0.15, 0.12, 0.08]),
    ]:
        score[mask] = rng.choice([1, 2, 3, 4, 5], mask.sum(), p=probs)
    comments_good = ["Schnelle Lieferung, alles bestens!", "Très bien, merci", "Top kwaliteit", "Perfect, as described", None, None]
    comments_bad = [
        "Paket kam viel zu spät", "Livraison en retard, déçu", "Never arrived on time",
        "Bitte rufen Sie mich an: +49 151 2345 6789", "Contact me at anna.schmidt@web.de for the refund", "Te laat geleverd",
    ]
    comment = np.where(score >= 4, rng.choice(np.array(comments_good, dtype=object), n), rng.choice(np.array(comments_bad, dtype=object), n))
    review_created = (delivered + pd.to_timedelta(rng.integers(1, 6, n), unit="D")).dt.normalize()
    reviews = pd.DataFrame({
        "review_id": [stable_id("review", i) for i in range(n)],
        "order_id": orders["order_id"],
        "review_score": score,
        "review_comment_message": comment,
        "review_creation_date": review_created,
        "review_answer_timestamp": review_created + pd.to_timedelta(rng.integers(2, 72, n), unit="h"),
    })[has_review]

    return {"orders": orders, "order_items": items, "payments": payments, "reviews": reviews}


# ---------------------------------------------------------------------------
# Step 3 - real-data fallback (Olist)
# ---------------------------------------------------------------------------
OLIST_FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
}
BRL_TO_EUR = 0.17


def olist_available(raw_dir: Path = RAW_DIR) -> bool:
    return all((raw_dir / f).exists() for f in OLIST_FILES.values())


def build_from_olist(rng: np.random.Generator, cfg: GeneratorConfig, raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    """Map the public Olist dataset onto the same 8-table contract.

    Brazilian states are relabelled to EU countries, BRL is converted to EUR and
    all dates are shifted so the latest purchase lands at the end of the window.
    Olist has no names or carriers, so those are synthesised on top.
    """
    o = {k: pd.read_csv(raw_dir / f, encoding="utf-8") for k, f in OLIST_FILES.items()}
    ts_cols = ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
               "order_delivered_customer_date", "order_estimated_delivery_date"]
    orders = o["orders"].copy()
    for c in ts_cols:
        orders[c] = pd.to_datetime(orders[c], errors="coerce")
    shift = (HISTORY_END - timedelta(days=1)) - orders["order_purchase_timestamp"].max()
    for c in ts_cols:
        orders[c] = orders[c] + shift
    orders = orders[orders["order_purchase_timestamp"] >= HISTORY_START].copy()
    orders["order_updated_at"] = orders["order_delivered_customer_date"].fillna(orders["order_approved_at"])

    states = sorted(o["customers"]["customer_state"].unique())
    eu = list(COUNTRY_WEIGHTS.keys())
    state_map = {s: eu[i % len(eu)] for i, s in enumerate(states)}

    geo = build_geolocation(rng)
    synthetic_customers = build_customers(rng, GeneratorConfig(n_customers=len(o["customers"])), geo)
    customers = o["customers"][["customer_id", "customer_unique_id"]].copy()
    customers["customer_country"] = o["customers"]["customer_state"].map(state_map)
    for c in ["customer_first_name", "customer_last_name", "customer_email", "customer_phone",
              "customer_street_address", "customer_zip_code_prefix", "customer_city", "customer_created_at"]:
        customers[c] = synthetic_customers[c].to_numpy()

    seller_cfg = GeneratorConfig(n_sellers=len(o["sellers"]))
    sellers, history = build_seller_history(rng, seller_cfg, geo)
    id_map = dict(zip(sellers["seller_id"], o["sellers"]["seller_id"]))
    sellers["seller_id"] = sellers["seller_id"].map(id_map)
    history["seller_id"] = history["seller_id"].map(id_map)
    # Olist sellers all exist before the window starts; tier reviews still happen quarterly.
    sellers["seller_onboarded_at"] = HISTORY_START - timedelta(days=1)
    first_period = history.groupby("seller_id").cumcount() == 0
    history.loc[first_period, "valid_from"] = HISTORY_START - timedelta(days=1)

    products = o["products"].rename(columns={"product_category_name": "product_category_name"})[
        ["product_id", "product_category_name", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]]

    items = o["order_items"][o["order_items"]["order_id"].isin(orders["order_id"])].copy()
    items["_price"] = (items["price"] * BRL_TO_EUR).round(2)
    items["_freight"] = (items["freight_value"] * BRL_TO_EUR).round(2)
    items["shipping_limit_date"] = pd.to_datetime(items["shipping_limit_date"], errors="coerce") + shift
    first_seller = items.groupby("order_id")["seller_id"].first()
    orders["_seller_id"] = orders["order_id"].map(first_seller)
    country = orders["customer_id"].map(dict(zip(customers["customer_id"], customers["customer_country"]))).fillna("DE")
    orders["carrier_name"] = [weighted_choice(rng, CARRIER_BY_COUNTRY.get(c, CARRIER_BY_COUNTRY["DEFAULT"]), 1)[0] for c in country]

    payments = o["payments"][o["payments"]["order_id"].isin(orders["order_id"])].copy()
    payments["_value"] = (payments["payment_value"] * BRL_TO_EUR).round(2)
    payments["payment_timestamp"] = payments["order_id"].map(dict(zip(orders["order_id"], orders["order_approved_at"])))
    payments = payments.drop(columns=["payment_value"])

    reviews = o["reviews"][o["reviews"]["order_id"].isin(orders["order_id"])].copy()
    for c in ["review_creation_date", "review_answer_timestamp"]:
        reviews[c] = pd.to_datetime(reviews[c], errors="coerce") + shift
    reviews = reviews[["review_id", "order_id", "review_score", "review_comment_message", "review_creation_date", "review_answer_timestamp"]]

    return {
        "orders": orders, "order_items": items[["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "_price", "_freight"]],
        "payments": payments, "reviews": reviews, "customers": customers, "sellers": sellers,
        "seller_history": history, "products": products.assign(_list_price=0.0), "geolocation": geo,
    }


# ---------------------------------------------------------------------------
# Step 4 - build the universe once (cached per process)
# ---------------------------------------------------------------------------
_UNIVERSE_CACHE: dict[tuple, dict[str, pd.DataFrame]] = {}


def build_universe(cfg: GeneratorConfig, raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    """Clean, complete marketplace history. Messiness is added later per extract."""
    key = (cfg.seed, cfg.n_customers, cfg.n_sellers, cfg.n_products, cfg.orders_per_day, olist_available(raw_dir))
    if key in _UNIVERSE_CACHE:
        return _UNIVERSE_CACHE[key]
    rng = np.random.default_rng(cfg.seed)
    if olist_available(raw_dir):
        print("[generator] Olist CSVs found in data/raw - using real data as backbone.")
        universe = build_from_olist(rng, cfg, raw_dir)
    else:
        geo = build_geolocation(rng)
        customers = build_customers(rng, cfg, geo)
        sellers, history = build_seller_history(rng, cfg, geo)
        products = build_products(rng, cfg)
        tx = build_transactions(rng, cfg, customers, sellers, history, products)
        universe = {**tx, "customers": customers, "sellers": sellers, "seller_history": history,
                    "products": products, "geolocation": geo}
    _UNIVERSE_CACHE[key] = universe
    return universe


# ---------------------------------------------------------------------------
# Step 5 - cut one extract (run date window) and make it messy
# ---------------------------------------------------------------------------
def make_extract(run_date: date, lookback_days: int, cfg: GeneratorConfig | None = None,
                 raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    """Return the 8 raw tables exactly as the source system would export them on `run_date`.

    Transaction tables contain orders purchased in [run_date - lookback_days, run_date).
    Master data (customers, sellers, products, geolocation) is a full extract as of run_date.
    """
    cfg = cfg or GeneratorConfig()
    u = build_universe(cfg, raw_dir)
    as_of = datetime.combine(run_date, datetime.min.time())
    window_start = as_of - timedelta(days=lookback_days)
    # A separate RNG per run date keeps every extract reproducible.
    rng = np.random.default_rng(cfg.seed + int(as_of.strftime("%Y%m%d")))

    in_window = (u["orders"]["order_purchase_timestamp"] >= window_start) & (u["orders"]["order_purchase_timestamp"] < as_of)
    orders = u["orders"][in_window].copy()
    ids = set(orders["order_id"])
    items = u["order_items"][u["order_items"]["order_id"].isin(ids)].copy()
    payments = u["payments"][u["payments"]["order_id"].isin(ids)].copy()
    reviews = u["reviews"][u["reviews"]["order_id"].isin(ids)].copy()

    # --- Orders: string formatting + duplicates + impossible timelines --------
    ts_cols = ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
               "order_delivered_customer_date", "order_estimated_delivery_date", "order_updated_at"]
    n = len(orders)
    if n:
        # Impossible timeline 1: delivered to the customer before the carrier picked it up.
        bad = (rng.random(n) < 0.005) & orders["order_delivered_customer_date"].notna().to_numpy()
        orders.loc[bad, "order_delivered_customer_date"] = orders.loc[bad, "order_delivered_carrier_date"] - pd.Timedelta(days=2)
        # Impossible timeline 2: carrier pickup recorded before the purchase.
        bad2 = (rng.random(n) < 0.002) & orders["order_delivered_carrier_date"].notna().to_numpy()
        orders.loc[bad2, "order_delivered_carrier_date"] = orders.loc[bad2, "order_purchase_timestamp"] - pd.Timedelta(days=1)

        # Stale status versions: the same order_id exported earlier as "shipped".
        stale = orders[(rng.random(n) < 0.008) & (orders["order_status"] == "delivered").to_numpy()].copy()
        stale["order_status"] = "shipped"
        stale["order_delivered_customer_date"] = pd.NaT
        stale["order_updated_at"] = stale["order_delivered_carrier_date"]

    out_orders = orders.drop(columns=["_seller_id"], errors="ignore")
    if n:
        out_orders = pd.concat([out_orders, stale.drop(columns=["_seller_id"], errors="ignore")], ignore_index=True)
    for c in ts_cols:
        out_orders[c] = format_ts(pd.to_datetime(out_orders[c]), german_share=0.05, rng=rng)
    if len(out_orders):
        # Broken rows -> should be caught by validation and sent to the quarantine table.
        out_orders.loc[rng.random(len(out_orders)) < 0.0015, "customer_id"] = None
        out_orders.loc[rng.random(len(out_orders)) < 0.001, "order_purchase_timestamp"] = "not-a-date"
        # Exact duplicates (double export from the source system).
        out_orders = pd.concat([out_orders, out_orders.sample(frac=0.012, random_state=int(rng.integers(1e9)))], ignore_index=True)
    out_orders = out_orders[["order_id", "customer_id", "order_status", "carrier_name"] + ts_cols]

    # --- Order items --------------------------------------------------------
    items["price"] = items["_price"].map(format_eur)
    items["freight_value"] = items["_freight"].map(format_eur)
    items["shipping_limit_date"] = format_ts(pd.to_datetime(items["shipping_limit_date"]), 0.05, rng)
    if len(items):
        items.loc[rng.random(len(items)) < 0.002, "price"] = "N/A"
        neg = rng.random(len(items)) < 0.001
        items.loc[neg, "price"] = items.loc[neg, "_price"].map(lambda v: format_eur(-v))
        items = pd.concat([items, items.sample(frac=0.008, random_state=int(rng.integers(1e9)))], ignore_index=True)
    items = items[["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"]]

    # --- Payments -----------------------------------------------------------
    payments["payment_value"] = payments["_value"].map(format_eur)
    payments["payment_timestamp"] = format_ts(pd.to_datetime(payments["payment_timestamp"]), 0.05, rng)
    if len(payments):
        payments.loc[rng.random(len(payments)) < 0.001, "order_id"] = None
        payments = pd.concat([payments, payments.sample(frac=0.005, random_state=int(rng.integers(1e9)))], ignore_index=True)
    payments = payments[["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value", "payment_timestamp"]]

    # --- Reviews ------------------------------------------------------------
    reviews["review_creation_date"] = format_ts(pd.to_datetime(reviews["review_creation_date"]), 0.05, rng)
    reviews["review_answer_timestamp"] = format_ts(pd.to_datetime(reviews["review_answer_timestamp"]), 0.05, rng)
    if len(reviews):
        reviews["review_score"] = reviews["review_score"].astype(object)
        reviews.loc[rng.random(len(reviews)) < 0.001, "review_score"] = 7
        reviews = pd.concat([reviews, reviews.sample(frac=0.005, random_state=int(rng.integers(1e9)))], ignore_index=True)

    # --- Master data (full extracts as of run date) --------------------------
    customers = u["customers"].copy()
    sellers = sellers_as_of(u["sellers"], u["seller_history"], as_of)
    products = u["products"].drop(columns=["_list_price"])
    geolocation = u["geolocation"].copy()

    return {
        "orders": out_orders, "order_items": items, "payments": payments, "reviews": reviews,
        "customers": customers, "sellers": sellers, "products": products, "geolocation": geolocation,
    }


def write_extract(tables: dict[str, pd.DataFrame], run_date: date, raw_dir: Path = RAW_DIR) -> Path:
    out_dir = raw_dir / run_date.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a messy EU marketplace extract.")
    parser.add_argument("--run-date", required=True, help="Extract date YYYY-MM-DD (exclusive upper bound).")
    parser.add_argument("--lookback-days", type=int, default=1, help="How many days of orders to include.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    run_date = date.fromisoformat(args.run_date)
    tables = make_extract(run_date, args.lookback_days, GeneratorConfig(seed=args.seed))
    out_dir = write_extract(tables, run_date)
    summary = ", ".join(f"{k}={len(v):,}" for k, v in tables.items())
    print(f"[generator] wrote {out_dir.relative_to(PROJECT_ROOT)} -> {summary}")


if __name__ == "__main__":
    main()
