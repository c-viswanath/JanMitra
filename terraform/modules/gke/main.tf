locals {
  name_prefix  = "janmitra-${var.env}"
  cluster_name = var.cluster_name != "" ? var.cluster_name : "${local.name_prefix}-cluster"
}

# ─── GKE Autopilot cluster (regional, workload identity enabled) ─────────────
resource "google_container_cluster" "primary" {
  name     = local.cluster_name
  project  = var.project_id
  location = var.region

  # Autopilot — Google manages nodes entirely
  enable_autopilot = true

  network    = var.vpc_id
  subnetwork = var.subnet_self_link

  ip_allocation_policy {
    cluster_secondary_range_name  = var.pods_range_name
    services_secondary_range_name = var.services_range_name
  }

  # Workload identity is mandatory in Autopilot; declare explicitly for clarity
  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  release_channel {
    channel = var.release_channel
  }

  # Private cluster — nodes do not get external IPs.
  # enable_private_endpoint = true means the control plane API is only reachable
  # from within the VPC (or via Cloud VPN / IAP tunnel in prod).
  # In prod: set master_authorized_networks to your bastion/VPN CIDR via var.master_authorized_networks.
  # In dev: the default "0.0.0.0/0" allows access from anywhere (convenient but insecure for prod).
  # Operator note: kubectl against a private-endpoint cluster requires running from
  # a bastion host or Cloud VPN connected to the VPC.
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = var.enable_private_endpoint
    master_ipv4_cidr_block  = "172.16.0.32/28"
  }

  master_authorized_networks_config {
    dynamic "cidr_blocks" {
      for_each = var.master_authorized_networks
      content {
        cidr_block   = cidr_blocks.value.cidr_block
        display_name = cidr_blocks.value.display_name
      }
    }
  }

  # Deletion protection off for dev; prod env sets this via Terraform variable
  deletion_protection = false

  logging_service    = "logging.googleapis.com/kubernetes"
  monitoring_service = "monitoring.googleapis.com/kubernetes"
}
