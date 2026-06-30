variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "env" {
  description = "Environment label (dev | staging | prod)"
  type        = string
}

variable "secret_ids" {
  description = "Map of secret logical name → Secret Manager secret_id, from secret-manager module output"
  type        = map(string)
  default     = {}
}
