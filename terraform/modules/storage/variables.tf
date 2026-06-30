variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCS bucket location"
  type        = string
  default     = "asia-south1"
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "audio_bucket_suffix" {
  description = "Optional suffix appended to the bucket name (must be globally unique)"
  type        = string
  default     = ""
}

variable "audio_lifecycle_days" {
  description = "Delete audio objects after this many days"
  type        = number
  default     = 90
}

variable "workload_sa_email" {
  description = "Workload identity SA that needs objectAdmin on the audio bucket"
  type        = string
}
