variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "Artifact Registry location"
  type        = string
  default     = "asia-south1"
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "repository_id" {
  description = "Artifact Registry repository ID"
  type        = string
  default     = "janmitra-images"
}

variable "ci_sa_email" {
  description = "CI/CD service account email that pushes images"
  type        = string
  default     = ""
}

variable "workload_sa_email" {
  description = "Workload identity SA that pulls images at runtime"
  type        = string
}
