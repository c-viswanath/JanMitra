variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "env" {
  description = "Environment label"
  type        = string
}

variable "dns_zone_name" {
  description = "Cloud DNS managed zone name (resource name, e.g. janmitra-pilot)"
  type        = string
}

variable "dns_zone_dns_name" {
  description = "DNS domain with trailing dot (e.g. janmitra-pilot.example.com.)"
  type        = string
}

variable "ingress_ip" {
  description = "External IP of the GKE ingress load balancer"
  type        = string
  default     = ""
}

variable "create_ingress_record" {
  description = "Whether to create an A record pointing to ingress_ip"
  type        = bool
  default     = false
}
