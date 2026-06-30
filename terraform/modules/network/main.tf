locals {
  name_prefix = "janmitra-${var.env}"
}

# ─── VPC ────────────────────────────────────────────────────────────────────
resource "google_compute_network" "vpc" {
  name                    = "${local.name_prefix}-vpc"
  project                 = var.project_id
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

# ─── Primary subnet (GKE nodes) ─────────────────────────────────────────────
resource "google_compute_subnetwork" "gke_nodes" {
  name                     = "${local.name_prefix}-gke-nodes"
  project                  = var.project_id
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = var.subnet_cidr
  private_ip_google_access = true

  secondary_ip_range {
    range_name    = "gke-pods"
    ip_cidr_range = var.gke_pods_cidr
  }

  secondary_ip_range {
    range_name    = "gke-services"
    ip_cidr_range = var.gke_services_cidr
  }
}

# ─── Cloud Router + NAT ──────────────────────────────────────────────────────
resource "google_compute_router" "router" {
  name    = "${local.name_prefix}-router"
  project = var.project_id
  region  = var.region
  network = google_compute_network.vpc.id
}

resource "google_compute_router_nat" "nat" {
  name                               = "${local.name_prefix}-nat"
  project                            = var.project_id
  router                             = google_compute_router.router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"

  log_config {
    enable = false
    filter = "ERRORS_ONLY"
  }
}

# ─── Firewall: restricted internal rules (replaces all-port allow_internal) ──
# Each rule allows only the specific port/protocol actually needed.

# Cloud SQL (Postgres) — GKE nodes → Cloud SQL private IP
resource "google_compute_firewall" "allow_postgres" {
  name      = "${local.name_prefix}-allow-postgres"
  project   = var.project_id
  network   = google_compute_network.vpc.name
  direction = "INGRESS"

  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }

  # Only GKE node subnet reaches Cloud SQL; pod/service CIDRs go via node NAT
  source_ranges = [var.subnet_cidr]
}

# Memorystore (Redis) — GKE nodes → Redis private IP
resource "google_compute_firewall" "allow_redis" {
  name      = "${local.name_prefix}-allow-redis"
  project   = var.project_id
  network   = google_compute_network.vpc.name
  direction = "INGRESS"

  allow {
    protocol = "tcp"
    ports    = ["6379"]
  }

  source_ranges = [var.subnet_cidr]
}

# JanMitra service-to-service traffic (ports 8000-8010) — pod CIDR only
resource "google_compute_firewall" "allow_services" {
  name      = "${local.name_prefix}-allow-services"
  project   = var.project_id
  network   = google_compute_network.vpc.name
  direction = "INGRESS"

  allow {
    protocol = "tcp"
    ports    = ["8000-8010"]
  }

  # Inter-pod traffic stays within the pod CIDR; node subnet is excluded
  source_ranges = [var.gke_pods_cidr]
}

# ICMP — diagnostics within node subnet only
resource "google_compute_firewall" "allow_icmp_internal" {
  name      = "${local.name_prefix}-allow-icmp-internal"
  project   = var.project_id
  network   = google_compute_network.vpc.name
  direction = "INGRESS"

  allow {
    protocol = "icmp"
  }

  source_ranges = [var.subnet_cidr]
}

# ─── Firewall: allow HTTPS from world ────────────────────────────────────────
resource "google_compute_firewall" "allow_https" {
  name    = "${local.name_prefix}-allow-https"
  project = var.project_id
  network = google_compute_network.vpc.name

  allow {
    protocol = "tcp"
    ports    = ["443", "80"]
  }

  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["janmitra-ingress"]
  direction     = "INGRESS"
}

# ─── Private service access for Cloud SQL ────────────────────────────────────
resource "google_compute_global_address" "private_service_range" {
  name          = "${local.name_prefix}-psc-range"
  project       = var.project_id
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 20
  network       = google_compute_network.vpc.id
}

resource "google_service_networking_connection" "private_service_connect" {
  network                 = google_compute_network.vpc.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_service_range.name]
}
