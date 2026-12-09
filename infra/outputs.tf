output "databases" {
  value = [for db in snowflake_database.layer : db.name]
}

output "warehouses" {
  value = [snowflake_warehouse.ingest.name, snowflake_warehouse.transform.name, snowflake_warehouse.bi.name]
}

output "roles" {
  value = [snowflake_account_role.ingest.name, snowflake_account_role.transform.name, snowflake_account_role.bi_reader.name]
}
