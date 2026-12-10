"""
Airflow DAG: daily EU marketplace margin pipeline.

    generate_extract -> dlt_ingest -> dbt_snapshot -> dbt_build (circuit breaker)
        -> export_bi_extract -> trigger_powerbi_import_refresh -> write_health_telemetry

dbt_build runs models *and* tests in one step. If any error-severity test fails
(e.g. too many impossible delivery timelines), the task fails and the Power BI
refresh never runs - the dashboard keeps yesterday's verified numbers.
Everyday example: a fuse box. One faulty appliance trips the fuse before the
whole flat loses power.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow.decorators import dag, task
from airflow.operators.bash import BashOperator
from airflow.utils.trigger_rule import TriggerRule

PROJECT_DIR = Path(os.getenv("PROJECT_DIR", "/opt/project"))
DBT_DIR = PROJECT_DIR / "dbt_project"
DBT_TARGET = os.getenv("DBT_TARGET", "dev")
DESTINATION = os.getenv("DESTINATION", "duckdb")
HEALTH_FILE = PROJECT_DIR / "logs" / "pipeline_health.json"
DRY_RUN = os.getenv("POWERBI_DRY_RUN", "true").lower() == "true"

default_args = {
    "owner": "data-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}


@dag(
    dag_id="eu_margin_leakage_daily",
    description="Marketplace orders -> RAW -> STAGING -> PROD -> Power BI",
    start_date=datetime(2026, 7, 1),
    schedule="0 4 * * *",  # 04:00 UTC = 05:00/06:00 Berlin, before Finance starts
    catchup=False,
    max_active_runs=1,  # snapshots must run in date order
    default_args=default_args,
    tags=["ecommerce", "margin", "dbt", "dlt"],
)
def eu_margin_leakage_daily():
    # 1. Extract: in production this is the marketplace export; here the generator.
    generate_extract = BashOperator(
        task_id="generate_extract",
        bash_command=(
            f"cd {PROJECT_DIR} && python ingestion/generate_eu_ecommerce_data.py "
            "--run-date {{ ds }} --lookback-days 1"
        ),
    )

    # 2. Load RAW with dlt + Pydantic; broken rows go to raw.quarantine_events.
    dlt_ingest = BashOperator(
        task_id="dlt_ingest",
        bash_command=f"cd {PROJECT_DIR} && python ingestion/pipeline.py --run-date {{{{ ds }}}} --destination {DESTINATION}",
    )

    # 3. Capture seller tier changes (SCD Type 2).
    dbt_snapshot = BashOperator(
        task_id="dbt_snapshot",
        bash_command=f"cd {DBT_DIR} && dbt snapshot --target {DBT_TARGET} --profiles-dir .",
    )

    # 4. Build + test every model. Error-severity tests stop the DAG here.
    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            f"cd {DBT_DIR} && dbt build --target {DBT_TARGET} --profiles-dir . "
            "--exclude resource_type:snapshot"
        ),
    )

    # 5. Local only: write the tested Gold tables to data/bi/*.parquet for
    #    Power BI Desktop. On Snowflake the macro logs "nothing to export".
    export_bi_extract = BashOperator(
        task_id="export_bi_extract",
        bash_command=(
            f"mkdir -p {PROJECT_DIR}/data/bi && cd {DBT_DIR} && "
            f"dbt run-operation export_gold_for_bi --target {DBT_TARGET} --profiles-dir . "
            "--args '{export_dir: ../data/bi}'"
        ),
    )

    @task(trigger_rule=TriggerRule.ALL_DONE)
    def write_health_telemetry(**context) -> dict:
        """Record the outcome of every upstream task, success or failure."""
        dag_run = context["dag_run"]
        states = {ti.task_id: ti.state for ti in dag_run.get_task_instances() if ti.task_id != "write_health_telemetry"}
        health = json.loads(HEALTH_FILE.read_text(encoding="utf-8")) if HEALTH_FILE.exists() else {}
        health["airflow"] = {
            "run_id": dag_run.run_id,
            "logical_date": context["ds"],
            "task_states": states,
            "circuit_breaker_tripped": states.get("dbt_build") == "failed",
            "recorded_at": datetime.utcnow().isoformat(timespec="seconds"),
        }
        HEALTH_FILE.parent.mkdir(parents=True, exist_ok=True)
        HEALTH_FILE.write_text(json.dumps(health, indent=2), encoding="utf-8")
        return health["airflow"]

    @task
    def trigger_powerbi_import_refresh() -> str:
        """Refresh the Power BI Import model only after dbt tests passed.

        Uses the Power BI REST API (POST .../datasets/{id}/refreshes) with a
        service principal. Locally DRY_RUN=true just logs the call (EUR 0).
        """
        workspace = os.getenv("POWERBI_WORKSPACE_ID", "<workspace-id>")
        dataset = os.getenv("POWERBI_DATASET_ID", "<dataset-id>")
        url = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace}/datasets/{dataset}/refreshes"
        if DRY_RUN:
            print(f"[dry-run] would POST {url}")
            return "dry_run"
        import httpx  # imported lazily so the DAG parses without it

        token = os.environ["POWERBI_ACCESS_TOKEN"]
        response = httpx.post(url, headers={"Authorization": f"Bearer {token}"}, json={"notifyOption": "NoNotification"}, timeout=30)
        response.raise_for_status()
        return "triggered"

    telemetry = write_health_telemetry()
    refresh = trigger_powerbi_import_refresh()

    generate_extract >> dlt_ingest >> dbt_snapshot >> dbt_build
    dbt_build >> export_bi_extract >> refresh
    [dbt_build, export_bi_extract, refresh] >> telemetry


eu_margin_leakage_daily()
