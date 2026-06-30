locals {
  env = "prod"
}

# ─── Workload identity service account ───────────────────────────────────────
resource "google_service_account" "workload" {
  project      = var.project_id
  account_id   = "janmitra-${local.env}-workload"
  display_name = "JanMitra ${local.env} workload identity SA"
}

# ─── Network ──────────────────────────────────────────────────────────────────
module "network" {
  source = "../../modules/network"

  project_id        = var.project_id
  region            = var.region
  env               = local.env
  subnet_cidr       = "10.30.0.0/20"
  gke_pods_cidr     = "10.120.0.0/16"
  gke_services_cidr = "10.121.0.0/20"
}

# ─── GKE (Autopilot, STABLE channel) ─────────────────────────────────────────
module "gke" {
  source = "../../modules/gke"

  project_id          = var.project_id
  region              = var.region
  env                 = local.env
  vpc_id              = module.network.vpc_id
  subnet_self_link    = module.network.subnet_self_link
  pods_range_name     = module.network.pods_range_name
  services_range_name = module.network.services_range_name
  cluster_name            = "janmitra-blr"
  release_channel         = "STABLE"
  enable_private_endpoint = true
  # PLACEHOLDER: replace with your office / Cloud VPN egress CIDR before deploy.
  # Kubectl from CI must run from a bastion or via Cloud IAP tunnel inside the VPC.
  master_authorized_networks = [
    {
      cidr_block   = "10.0.0.0/8"
      display_name = "internal-vpn-placeholder — replace before deploy"
    }
  ]
}

# ─── Cloud SQL (prod: db-custom-4-8192, full PITR, deletion protection) ──────
module "cloud_sql" {
  source = "../../modules/cloud-sql"

  project_id                 = var.project_id
  region                     = var.region
  env                        = local.env
  vpc_id                     = module.network.vpc_id
  private_service_connect_id = module.network.private_service_connect_id
  tier                       = "db-custom-4-8192"
  disk_size_gb               = 100
  disk_autoresize            = true
  pitr_days                  = 7
  deletion_protection        = true
}

# ─── Memorystore (prod: STANDARD_HA, 2GB) ────────────────────────────────────
module "memorystore" {
  source = "../../modules/memorystore"

  project_id     = var.project_id
  region         = var.region
  env            = local.env
  vpc_id         = module.network.vpc_id
  memory_size_gb = 2
  tier           = "STANDARD_HA"
}

# ─── Pub/Sub ─────────────────────────────────────────────────────────────────
module "pubsub" {
  source = "../../modules/pubsub"

  project_id                   = var.project_id
  env                          = local.env
  notification_service_account = google_service_account.workload.email
  audit_service_account        = google_service_account.workload.email
  orchestrator_service_account = google_service_account.workload.email
  grievance_service_account    = google_service_account.workload.email
  spar_service_account         = google_service_account.workload.email
}

# ─── Secret Manager ──────────────────────────────────────────────────────────
module "secret_manager" {
  source = "../../modules/secret-manager"

  project_id        = var.project_id
  region            = var.region
  env               = local.env
  workload_sa_email = google_service_account.workload.email
}

# ─── Storage (prod: 90-day lifecycle) ────────────────────────────────────────
module "storage" {
  source = "../../modules/storage"

  project_id           = var.project_id
  region               = var.region
  env                  = local.env
  audio_lifecycle_days = 90
  workload_sa_email    = google_service_account.workload.email
}

# ─── Artifact Registry ───────────────────────────────────────────────────────
module "artifact_registry" {
  source = "../../modules/artifact-registry"

  project_id        = var.project_id
  region            = var.region
  env               = local.env
  workload_sa_email = google_service_account.workload.email
  ci_sa_email       = var.ci_sa_email
}

# ─── DNS ─────────────────────────────────────────────────────────────────────
module "dns" {
  source = "../../modules/dns"

  project_id        = var.project_id
  env               = local.env
  dns_zone_name     = var.dns_zone_name
  dns_zone_dns_name = var.dns_zone_dns_name
}
