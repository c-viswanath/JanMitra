variable "project_id" {
  description = "GCP project ID for production environment"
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
  default     = "janmitra-prod"
}

variable "dns_zone_dns_name" {
  description = "DNS domain with trailing dot"
  type        = string
  default     = "janmitra-pilot.example.com."
}

variable "ci_sa_email" {
  description = "CI/CD service account that pushes images to Artifact Registry"
  type        = string
  default     = ""
}
