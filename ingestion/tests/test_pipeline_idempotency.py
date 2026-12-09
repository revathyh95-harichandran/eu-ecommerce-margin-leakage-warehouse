"""Double-Run Test: loading the same run date twice must not create duplicates,
and broken rows must land in the quarantine table (DLQ)."""

from datetime import date

import duckdb
import pytest

from ingestion.generate_eu_ecommerce_data import make_extract, write_extract
from ingestion.pipeline import run, validate_table


@pytest.fixture()
def loaded_db(small_cfg, tmp_path, monkeypatch):
    raw_dir = tmp_path / "raw"
    run_date = date(2025, 10, 1)
    write_extract(make_extract(run_date, 30, small_cfg, raw_dir=raw_dir), run_date, raw_dir=raw_dir)
    db_path = tmp_path / "test_warehouse.duckdb"
    monkeypatch.setattr("ingestion.pipeline.HEALTH_FILE", tmp_path / "health.json")
    kwargs = dict(raw_dir=raw_dir, db_path=db_path, pipelines_dir=tmp_path / "dlt_state")
    return run_date, db_path, kwargs


def counts(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return {
            t: con.execute(f"select count(*) from raw.{t}").fetchone()[0]  # nosec B608 - fixed table names
            for t in ["orders", "order_items", "payments", "customers", "sellers", "quarantine_events"]
        }
    finally:
        con.close()


def test_double_run_creates_no_duplicates(loaded_db):
    run_date, db_path, kwargs = loaded_db
    first = run(run_date, **kwargs)
    after_first = counts(db_path)
    run(run_date, **kwargs)
    after_second = counts(db_path)
    assert after_first == after_second
    assert first["rows_quarantined"] > 0


def test_quarantine_captures_duplicates_and_contract_breaks(small_cfg, tmp_path):
    tables = make_extract(date(2026, 1, 1), 92, small_cfg, raw_dir=tmp_path)
    df = tables["orders"].astype(object).where(tables["orders"].notna(), None)
    valid, quarantine = validate_table("orders", df.astype(str).where(df.notna(), None), date(2026, 1, 1))
    reasons = {q["error_reason"].split(":")[0] for q in quarantine}
    assert "duplicate_record" in reasons
    assert len(valid) + len(quarantine) == len(df)
