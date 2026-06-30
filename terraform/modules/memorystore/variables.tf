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
  description = "VPC network self-link"
  type        = string
}

variable "memory_size_gb" {
  description = "Redis memory size in GB"
  type        = number
  default     = 1
}

variable "redis_version" {
  description = "Redis version string"
  type        = string
  default     = "REDIS_7_0"
}

variable "tier" {
  description = "Memorystore service tier (BASIC | STANDARD_HA)"
  type        = string
  default     = "STANDARD_HA"
}
