"""
Local end-to-end runner (no Airflow needed).

Backfill = replaying history in the order it happened. For each quarterly run
date it: generates the extract -> loads RAW with dlt -> runs the dbt snapshot,
so the seller SCD Type 2 history is captured exactly as it evolved. After the
last run date it builds and tests every dbt model (the circuit breaker).

    python orchestration/run_pipeline.py                 # full quarterly backfill + dbt build
    python orchestration/run_pipeline.py --run-date 2026-07-01 --lookback-days 1   # one daily run
    python orchestration/run_pipeline.py --skip-dbt      # ingestion only
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess  # nosec B404 - runs the local dbt CLI with fixed arguments
import sys
from datetime import date, datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ingestion.generate_eu_ecommerce_data import make_extract, write_extract  # noqa: E402
from ingestion.pipeline import run as run_ingestion  # noqa: E402

DBT_DIR = PROJECT_ROOT / "dbt_project"
HEALTH_FILE = PROJECT_ROOT / "logs" / "pipeline_health.json"
BI_EXPORT_DIR = PROJECT_ROOT / "data" / "bi"

# Quarterly backfill: the first date loads the seller baseline (no orders yet),
# then each date loads the previous quarter's orders and the new seller tiers.
BACKFILL_RUN_DATES = [
    (date(2025, 7, 1), 92),
    (date(2025, 10, 1), 92),
    (date(2026, 1, 1), 92),
    (date(2026, 4, 1), 90),
    (date(2026, 7, 1), 91),
]


def dbt(*args: str) -> None:
    """Run a dbt command inside dbt_project/ and stop the pipeline if it fails."""
    exe = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    cmd = [str(exe) if exe.exists() else "dbt", *args, "--profiles-dir", str(DBT_DIR)]
    print(f"[runner] dbt {' '.join(args)}")
    subprocess.run(cmd, cwd=DBT_DIR, check=True)  # nosec B603 - fixed command, no shell


def run_one(run_date: date, lookback_days: int, destination: str, with_snapshot: bool) -> dict:
    tables = make_extract(run_date, lookback_days)
    write_extract(tables, run_date)
    summary = run_ingestion(run_date, destination)
    print(f"[runner] {run_date}: loaded {summary['rows_loaded']:,} rows, quarantined {summary['rows_quarantined']:,}")
    if with_snapshot:
        dbt("snapshot", "--target", target_for(destination))
    return summary


def target_for(destination: str) -> str:
    return "prod" if destination == "snowflake" else "dev"


def record_dbt_status(status: str) -> None:
    health = json.loads(HEALTH_FILE.read_text(encoding="utf-8")) if HEALTH_FILE.exists() else {}
    health["dbt_build"] = {"status": status, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    HEALTH_FILE.write_text(json.dumps(health, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-date", help="Single run date YYYY-MM-DD (default: full quarterly backfill)")
    parser.add_argument("--lookback-days", type=int, default=1)
    parser.add_argument("--destination", default=os.getenv("DESTINATION", "duckdb"), choices=["duckdb", "snowflake"])
    parser.add_argument("--skip-dbt", action="store_true")
    args = parser.parse_args()

    run_dates = [(date.fromisoformat(args.run_date), args.lookback_days)] if args.run_date else BACKFILL_RUN_DATES
    with_dbt = not args.skip_dbt
    if with_dbt:
        dbt("seed", "--target", target_for(args.destination))

    for run_date, lookback in run_dates:
        run_one(run_date, lookback, args.destination, with_snapshot=with_dbt)

    if with_dbt:
        try:
            # dbt build = run + test in DAG order. A failing "error" test stops
            # everything downstream: the circuit breaker in action.
            dbt("build", "--target", target_for(args.destination), "--exclude", "resource_type:snapshot")
            record_dbt_status("success")
        except subprocess.CalledProcessError:
            record_dbt_status("failed")
            raise

        # Only reached when every test passed: refresh the Parquet extract that
        # the local Power BI model reads (Snowflake is read directly instead).
        if args.destination == "duckdb":
            export_gold_for_bi()


def export_gold_for_bi() -> None:
    """Write the tested Gold tables to data/bi/*.parquet for Power BI Desktop."""
    BI_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    dbt("run-operation", "export_gold_for_bi", "--args", "{export_dir: ../data/bi}")


if __name__ == "__main__":
    main()
