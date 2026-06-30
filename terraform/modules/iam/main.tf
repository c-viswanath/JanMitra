# ─── Per-service Workload Identity Service Accounts ─────────────────────────
#
# SA-to-resource matrix (principle of least privilege):
#
# Service              | Secrets needed                           | SQL | Storage | Pub/Sub
# ---------------------|------------------------------------------|-----|---------|--------
# orchestrator         | ANTHROPIC_API_KEY, LANGFUSE_SECRET_KEY   | RO  | -       | publish: grievance.filed, sla.breaches
# social-registry      | JANMITRA_PII_KEY, JWT_SECRET             | RW  | -       | -
# scheme               | JWT_SECRET                               | RO  | -       | -
# grievance            | JWT_SECRET                               | RW  | -       | publish: grievance.filed
# beneficiary-registry | JANMITRA_PII_KEY, JWT_SECRET             | RW  | -       | -
# spar                 | JANMITRA_PII_KEY, JWT_SECRET             | RW  | -       | publish: sla.breaches
# notification         | JWT_SECRET                               | -   | -       | subscribe: grievance.filed, sla.breaches
# audit                | JWT_SECRET                               | RW  | -       | publish: sla.breaches
# asr-tts              | BHASHINI_API_KEY, JWT_SECRET             | -   | RW      | -
# voice-gateway        | EXOTEL_API_KEY, JWT_SECRET               | -   | RW      | -
# auth                 | JWT_SECRET                               | RO  | -       | -
# admin-ui             | JWT_SECRET                               | -   | -       | -
#
# Each K8s ServiceAccount is annotated with:
#   iam.gke.io/gcp-service-account: <sa_email>
# and the corresponding GSA has a workloadIdentityUser binding for the KSA.
# ─────────────────────────────────────────────────────────────────────────────

locals {
  name_prefix = "janmitra-${var.env}"

  # All 12 services that run as distinct workloads
  services = [
    "orchestrator",
    "social-registry",
    "scheme",
    "grievance",
    "beneficiary-registry",
    "spar",
    "notification",
    "audit",
    "asr-tts",
    "voice-gateway",
    "auth",
    "admin-ui",
  ]

  # Secrets each service is allowed to read.
  # Keys must match entries in var.secret_ids (populated by secret-manager module output).
  service_secrets = {
    orchestrator         = ["ANTHROPIC_API_KEY", "LANGFUSE_SECRET_KEY", "GOOGLE_API_KEY"]
    social-registry      = ["JANMITRA_PII_KEY", "JWT_SECRET"]
    scheme               = ["JWT_SECRET"]
    grievance            = ["JWT_SECRET"]
    beneficiary-registry = ["JANMITRA_PII_KEY", "JWT_SECRET"]
    spar                 = ["JANMITRA_PII_KEY", "JWT_SECRET"]
    notification         = ["JWT_SECRET"]
    audit                = ["JWT_SECRET"]
    asr-tts              = ["BHASHINI_API_KEY", "JWT_SECRET"]
    voice-gateway        = ["EXOTEL_API_KEY", "JWT_SECRET"]
    auth                 = ["JWT_SECRET"]
    admin-ui             = ["JWT_SECRET"]
  }

  # Flatten to a set of (service, secret) tuples for for_each
  service_secret_pairs = distinct(flatten([
    for svc, secrets in local.service_secrets : [
      for secret in secrets : {
        svc    = svc
        secret = secret
      }
    ]
  ]))
}

# ─── One GSA per service ──────────────────────────────────────────────────────
resource "google_service_account" "service" {
  for_each = toset(local.services)

  project      = var.project_id
  account_id   = "${local.name_prefix}-${each.key}"
  display_name = "JanMitra ${var.env} — ${each.key}"
  description  = "Workload Identity SA for the ${each.key} microservice (${var.env})"
}

# ─── Secret accessor bindings ─────────────────────────────────────────────────
# Each GSA receives secretAccessor only on the secrets it actually uses.
resource "google_secret_manager_secret_iam_member" "service_secret_access" {
  for_each = {
    for pair in local.service_secret_pairs :
    "${pair.svc}/${pair.secret}" => pair
    if contains(keys(var.secret_ids), pair.secret)
  }

  project   = var.project_id
  secret_id = var.secret_ids[each.value.secret]
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.service[each.value.svc].email}"
}

# ─── Workload Identity bindings ───────────────────────────────────────────────
# Maps each GCP GSA to its corresponding Kubernetes ServiceAccount.
# Convention: KSA lives in namespace "janmitra" with the same name as the service.
resource "google_service_account_iam_member" "workload_identity" {
  for_each = toset(local.services)

  service_account_id = google_service_account.service[each.key].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[janmitra/${each.key}]"
}
