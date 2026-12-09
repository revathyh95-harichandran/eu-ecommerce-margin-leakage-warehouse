# ADR-003: Dead-letter queue and content-hash merge at ingestion

- **Status:** Accepted
- **Date:** 2026-12-09
- **Author:** Revathy Harichandran

## 1. Context

The marketplace export contains exact duplicates, rows without a customer, prices like `"N/A"` and review
scores of 7. Dropping them silently hides problems; loading them breaks downstream models. Re-running a day
must also never double the data.

## 2. Everyday analogy

A bouncer at a club door with a notebook. Guests who fit the dress code (the Pydantic contract) get in. Everyone
else is turned away, and the bouncer writes down who and why (the dead-letter queue). A guest who comes back
twice still only counts once (idempotency).

## 3. Decision

- Every row is validated against a Pydantic model per table (`ingestion/schemas.py`). Models only *check*;
  RAW keeps the original strings. Casting happens in dbt where it is version-controlled and tested.
- Exact duplicates in one extract and contract failures go to `raw.quarantine_events` with the reason and the
  raw payload.
- Valid rows are merged on `_record_hash` (SHA-256 of the row content). A re-run produces the same hashes, so
  nothing is appended. A *changed* version of an order has a new hash, is kept, and dbt picks the latest one.

## 4. Trade-offs

Merging on a content hash keeps every distinct version in RAW, so RAW grows with status changes. That is
intended: Silver deduplicates, and RAW stays an audit trail.

## 5. Cost & GDPR impact

The quarantine payload can contain PII, so it never leaves RAW; Silver only exposes the reason and counts.

## 6. Consequences

`ingestion/tests/test_pipeline_idempotency.py` loads the same run date twice and asserts identical row counts.
`rpt_data_quality_summary` shows DLQ counts next to the timeline circuit-breaker counts.
