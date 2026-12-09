# ---------------------------------------------------------------------------
# Least-privilege roles (RBAC).
# Everyday example: a library card. A student card lets you borrow books but
# not enter the staff room. Each role can touch only its own layer.
# ---------------------------------------------------------------------------

resource "snowflake_account_role" "ingest" {
  provider = snowflake.security
  name     = "INGEST_ROLE"
  comment  = "Writes RAW only."
}

resource "snowflake_account_role" "transform" {
  provider = snowflake.security
  name     = "TRANSFORM_ROLE"
  comment  = "Reads RAW, writes STAGING and PROD."
}

resource "snowflake_account_role" "bi_reader" {
  provider = snowflake.security
  name     = "BI_READER_ROLE"
  comment  = "Reads PROD only. Masking policies hide hashed identifiers."
}

# --- Warehouse usage ---------------------------------------------------------
resource "snowflake_grant_privileges_to_account_role" "ingest_wh" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.ingest.name
  privileges        = ["USAGE", "OPERATE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.ingest.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "transform_wh" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.transform.name
  privileges        = ["USAGE", "OPERATE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.transform.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_wh" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.bi_reader.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.bi.name
  }
}

# --- Database access per layer -------------------------------------------------
resource "snowflake_grant_privileges_to_account_role" "ingest_raw" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.ingest.name
  privileges        = ["USAGE", "CREATE SCHEMA"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.layer["RAW"].name
  }
}

resource "snowflake_grant_privileges_to_account_role" "transform_read_raw" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.transform.name
  privileges        = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "TABLES"
      in_database        = snowflake_database.layer["RAW"].name
    }
  }
}

resource "snowflake_grant_privileges_to_account_role" "transform_write" {
  provider          = snowflake.security
  for_each          = toset(["STAGING", "PROD"])
  account_role_name = snowflake_account_role.transform.name
  privileges        = ["USAGE", "CREATE SCHEMA"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.layer[each.key].name
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_read_prod" {
  provider          = snowflake.security
  account_role_name = snowflake_account_role.bi_reader.name
  privileges        = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "TABLES"
      in_database        = snowflake_database.layer["PROD"].name
    }
  }
}

# --- Role hierarchy: custom roles roll up to SYSADMIN -------------------------
resource "snowflake_grant_account_role" "to_sysadmin" {
  provider         = snowflake.security
  for_each         = toset([snowflake_account_role.ingest.name, snowflake_account_role.transform.name, snowflake_account_role.bi_reader.name])
  role_name        = each.value
  parent_role_name = "SYSADMIN"
}
