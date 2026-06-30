variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region (cluster is regional)"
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

variable "subnet_self_link" {
  description = "GKE nodes subnet self-link"
  type        = string
}

variable "pods_range_name" {
  description = "Secondary range name for GKE pods"
  type        = string
}

variable "services_range_name" {
  description = "Secondary range name for GKE services"
  type        = string
}

variable "cluster_name" {
  description = "GKE cluster name override (optional)"
  type        = string
  default     = ""
}

variable "release_channel" {
  description = "GKE release channel (RAPID | REGULAR | STABLE)"
  type        = string
  default     = "REGULAR"
}

variable "enable_private_endpoint" {
  description = "Lock the control plane to VPC-only access. Set true in prod; false in dev allows kubectl without VPN."
  type        = bool
  default     = false
}

variable "master_authorized_networks" {
  description = "CIDRs allowed to reach the GKE control plane API. In prod, restrict to bastion/VPN CIDR. Default 0.0.0.0/0 is dev-only."
  type = list(object({
    cidr_block   = string
    display_name = string
  }))
  default = [
    {
      cidr_block   = "0.0.0.0/0"
      display_name = "all — dev only, restrict in prod"
    }
  ]
}
