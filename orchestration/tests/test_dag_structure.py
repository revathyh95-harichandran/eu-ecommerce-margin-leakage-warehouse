"""Static checks on the Airflow DAG file (runs without Airflow installed)."""

import ast
from pathlib import Path

DAG_FILE = Path(__file__).resolve().parents[1] / "dags" / "eu_margin_leakage_dag.py"


def test_dag_file_parses():
    ast.parse(DAG_FILE.read_text(encoding="utf-8"))


def test_powerbi_refresh_runs_only_after_dbt_build():
    source = DAG_FILE.read_text(encoding="utf-8")
    assert "dbt_build >> export_bi_extract >> refresh" in source
    assert "generate_extract >> dlt_ingest >> dbt_snapshot >> dbt_build" in source


def test_no_secrets_in_dag():
    source = DAG_FILE.read_text(encoding="utf-8").lower()
    for marker in ["password=", "private_key=", "bearer ey"]:
        assert marker not in source
