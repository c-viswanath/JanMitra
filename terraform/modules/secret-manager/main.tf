locals {
  name_prefix = "janmitra-${var.env}"

  # All secrets managed by this module (values set out-of-band via gcloud / CI)
  secret_names = [
    "JANMITRA_PII_KEY",
    "JWT_SECRET",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
    "LANGFUSE_SECRET_KEY",
    "BHASHINI_API_KEY",
    "EXOTEL_API_KEY",
  ]
}

# ─── CMEK: KMS key ring + crypto key for Secret Manager ──────────────────────
# All secrets use customer-managed encryption keys (CMEK).
# Key ring is regional to keep data in the same region as secrets.
resource "google_kms_key_ring" "janmitra" {
  project  = var.project_id
  name     = "${local.name_prefix}-secrets"
  location = var.region
}

resource "google_kms_crypto_key" "secret_manager" {
  name            = "secret-manager-key"
  key_ring        = google_kms_key_ring.janmitra.id
  rotation_period = "7776000s" # 90 days

  lifecycle {
    prevent_destroy = true
  }
}

# Secret Manager service account needs encrypt/decrypt on the key
data "google_project" "current" {
  project_id = var.project_id
}

resource "google_kms_crypto_key_iam_member" "secretmanager_sa_cryptokey" {
  crypto_key_id = google_kms_crypto_key.secret_manager.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-secretmanager.iam.gserviceaccount.com"
}

# ─── Secret resources (empty — values set out-of-band via gcloud / CI) ───────
resource "google_secret_manager_secret" "secrets" {
  for_each  = toset(local.secret_names)
  project   = var.project_id
  secret_id = "${local.name_prefix}-${lower(replace(each.key, "_", "-"))}"

  # CMEK replication — each replica encrypted with customer-managed key
  replication {
    user_managed {
      replicas {
        location = var.region
        customer_managed_encryption {
          kms_key_name = google_kms_crypto_key.secret_manager.id
        }
      }
    }
  }

  labels = {
    env     = var.env
    service = "janmitra"
  }

  depends_on = [google_kms_crypto_key_iam_member.secretmanager_sa_cryptokey]
}

# ─── IAM: legacy single workload SA can read all secrets (kept for compat) ───
# NOTE: prefer the per-service bindings in modules/iam/ which scope access more
# tightly. This binding is retained so existing deploys do not break before
# the iam module is wired in. Remove once all envs adopt modules/iam.
resource "google_secret_manager_secret_iam_member" "workload_accessor" {
  for_each  = var.workload_sa_email != "" ? toset(local.secret_names) : toset([])
  project   = var.project_id
  secret_id = google_secret_manager_secret.secrets[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${var.workload_sa_email}"
}
