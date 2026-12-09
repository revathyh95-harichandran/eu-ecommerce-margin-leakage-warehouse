# ADR-002: SCD Type 2 snapshots for seller tiers and commissions

- **Status:** Accepted
- **Date:** 2026-12-09
- **Author:** Revathy Harichandran

## 1. Context

Sellers are reviewed every quarter and moved between Gold, Silver and Bronze. The tier sets the commission rate
(12 % / 14 % / 16 %). The source seller table is overwritten, so a report on last year's orders used today's tier:
commission revenue was misstated and late-dispatch rates were attributed to the wrong tier.

## 2. Everyday analogy

A passport stamp book. Each tier change adds a new stamp with a date; old stamps are never erased. To price an
old order, I look up the stamp that was valid on the order date.

## 3. Options

| Option | Pros | Cons |
|---|---|---|
| SCD1 (overwrite) | simple | history lost, the problem itself |
| Tier history table from the source | exact | source system does not provide one |
| **dbt snapshot, strategy `timestamp` on `seller_updated_at`** | standard, testable, warehouse-agnostic | only sees states that exist when it runs |

## 4. Decision

`snapshots/snap_sellers.sql` runs after every ingestion run. `dim_sellers` exposes one row per version with
`valid_from` / `valid_to`, and the fact joins on `purchased_at >= valid_from and purchased_at < valid_to`.

The first version of each seller is made **open-ended to the past** (`valid_from = 1900-01-01`). A seller who
joined between two snapshot runs and changed tier before the next run would otherwise have early orders with no
matching version. The original snapshot timestamp is kept as `recorded_at`.

## 5. Trade-offs

Snapshots must run in date order (`max_active_runs = 1` in Airflow; the backfill replays quarters in sequence).
A missed run merges two changes into one. Tests guard the result: no overlapping versions, and every fact row
must resolve a `seller_sk`.

## 6. Cost & GDPR impact

A few hundred rows per quarter, so storage cost is negligible. Seller contact details are hashed before Gold.

## 7. Consequences

`rpt_seller_tier_performance` reports the commission misstatement that the old approach would have produced
(€14.5k across tiers over 12 months).
