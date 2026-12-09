# Provider pinning. Snowflake account lives in AWS eu-central-1 (Frankfurt)
# so all marketplace data stays inside the EU (GDPR / DSGVO).
terraform {
  required_version = ">= 1.6.0"

  required_providers {
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "~> 1.0"
    }
  }
}

# Credentials come from environment variables (SNOWFLAKE_ORGANIZATION_NAME,
# SNOWFLAKE_ACCOUNT_NAME, SNOWFLAKE_USER, SNOWFLAKE_PRIVATE_KEY), never from code.
provider "snowflake" {
  role = "SYSADMIN"
}

provider "snowflake" {
  alias = "security"
  role  = "SECURITYADMIN"
}
