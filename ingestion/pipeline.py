"""
dlt ingestion: data/raw/<run-date>/*.csv  ->  RAW schema in DuckDB (or Snowflake).

Flow for every table
--------------------
1. Read the CSV as text (Bronze keeps the source strings untouched).
2. Exact duplicate rows      -> raw.quarantine_events (reason: duplicate_record)
3. Pydantic contract fails   -> raw.quarantine_events (reason: the validation error)
4. Valid rows get a content hash (_record_hash) and are MERGED on that hash.

Why merge on a content hash?
    Idempotency = pressing the lift button twice: the lift still comes once.
    Re-running the same --run-date produces the same hashes, so dlt replaces
    rows instead of appending duplicates. A *changed* version of an order (new
    status) has a new hash and is kept, so dbt can pick the latest version.

Usage
-----
    python ingestion/pipeline.py --run-date 2026-07-01                 # DuckDB (default)
    python ingestion/pipeline.py --run-date 2026-07-01 --destination snowflake
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import dlt
import pandas as pd
from pydantic import ValidationError

try:  # works both as "python ingestion/pipeline.py" and "import ingestion.pipeline"
    from ingestion.schemas import CONTRACTS
except ImportError:  # pragma: no cover
    from schemas import CONTRACTS  # type: ignore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DB = PROJECT_ROOT / "data" / "warehouse.duckdb"
HEALTH_FILE = PROJECT_ROOT / "logs" / "pipeline_health.json"
TABLES = list(CONTRACTS.keys())


# ---------------------------------------------------------------------------
# Step 1 - helpers
# ---------------------------------------------------------------------------
def row_hash(record: dict[str, Any]) -> str:
    """SHA-256 of the row content (keys sorted) - the merge key for idempotency."""
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_raw_csv(path: Path) -> pd.DataFrame:
    """Read every column as text; empty cells become None."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
    return df.replace({"": None})


def first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    location = ".".join(str(part) for part in err.get("loc", ())) or "row"
    return f"{location}: {err.get('msg', 'invalid')}"


# ---------------------------------------------------------------------------
# Step 2 - validation: split one table into valid rows and quarantine events
# ---------------------------------------------------------------------------
def validate_table(table: str, df: pd.DataFrame, run_date: date) -> tuple[list[dict], list[dict]]:
    contract = CONTRACTS[table]
    loaded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    valid: list[dict] = []
    quarantine: list[dict] = []
    seen_hashes: set[str] = set()

    for record in df.to_dict(orient="records"):
        record = {k: (None if pd.isna(v) else v) for k, v in record.items()}
        content_hash = row_hash(record)

        # 2a. Exact duplicate inside the same extract -> DLQ, keep the first copy.
        if content_hash in seen_hashes:
            quarantine.append(quarantine_event(table, record, "duplicate_record", run_date, loaded_at))
            continue
        seen_hashes.add(content_hash)

        # 2b. Contract check.
        try:
            contract.model_validate(record)
        except ValidationError as exc:
            quarantine.append(quarantine_event(table, record, first_error(exc), run_date, loaded_at))
            continue

        record["_record_hash"] = content_hash
        record["_run_date"] = run_date.isoformat()
        record["_ingested_at"] = loaded_at
        valid.append(record)
    return valid, quarantine


def quarantine_event(table: str, record: dict, reason: str, run_date: date, loaded_at: str) -> dict:
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False, default=str)
    return {
        # Same table + payload + reason -> same id, so re-runs do not duplicate DLQ rows either.
        "event_id": hashlib.sha256(f"{table}|{reason}|{payload}".encode("utf-8")).hexdigest(),
        "source_table": table,
        "error_reason": reason,
        "raw_payload": payload,
        "_run_date": run_date.isoformat(),
        "_quarantined_at": loaded_at,
    }


# ---------------------------------------------------------------------------
# Step 3 - dlt resources
# ---------------------------------------------------------------------------
def text_columns(rows: list[dict]) -> dict[str, dict]:
    """Pin every column to text so dlt never guesses types in Bronze."""
    names: set[str] = set()
    for r in rows[:50]:
        names.update(r.keys())
    return {name: {"data_type": "text", "nullable": True} for name in names}


def make_resource(table: str, rows: list[dict]):
    @dlt.resource(name=table, write_disposition="merge", primary_key="_record_hash", columns=text_columns(rows))
    def _resource() -> Iterator[dict]:
        yield from rows

    return _resource


def make_quarantine_resource(rows: list[dict]):
    @dlt.resource(name="quarantine_events", write_disposition="merge", primary_key="event_id",
                  columns=text_columns(rows) if rows else None)
    def _resource() -> Iterator[dict]:
        yield from rows

    return _resource


def build_pipeline(destination: str, db_path: Path, pipelines_dir: Path):
    if destination == "duckdb":
        dest = dlt.destinations.duckdb(str(db_path))
    elif destination == "snowflake":
        # Credentials come from env vars / .dlt/secrets.toml, never from code.
        dest = dlt.destinations.snowflake()
    else:
        raise ValueError(f"unsupported destination '{destination}'")
    return dlt.pipeline(
        pipeline_name="eu_marketplace_raw",
        destination=dest,
        dataset_name=os.getenv("RAW_DATASET", "raw"),
        pipelines_dir=str(pipelines_dir),
    )


# ---------------------------------------------------------------------------
# Step 4 - orchestration of one run
# ---------------------------------------------------------------------------
def run(run_date: date, destination: str = "duckdb", raw_dir: Path = RAW_DIR,
        db_path: Path = DEFAULT_DB, pipelines_dir: Path | None = None) -> dict[str, Any]:
    extract_dir = raw_dir / run_date.isoformat()
    if not extract_dir.exists():
        raise FileNotFoundError(f"no extract for {run_date} in {extract_dir}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    pipelines_dir = pipelines_dir or (PROJECT_ROOT / ".dlt_state")

    resources, all_quarantine, stats = [], [], {}
    for table in TABLES:
        csv_path = extract_dir / f"{table}.csv"
        if not csv_path.exists():
            continue
        df = read_raw_csv(csv_path)
        valid, quarantine = validate_table(table, df, run_date)
        stats[table] = {"read": len(df), "loaded": len(valid), "quarantined": len(quarantine)}
        all_quarantine.extend(quarantine)
        if valid:
            resources.append(make_resource(table, valid))
    if all_quarantine:
        resources.append(make_quarantine_resource(all_quarantine))

    pipeline = build_pipeline(destination, db_path, pipelines_dir)
    pipeline.run(resources)

    summary = {
        "run_date": run_date.isoformat(),
        "destination": destination,
        "tables": stats,
        "rows_loaded": sum(s["loaded"] for s in stats.values()),
        "rows_quarantined": sum(s["quarantined"] for s in stats.values()),
    }
    write_health(summary)
    return summary


def write_health(summary: dict[str, Any]) -> None:
    """Small JSON 'flight recorder' the DAG and the morning check can read."""
    HEALTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    health = {}
    if HEALTH_FILE.exists():
        health = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
    health["ingestion"] = {**summary, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    HEALTH_FILE.write_text(json.dumps(health, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load one raw extract into the RAW layer.")
    parser.add_argument("--run-date", required=True, help="YYYY-MM-DD of the extract folder in data/raw/")
    parser.add_argument("--destination", default=os.getenv("DESTINATION", "duckdb"), choices=["duckdb", "snowflake"])
    args = parser.parse_args()
    summary = run(date.fromisoformat(args.run_date), args.destination)
    print(f"[ingestion] {summary['run_date']}: loaded {summary['rows_loaded']:,} rows, "
          f"quarantined {summary['rows_quarantined']:,}")


if __name__ == "__main__":
    main()
