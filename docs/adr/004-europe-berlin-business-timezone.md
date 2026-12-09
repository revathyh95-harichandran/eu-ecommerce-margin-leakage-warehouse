# ADR-004: Europe/Berlin as the business timezone

- **Status:** Accepted
- **Date:** 2026-12-09
- **Author:** Revathy Harichandran

## 1. Context

Source timestamps are UTC. Operations built monthly reports on UTC dates, Finance on Berlin dates. An order
placed at 23:30 UTC on 31 October is a November order in Berlin. Month-end numbers never matched.

## 2. Everyday analogy

Two clocks in the same office set to different time zones. Both are "right", but the team must agree which one
closes the books.

## 3. Decision

All business timestamps are converted to Europe/Berlin in staging (`to_business_tz` macro, DuckDB and
Snowflake versions). Columns that stay in UTC end in `_utc`. The delivery promise
(`estimated_delivery_date`) is treated as a **calendar date**, because that is what the customer was shown.

## 4. Consequences

`rpt_ops_finance_reconciliation` quantifies the UTC vs. Berlin cut-off per month. Over a full year it nets to
almost zero, but it moves money between months, which is exactly what confused month-end.
