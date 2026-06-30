locals {
  env = "staging"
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
  subnet_cidr       = "10.20.0.0/20"
  gke_pods_cidr     = "10.110.0.0/16"
  gke_services_cidr = "10.111.0.0/20"
}

# ─── GKE ─────────────────────────────────────────────────────────────────────
module "gke" {
  source = "../../modules/gke"

  project_id          = var.project_id
  region              = var.region
  env                 = local.env
  vpc_id              = module.network.vpc_id
  subnet_self_link    = module.network.subnet_self_link
  pods_range_name     = module.network.pods_range_name
  services_range_name = module.network.services_range_name
  release_channel     = "REGULAR"
}

# ─── Cloud SQL (production-shaped: db-custom-2-4096, 7d PITR) ────────────────
module "cloud_sql" {
  source = "../../modules/cloud-sql"

  project_id                 = var.project_id
  region                     = var.region
  env                        = local.env
  vpc_id                     = module.network.vpc_id
  private_service_connect_id = module.network.private_service_connect_id
  tier                       = "db-custom-2-4096"
  disk_size_gb               = 50
  disk_autoresize            = true
  pitr_days                  = 7
  deletion_protection        = true
}

# ─── Memorystore ─────────────────────────────────────────────────────────────
module "memorystore" {
  source = "../../modules/memorystore"

  project_id     = var.project_id
  region         = var.region
  env            = local.env
  vpc_id         = module.network.vpc_id
  memory_size_gb = 1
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

# ─── Storage ─────────────────────────────────────────────────────────────────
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
}

# ─── DNS ─────────────────────────────────────────────────────────────────────
module "dns" {
  source = "../../modules/dns"

  project_id        = var.project_id
  env               = local.env
  dns_zone_name     = var.dns_zone_name
  dns_zone_dns_name = var.dns_zone_dns_name
}
