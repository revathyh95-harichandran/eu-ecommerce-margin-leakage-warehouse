# ---------------------------------------------------------------------------
# Snowflake layout for the EU marketplace margin-leakage warehouse
#
#   RAW      (Bronze)  <- dlt loads, INGEST_ROLE writes
#   STAGING  (Silver)  <- dbt staging + snapshots, TRANSFORM_ROLE writes
#   PROD     (Gold)    <- dbt marts, BI_READER_ROLE reads
#
# Everyday example: three rooms in a bakery. Deliveries arrive in the store
# room (RAW), bakers work in the kitchen (STAGING), and customers only ever
# see the shop counter (PROD).
# ---------------------------------------------------------------------------

locals {
  databases = {
    RAW     = "Bronze: raw marketplace extracts loaded by dlt (text columns, quarantine table)."
    STAGING = "Silver: typed, deduplicated, PII-hashed models and SCD2 snapshots."
    PROD    = "Gold: Kimball star schema and reporting marts for Finance and Operations."
  }
}

# --- Databases -------------------------------------------------------------
resource "snowflake_database" "layer" {
  for_each                    = local.databases
  name                        = each.key
  comment                     = each.value
  data_retention_time_in_days = 1 # Time Travel kept short to save storage cost
}

resource "snowflake_schema" "raw_ecommerce" {
  database = snowflake_database.layer["RAW"].name
  name     = "RAW"
  comment  = "dlt dataset for the marketplace extracts."
}

resource "snowflake_schema" "staging" {
  database = snowflake_database.layer["STAGING"].name
  name     = "STAGING"
}

resource "snowflake_schema" "snapshots" {
  database = snowflake_database.layer["STAGING"].name
  name     = "SNAPSHOTS"
}

resource "snowflake_schema" "prod" {
  database = snowflake_database.layer["PROD"].name
  name     = "PROD"
}

# --- Warehouses (one per workload, all XSMALL + auto-suspend 60s) ----------
resource "snowflake_warehouse" "ingest" {
  name                = "INGEST_WH"
  warehouse_size      = var.warehouse_size
  auto_suspend        = var.auto_suspend_seconds
  auto_resume         = true
  initially_suspended = true
  comment             = "dlt loads into RAW."
}

resource "snowflake_warehouse" "transform" {
  name                = "TRANSFORM_WH"
  warehouse_size      = var.warehouse_size
  auto_suspend        = var.auto_suspend_seconds
  auto_resume         = true
  initially_suspended = true
  comment             = "dbt builds STAGING and PROD."
}

resource "snowflake_warehouse" "bi" {
  name                = "BI_WH"
  warehouse_size      = var.warehouse_size
  auto_suspend        = var.auto_suspend_seconds
  auto_resume         = true
  initially_suspended = true
  comment             = "Power BI import refresh only (no DirectQuery)."
}

# --- Resource monitor: a hard monthly credit budget -----------------------
resource "snowflake_resource_monitor" "monthly_budget" {
  name            = "${var.project_prefix}_MONTHLY_BUDGET"
  credit_quota    = 20
  frequency       = "MONTHLY"
  start_timestamp = "IMMEDIATELY"
  notify_triggers = [75, 90]
  suspend_trigger = 100
}
