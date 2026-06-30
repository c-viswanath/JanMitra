variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "asia-south1"
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "vpc_id" {
  description = "VPC network self-link (for private IP)"
  type        = string
}

variable "private_service_connect_id" {
  description = "Private service networking connection ID (dependency)"
  type        = string
}

variable "database_version" {
  description = "Cloud SQL Postgres version"
  type        = string
  default     = "POSTGRES_15"
}

variable "tier" {
  description = "Cloud SQL machine tier"
  type        = string
  default     = "db-g1-small"
}

variable "disk_size_gb" {
  description = "Data disk size in GB"
  type        = number
  default     = 20
}

variable "disk_autoresize" {
  description = "Whether to autoresize the data disk"
  type        = bool
  default     = true
}

variable "db_name" {
  description = "Database name to create"
  type        = string
  default     = "janmitra"
}

variable "db_user" {
  description = "Database user name"
  type        = string
  default     = "janmitra"
}

variable "backup_start_time" {
  description = "Daily backup window start (HH:MM format)"
  type        = string
  default     = "02:00"
}

variable "pitr_days" {
  description = "Point-in-time recovery retention days"
  type        = number
  default     = 7
}

variable "deletion_protection" {
  description = "Prevent accidental deletion of the instance"
  type        = bool
  default     = true
}
