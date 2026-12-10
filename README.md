# EU E-Commerce Margin Leakage Warehouse

[![CI](https://github.com/revathyh95-harichandran/eu-ecommerce-margin-leakage-warehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/revathyh95-harichandran/eu-ecommerce-margin-leakage-warehouse/actions/workflows/ci.yml)
![dbt](https://img.shields.io/badge/dbt-SCD2%20%2B%20tests-FF694B) ![DuckDB](https://img.shields.io/badge/DuckDB-local%20%E2%82%AC0-FFF000) ![Snowflake](https://img.shields.io/badge/Snowflake-cloud--ready-29B5E8) ![Power BI](https://img.shields.io/badge/Power%20BI-RLS-F2C811)

**An EU marketplace sold €4.1M in a year but kept only 0.4 % of it. I built a warehouse that
shows where the margin leaks. Refunds on late parcels alone cost €124k.**

| Power BI: where does the margin leak? | Ops vs. Finance: a €165k gap, bridged line by line |
|---|---|
| ![Power BI margin overview](docs/images/powerbi_margin_overview.png) | ![Ops vs Finance bridge](docs/images/06_ops_finance_bridge.png) |

| | Before (Ops dashboard + Finance spreadsheet) | After (this warehouse) |
|---|---|---|
| Net contribution margin | Unknown, "around 5 %" | **0.4 %** measured; **5.1 %** before refunds |
| Biggest controllable leak | Not visible | **€124k** in refunds on late deliveries |
| Worst carrier | Gut feeling | CityHop: **29.5 %** late vs. 14.8 % for NordParcel |
| Ops vs. Finance gap | €165k, nobody can explain it | Bridged, **€8.9k** left (rows held in quarantine) |
| Seller tier history | Overwritten every quarter | SCD Type 2: tier and commission **as of the order date** |

12 months of synthetic data (Jul 2025 – Jun 2026): 48,562 orders, 8 EU markets. Full story: [docs/before_after_impact.md](docs/before_after_impact.md).

**Stack:** Python (dlt, Pydantic) · DuckDB · dbt (snapshots, 107 nodes incl. tests) · Power BI (TMDL, DAX, RLS) ·
Airflow DAG · Terraform for Snowflake eu-central-1 · GitHub Actions (pytest, sqlfluff, bandit)

Built by **Revathy Harichandran** · [LinkedIn](https://www.linkedin.com/in/revathy-harichandran) · [GitHub](https://github.com/revathyh95-harichandran)

---

## The business problem

1. **Last-mile SLA breaches.** When a parcel arrives after the promised date (`delivered_date > estimated_delivery_date`),
   customer service hands out goodwill vouchers and refunds. Nobody tracked how much that costs.
2. **Seller fulfilment delays without tier history.** Sellers are reviewed every quarter (Gold / Silver / Bronze),
   and the tier sets their commission. The seller table was overwritten each quarter, so last year's orders were
   analysed with *today's* tier. That misstated commission revenue and hid which tier really ships late.
3. **Operations and Finance disagree.** Ops reports GMV from a dashboard that joins raw orders to raw items
   (duplicates included, UTC months). Finance reports cash net of refunds by Berlin month. The two never matched.

## Architecture

```mermaid
flowchart LR
    subgraph SRC["Source (synthetic or Olist CSVs)"]
        GEN["generate_eu_ecommerce_data.py<br/>8 messy tables, EUR text,<br/>PII, duplicates, broken timelines"]
    end

    subgraph BRONZE["RAW · Bronze"]
        DLT["dlt + Pydantic contracts<br/>merge on content hash"]
        DLQ[("raw.quarantine_events<br/>dead-letter queue")]
        RAW[("raw.* tables<br/>text columns")]
    end

    subgraph SILVER["STAGING · Silver (dbt)"]
        STG["stg_* views<br/>parse EUR, Europe/Berlin time,<br/>QUALIFY dedup, SHA-256 PII"]
        SNAP[("snap_sellers<br/>SCD Type 2 snapshot")]
        INT["int_* models<br/>timeline circuit breaker,<br/>cost allocation"]
    end

    subgraph GOLD["PROD · Gold (dbt)"]
        FCT[("fct_order_unit_economics")]
        DIM[("dim_sellers · dim_customers<br/>dim_products · dim_carriers · dim_date")]
        RPT[("rpt_* marts<br/>waterfall · carrier SLA ·<br/>tier · Ops↔Finance bridge")]
    end

    subgraph SERVE["Consumption"]
        PBI["Power BI .pbip / TMDL<br/>Import mode + RLS"]
        DECK["Executive briefing .pptx<br/>+ rendered charts"]
    end

    GEN --> DLT
    DLT -->|valid rows| RAW
    DLT -->|broken / duplicate rows| DLQ
    RAW --> STG --> INT
    RAW --> SNAP --> DIM
    INT --> FCT
    STG --> DIM
    FCT --> RPT
    DLQ --> RPT
    FCT --> PBI
    DIM --> PBI
    RPT --> DECK

    AF{{"Airflow DAG<br/>dbt build = circuit breaker"}} -.orchestrates.-> DLT
    AF -.-> STG
    AF -.->|refresh only if tests pass| PBI
```

| Layer | Local (€0) | Cloud-ready |
|---|---|---|
| Warehouse | DuckDB file `data/warehouse.duckdb` | Snowflake on AWS **eu-central-1 (Frankfurt)**, XSMALL, auto-suspend 60 s |
| Ingestion | dlt → DuckDB | dlt → Snowflake `RAW` |
| Transform | dbt `--target dev` | dbt `--target prod` (`STAGING`, `PROD` databases) |
| Orchestration | `orchestration/run_pipeline.py`, or the Airflow DAG in Docker | Airflow DAG |
| Infra as code | — | Terraform (databases, warehouses, RBAC, resource monitor) + masking SQL |
| BI | Power BI Desktop on a Parquet export of Gold (`data/bi/`) | Power BI `.pbip` / TMDL on Snowflake, Import mode, RLS |
| CI | GitHub Actions on DuckDB | — |

## Star schema

Grain of the fact: **one row per order item**, like one line on a café receipt. Order-level costs (carrier,
payment fees, refunds) are allocated to items by their share of the order value, so every total ties back.

```mermaid
erDiagram
    FCT_ORDER_UNIT_ECONOMICS }o--|| DIM_SELLERS : "seller_sk (version valid at purchase)"
    FCT_ORDER_UNIT_ECONOMICS }o--|| DIM_CUSTOMERS : customer_id
    FCT_ORDER_UNIT_ECONOMICS }o--|| DIM_PRODUCTS : product_id
    FCT_ORDER_UNIT_ECONOMICS }o--|| DIM_CARRIERS : carrier_name
    FCT_ORDER_UNIT_ECONOMICS }o--|| DIM_DATE : purchase_date

    FCT_ORDER_UNIT_ECONOMICS {
        string order_item_sk PK
        string order_id
        string seller_sk FK
        date purchase_date FK
        string fulfillment_tier_at_order
        decimal commission_rate_at_order
        bool is_sla_breach
        string breach_cause
        decimal gross_sales_eur
        decimal commission_eur
        decimal carrier_cost_eur
        decimal payment_fee_eur
        decimal refund_eur
        decimal sla_refund_eur
        decimal net_contribution_eur
    }
    DIM_SELLERS {
        string seller_sk PK
        string seller_id
        string fulfillment_tier
        decimal commission_rate
        timestamp valid_from
        timestamp valid_to
        bool is_current
    }
    DIM_CUSTOMERS {
        string customer_id PK
        string customer_person_key "SHA-256"
        string customer_email_hash "SHA-256"
        string customer_country
    }
    DIM_PRODUCTS {
        string product_id PK
        string product_category_name
        string parcel_size_band
    }
    DIM_CARRIERS {
        string carrier_name PK
        decimal base_cost_eur
        int contracted_sla_days
    }
    DIM_DATE {
        date date_day PK
        int iso_week_number
        bool is_peak_season
    }
```

Full column definitions: [docs/data_dictionary.md](docs/data_dictionary.md).

## What makes the pipeline trustworthy

| Problem in the source | Defence | Where |
|---|---|---|
| Exact duplicate rows | Routed to `raw.quarantine_events` (reason `duplicate_record`) | `ingestion/pipeline.py` |
| Broken rows (no customer, `"N/A"` price, review score 7) | Pydantic contract → dead-letter queue with the reason | `ingestion/schemas.py` |
| Re-running a day | Merge on a SHA-256 content hash: the double-run test proves zero new rows | `ingestion/tests/test_pipeline_idempotency.py` |
| Same order exported twice with different status | `QUALIFY ROW_NUMBER()` keeps the latest version | `stg_orders.sql` |
| `"1.250,50 €"`, `"31.12.2025 18:30:00"` | Cross-warehouse parsing macros (DuckDB + Snowflake) | `macros/parsing.sql` |
| Delivered before it was shipped | Multi-stage timeline check; the build **fails** if more than 2 % of orders are broken | `int_orders_timeline_checked.sql`, `tests/singular/` |
| Raw names, e-mails, phones | Salted SHA-256 or dropped; a test fails if an `@` reaches Gold | `macros/hash_pii.sql` |
| Tier overwritten each quarter | dbt snapshot (SCD2) + point-in-time join | `snapshots/snap_sellers.sql` |
| Join fan-out | Row-count test: fact rows = valid order items | `assert_fact_has_no_join_fanout.sql` |
| Waterfall that doesn't add up | Test rebuilds net contribution from its parts | `assert_waterfall_ties_out.sql` |

**Test suite:** 107 dbt nodes (models, seeds and data tests) plus 26 pytest tests, sqlfluff and bandit, all passing.

## Quick start (Windows PowerShell or bash, Python 3.11)

```bash
python -m venv .venv
.venv/Scripts/activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp dbt_project/profiles.yml.example dbt_project/profiles.yml

# Full quarterly backfill: generate -> dlt load -> dbt snapshot (x5), then dbt build + tests
python orchestration/run_pipeline.py

# Charts + KPI summary + executive deck
python reports/build_charts.py
python reports/build_executive_briefing.py

# Quality gates
pytest -q
sqlfluff lint dbt_project/models dbt_project/tests dbt_project/snapshots
bandit -r ingestion orchestration reports -x ingestion/tests,orchestration/tests
```

**Real data instead of synthetic:** drop the 8 public Olist CSVs (`olist_orders_dataset.csv`, …) into
`data/raw/`. The generator detects them and maps them onto the same contract (BRL → EUR, dates shifted into the
window, EU formatting and messiness applied on top).

**Airflow:** `docker compose -f orchestration/airflow/docker-compose.yml up --build`, then open http://localhost:8080.

**Snowflake:** `cd infra && terraform init && terraform apply`, run `infra/snowflake/rbac_masking.sql`, then set
`DESTINATION=snowflake` and use `dbt --target prod`.

## Repository map

```
ingestion/            generator, Pydantic contracts, dlt pipeline, pytest suite
dbt_project/          staging -> intermediate -> marts, snapshots, seeds, macros, tests
orchestration/        local runner, Airflow DAG + Docker setup
infra/                Terraform (Snowflake eu-central-1) + RBAC/masking SQL
bi/                   Power BI .pbip with TMDL semantic model and DAX measures
reports/              chart builder, executive deck builder, executive_briefing.pptx
docs/                 data dictionary, impact write-up, ADRs, images/
.github/workflows/    CI: lint, security, tests, end-to-end build, terraform validate
```

## Power BI dashboard

Two report pages built on the TMDL semantic model (`bi/`). Locally they read a Parquet export of the
tested Gold tables; in production the same model reads Snowflake. One parameter switches between the two.

![Power BI - Margin Overview](docs/images/powerbi_margin_overview.png)
![Power BI - Delivery & Sellers](docs/images/powerbi_delivery_sellers.png)

## Results at a glance

| | |
|---|---|
| ![Monthly margin](docs/images/02_monthly_margin_trend.png) | ![Carrier scorecard](docs/images/04_carrier_sla_scorecard.png) |
| ![Seller tiers](docs/images/05_seller_tier_performance.png) | ![Ops vs Finance](docs/images/06_ops_finance_bridge.png) |

## Design decisions

- [ADR-001 Power BI Import mode, refreshed only after dbt tests pass](docs/adr/001-powerbi-import-orchestration.md)
- [ADR-002 SCD Type 2 snapshots for seller tiers](docs/adr/002-scd2-seller-tier-snapshots.md)
- [ADR-003 Dead-letter queue and content-hash merge at ingestion](docs/adr/003-dlq-and-content-hash-idempotency.md)
- [ADR-004 Europe/Berlin as the business timezone](docs/adr/004-europe-berlin-business-timezone.md)

## GDPR / DSGVO

- Data stays in the EU (DuckDB locally, Snowflake Frankfurt in the cloud).
- Names and street addresses never leave Silver; e-mails, phones and person IDs are salted SHA-256 hashes.
- Free-text review comments are dropped (customers write phone numbers in them).
- The quarantine payload stays in RAW; only the reason is exposed downstream.
- Snowflake masking policies and Power BI RLS restrict what each role can see.

---

*Synthetic data only. Carrier and seller names are fictional; no real customer data is used.*
