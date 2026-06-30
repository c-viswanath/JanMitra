locals {
  name_prefix   = "janmitra-${var.env}"
  instance_name = "${local.name_prefix}-pg"
}

resource "random_password" "db_password" {
  length           = 32
  special          = true
  override_special = "!#%&*()-_=+[]{}:?"
}

# ─── Cloud SQL Postgres 15 ───────────────────────────────────────────────────
resource "google_sql_database_instance" "postgres" {
  name                = local.instance_name
  project             = var.project_id
  region              = var.region
  database_version    = var.database_version
  deletion_protection = var.deletion_protection

  depends_on = [var.private_service_connect_id]

  settings {
    tier              = var.tier
    disk_size         = var.disk_size_gb
    disk_autoresize   = var.disk_autoresize
    availability_type = "REGIONAL"

    # pgvector is enabled as a flag (no separate extension install required)
    database_flags {
      name  = "cloudsql.enable_pgvector"
      value = "on"
    }

    # Required for pgcrypto / uuid-ossp — allow extensions
    database_flags {
      name  = "cloudsql.enable_pg_hint_plan"
      value = "off"
    }

    ip_configuration {
      ipv4_enabled    = false
      private_network = var.vpc_id
      ssl_mode        = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled                        = true
      start_time                     = var.backup_start_time
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = var.pitr_days
      backup_retention_settings {
        retained_backups = 7
        retention_unit   = "COUNT"
      }
    }

    maintenance_window {
      day          = 7 # Sunday
      hour         = 3
      update_track = "stable"
    }

    insights_config {
      query_insights_enabled  = true
      query_plans_per_minute  = 5
      query_string_length     = 1024
      record_application_tags = false
      record_client_address   = false
    }
  }
}

# ─── Database ────────────────────────────────────────────────────────────────
resource "google_sql_database" "janmitra" {
  name     = var.db_name
  project  = var.project_id
  instance = google_sql_database_instance.postgres.name
}

# ─── User ────────────────────────────────────────────────────────────────────
# SECURITY NOTE — password lives in Terraform state (tfstate).
# The state file must be stored in a GCS bucket with:
#   - Object versioning enabled
#   - Uniform bucket-level access (no ACLs)
#   - Access restricted to the CI service account + on-call engineers
#
# Password rotation procedure:
#   1. terraform taint module.cloud_sql.google_sql_user.janmitra
#   2. terraform apply   (generates a new random_password + updates Cloud SQL)
#   3. Update the DB_PASSWORD secret in Secret Manager:
#        gcloud secrets versions add janmitra-<env>-db-password --data-file=<(echo -n "<new_pw>")
#   4. Trigger a rolling restart of all services that read DB_PASSWORD:
#        kubectl rollout restart deployment -n janmitra
#   5. Confirm old connections drain before revoking old secret version.
resource "google_sql_user" "janmitra" {
  name     = var.db_user
  project  = var.project_id
  instance = google_sql_database_instance.postgres.name
  password = random_password.db_password.result
}
