variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "message_retention_seconds" {
  description = "How long Cloud Pub/Sub retains undelivered messages (seconds)"
  type        = number
  default     = 604800 # 7 days
}

variable "ack_deadline_seconds" {
  description = "Default ack deadline for subscriptions"
  type        = number
  default     = 60
}

variable "notification_service_account" {
  description = "Service account email for the notification service (subscriber)"
  type        = string
}

variable "audit_service_account" {
  description = "Service account email for the audit service (subscriber)"
  type        = string
}

variable "orchestrator_service_account" {
  description = "Service account email for the orchestrator (publisher)"
  type        = string
}

variable "grievance_service_account" {
  description = "Service account email for the grievance service (publisher)"
  type        = string
}

variable "spar_service_account" {
  description = "Service account email for the spar service (publisher + subscriber)"
  type        = string
}
