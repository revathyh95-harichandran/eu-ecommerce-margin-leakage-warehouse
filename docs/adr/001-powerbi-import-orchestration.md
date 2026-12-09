# ADR-001: Power BI Import mode, refreshed only after dbt tests pass

- **Status:** Accepted
- **Date:** 2026-12-09
- **Author:** Revathy Harichandran

## 1. Context

The margin dashboards read the Gold layer (`PROD`). Power BI can either query Snowflake live on every click
(DirectQuery) or import a compressed copy (Import mode). Finance uses these numbers for month-end, so a
half-loaded or untested number on screen is worse than a number that is a few hours old.

## 2. Everyday analogy

A café menu board. DirectQuery is the waiter running to the kitchen for every question. Import mode is writing
the board each morning, after the chef has tasted every dish. Here, `dbt build` (models + tests) is the chef.

## 3. Options

| Option | Pros | Cons |
|---|---|---|
| A. DirectQuery | always current | wakes the warehouse on every click; can show untested data; DAX limits |
| B. Import on a fixed schedule | fast, cheap | can refresh mid-load or after a failed test |
| **C. Import, triggered by Airflow after `dbt build` succeeds** | fast, cheap, only tested data | as fresh as the last good run |

## 4. Decision

I chose **C**. The DAG runs `generate_extract → dlt_ingest → dbt_snapshot → dbt_build → trigger_powerbi_import_refresh`,
with `write_health_telemetry` recording the outcome either way. If the timeline circuit breaker or any other
error test fails, the refresh never runs.

## 5. Trade-offs

I give up intraday freshness. Margin, refunds and carrier SLAs are reviewed daily and weekly, so that is fine.

## 6. Cost & GDPR impact

- **Cost:** one query burst per day on an XSMALL warehouse with `AUTO_SUSPEND = 60`.
- **GDPR:** the model imports no hashed identifiers at all; Snowflake masking and Power BI RLS add two more layers.

## 7. Consequences

No refresh schedule is configured in the Power BI Service. `logs/pipeline_health.json` shows whether the last
refresh was triggered or blocked.
