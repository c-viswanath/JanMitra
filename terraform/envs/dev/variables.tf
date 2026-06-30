variable "project_id" {
  description = "GCP project ID for dev environment"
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
  default     = "janmitra-dev"
}

variable "dns_zone_dns_name" {
  description = "DNS domain with trailing dot"
  type        = string
  default     = "dev.janmitra-pilot.example.com."
}
