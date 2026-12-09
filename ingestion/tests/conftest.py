"""Shared fixtures: a small synthetic universe so tests run in seconds."""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from ingestion.generate_eu_ecommerce_data import GeneratorConfig  # noqa: E402


@pytest.fixture(scope="session")
def small_cfg() -> GeneratorConfig:
    return GeneratorConfig(seed=7, n_customers=1_500, n_sellers=60, n_products=300, orders_per_day=12)
