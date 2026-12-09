# Data dictionary

Layers: **RAW** (Bronze, loaded by dlt, all text) → **STAGING** (Silver, dbt views/tables) → **PROD** (Gold, star schema + reports).
All money is EUR. All business timestamps are **Europe/Berlin** local time unless the column ends in `_utc`.

## RAW (Bronze) – `raw.*`

Every table keeps the source strings untouched and adds `_record_hash` (SHA-256 of the row, merge key),
`_run_date` (extract date) and `_ingested_at` (UTC load time). dlt adds `_dlt_load_id` and `_dlt_id`.

| Table | Grain | Notable source quirks |
|---|---|---|
| `orders` | one row per order *version* | stale "shipped" versions, ISO + German timestamps, impossible timelines |
| `order_items` | one row per order item | `price` / `freight_value` as `"1.250,50 €"` |
| `payments` | one row per payment step | refunds are negative (`"-45,90 €"`), `payment_type = 'refund'` |
| `reviews` | one row per review | free-text comments can contain phone numbers or e-mails |
| `customers` | one row per customer | raw PII: first/last name, e-mail, phone, street address |
| `sellers` | one row per seller *state* | tier and commission (`"14,00 %"`) change at quarterly reviews |
| `products` | one row per product | weights and dimensions as text |
| `geolocation` | several rows per postcode | coordinates with decimal comma (`"52,520008"`) |
| `quarantine_events` | one row per rejected row | `source_table`, `error_reason`, `raw_payload` (JSON), `_run_date` |

## STAGING (Silver) – `staging.*`

| Model | Grain | What happens |
|---|---|---|
| `stg_orders` | order | `QUALIFY ROW_NUMBER()` keeps the latest version; UTC → Berlin; `estimated_delivery_date` kept as a calendar date |
| `stg_order_items` | order item | EUR text → `decimal(14,2)` |
| `stg_payments` | order × payment step | EUR text → decimal, `is_refund`, `is_voucher` flags |
| `stg_reviews` | review | comment text **dropped**, only `has_comment` kept |
| `stg_customers` | customer | names + street dropped; e-mail, phone, person ID → salted SHA-256 |
| `stg_sellers` | seller (current) | commission `"14,00 %"` → `0.14`; e-mail/phone hashed |
| `stg_products` | product | numeric dimensions |
| `stg_geolocation` | postcode × country | averaged coordinates |
| `stg_quarantine_events` | rejected row | reason only, payload not exposed |
| `snap_sellers` (snapshot) | seller version | SCD Type 2 via `dbt snapshot`, strategy `timestamp` on `seller_updated_at` |
| `int_orders_timeline_checked` | order | timeline flags + `timeline_status` (circuit breaker input) |
| `int_order_payments` | order | cash charged, vouchers, refunds, provider fees |
| `int_order_items_enriched` | order item | valid orders only; SCD2 seller version; allocated carrier/fee/refund cost |

## PROD (Gold) – `prod.*`

### `fct_order_unit_economics`

**Grain:** one row per order item (`order_id`, `order_item_id`). Materialised incrementally (`delete+insert`, 60-day lookback).

| Column | Type | Description |
|---|---|---|
| `order_item_sk` | string | PK, md5(order_id \| order_item_id) |
| `order_id`, `order_item_id` | string, int | business key |
| `customer_id` | string | FK → `dim_customers` |
| `product_id` | string | FK → `dim_products` |
| `seller_id` | string | natural seller key |
| `seller_sk` | string | FK → `dim_sellers`, the version valid at `purchased_at` |
| `carrier_name` | string | FK → `dim_carriers` |
| `purchase_date` | date | FK → `dim_date` (Berlin) |
| `purchased_at`, `shipped_at`, `delivered_customer_at` | timestamp | Berlin local time |
| `estimated_delivery_date` | date | date promised to the customer |
| `order_status` | string | delivered, refunded, canceled, unavailable, shipped |
| `customer_country`, `seller_country` | string | ISO-2 |
| `is_cross_border` | bool | seller and customer in different countries |
| `is_cancelled` | bool | canceled or unavailable |
| `fulfillment_tier_at_order` | string | Gold / Silver / Bronze on the purchase date |
| `commission_rate_at_order` | decimal | commission rate on the purchase date |
| `delivery_delay_days` | int | days after the promised date (0 if on time) |
| `is_sla_breach` | bool | `delivered_date > estimated_delivery_date` |
| `is_seller_late_dispatch` | bool | `shipped_at > shipping_limit_at` |
| `breach_cause` | string | `on_time`, `seller_late_dispatch`, `carrier_transit_delay` |
| `review_score` | double | average review score of the order |
| `gross_sales_eur` | decimal | price + shipping fee charged |
| `gmv_eur` | decimal | merchandise price |
| `shipping_fee_eur` | decimal | shipping fee charged to the customer |
| `cancelled_sales_eur` | decimal | gross sales of cancelled orders |
| `commission_eur` | decimal | price × commission rate at order |
| `seller_payout_eur` | decimal | price − commission |
| `carrier_cost_eur` | decimal | allocated last-mile cost (rate card: base + per kg + cross-border surcharge) |
| `payment_fee_eur` | decimal | allocated payment provider fee |
| `refund_eur` | decimal | allocated refunds and goodwill vouchers (fulfilled orders) |
| `sla_refund_eur` | decimal | part of `refund_eur` on late deliveries |
| `net_contribution_eur` | decimal | commission + shipping fee − carrier − fees − refunds |

**Identity (tested):** `gross − cancelled − payout − carrier − fees − refunds = net_contribution`.

### Dimensions

| Model | Key | Columns |
|---|---|---|
| `dim_sellers` | `seller_sk` (one per version) | `seller_id`, `seller_name`, `seller_city`, `seller_country`, `seller_email_hash`, `fulfillment_tier`, `commission_rate`, `valid_from`, `valid_to` (9999-12-31 if current), `recorded_at`, `is_current`, `version_number` |
| `dim_customers` | `customer_id` | `customer_person_key` (hash), `customer_email_hash`, `has_valid_email`, `customer_zip_code_prefix`, `customer_city`, `customer_country`, `customer_created_date` |
| `dim_products` | `product_id` | `product_category_name`, weight and size, `parcel_size_band` |
| `dim_carriers` | `carrier_name` | `base_cost_eur`, `per_kg_eur`, `cross_border_surcharge_eur`, `contracted_sla_days` |
| `dim_date` | `date_day` | year, quarter, month, `month_start_date`, `iso_week_number`, `is_weekend`, `is_peak_season` (Nov–Dec) |

### Reporting marts

| Model | Grain | Purpose |
|---|---|---|
| `rpt_margin_waterfall_monthly` | month | waterfall components, `net_contribution_margin_pct`, `last_mile_sla_breach_rate` |
| `rpt_carrier_sla_scorecard` | carrier | breach rate split by cause, refund cost per order |
| `rpt_seller_tier_performance` | tier at order | late dispatch, margin, commission misstatement if today's tier were used |
| `rpt_ops_finance_reconciliation` | month | bridge from Ops GMV to Finance net cash, `unexplained_eur` |
| `rpt_data_quality_summary` | gate × table × issue | DLQ and timeline circuit-breaker counts |

## Seeds

| Seed | Content |
|---|---|
| `carrier_rate_card` | contracted cost per parcel and SLA days per carrier |
| `payment_fee_rates` | percentage + fixed fee per payment method |
