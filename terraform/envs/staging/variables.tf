variable "project_id" {
  description = "GCP project ID for staging environment"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "asia-south1"
}

variable "dns_zone_name" {
  description = "Cloud DNS managed zone resource name"
  type        = string
  default     = "janmitra-staging"
}

variable "dns_zone_dns_name" {
  description = "DNS domain with trailing dot"
  type        = string
  default     = "staging.janmitra-pilot.example.com."
}
