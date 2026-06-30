locals {
  name_prefix  = "janmitra-${var.env}"
  bucket_name  = var.audio_bucket_suffix != "" ? "${local.name_prefix}-audio-${var.audio_bucket_suffix}" : "${local.name_prefix}-audio"
}

# ─── Audio recordings bucket ─────────────────────────────────────────────────
resource "google_storage_bucket" "audio" {
  name          = local.bucket_name
  project       = var.project_id
  location      = var.region
  storage_class = "STANDARD"

  # Uniform bucket-level access — no per-object ACLs
  uniform_bucket_level_access = true

  # 90-day lifecycle delete
  lifecycle_rule {
    condition {
      age = var.audio_lifecycle_days
    }
    action {
      type = "Delete"
    }
  }

  # Prevent accidental public exposure
  public_access_prevention = "enforced"

  versioning {
    enabled = false
  }

  labels = {
    env     = var.env
    service = "janmitra"
  }
}

# ─── IAM: workload SA gets objectAdmin ───────────────────────────────────────
resource "google_storage_bucket_iam_member" "workload_object_admin" {
  bucket = google_storage_bucket.audio.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${var.workload_sa_email}"
}
