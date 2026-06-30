resource "google_artifact_registry_repository" "images" {
  project       = var.project_id
  location      = var.region
  repository_id = var.repository_id
  description   = "JanMitra Docker images (${var.env})"
  format        = "DOCKER"

  labels = {
    env     = var.env
    service = "janmitra"
  }
}

# ─── IAM: workload SA can pull images ────────────────────────────────────────
resource "google_artifact_registry_repository_iam_member" "workload_reader" {
  project    = var.project_id
  location   = var.region
  repository = google_artifact_registry_repository.images.name
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${var.workload_sa_email}"
}

# ─── IAM: CI SA can push images (optional — only if provided) ────────────────
resource "google_artifact_registry_repository_iam_member" "ci_writer" {
  count      = var.ci_sa_email != "" ? 1 : 0
  project    = var.project_id
  location   = var.region
  repository = google_artifact_registry_repository.images.name
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${var.ci_sa_email}"
}
