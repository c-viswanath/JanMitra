variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region (used for replication policy)"
  type        = string
  default     = "asia-south1"
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "workload_sa_email" {
  description = "Legacy single workload SA email. Set to empty string when using modules/iam per-service bindings instead."
  type        = string
  default     = ""
}
