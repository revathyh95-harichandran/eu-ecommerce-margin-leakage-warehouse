variable "project_prefix" {
  description = "Short prefix for warehouse names."
  type        = string
  default     = "MARGIN"
}

variable "warehouse_size" {
  description = "Compute size. XSMALL is plenty for ~50k orders per year."
  type        = string
  default     = "XSMALL"
}

variable "auto_suspend_seconds" {
  description = "Seconds of idle time before the warehouse pauses (stops billing)."
  type        = number
  default     = 60
}

variable "dbt_service_user" {
  description = "Service user that runs dlt and dbt from Airflow."
  type        = string
  default     = "SVC_MARGIN_PIPELINE"
}

variable "bi_service_user" {
  description = "Service user used by the Power BI import refresh."
  type        = string
  default     = "SVC_MARGIN_POWERBI"
}
